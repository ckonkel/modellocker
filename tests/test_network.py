import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from modellocker import db, ollama, serve, worker
from modellocker.config import Settings
from modellocker.web import create_app

GB = 10**9


def test_primary_file_picks_main_weights():
    files = [("Model-Q4_K_M.gguf", 5 * GB), ("Model-Q8_0.gguf", 9 * GB), ("mmproj-F16.gguf", GB), ("README.md", 10)]
    assert serve.primary_file("llm/general", files) == "Model-Q8_0.gguf"
    assert serve.projector_file(files) == "mmproj-F16.gguf"
    shards = [("Q4/Big-Q4-00002-of-00003.gguf", 30 * GB), ("Q4/Big-Q4-00001-of-00003.gguf", 30 * GB),
              ("Q4/Big-Q4-00003-of-00003.gguf", 20 * GB)]
    main = serve.primary_file("llm/general", shards)
    assert main == "Q4/Big-Q4-00001-of-00003.gguf" and serve.is_sharded(main)
    image = [("flux.safetensors", 12 * GB), ("ae.safetensors", GB), ("t5xxl_fp8.safetensors", 5 * GB)]
    assert serve.primary_file("image/checkpoints", image) == "flux.safetensors"
    assert serve.primary_file("llm/general", [("README.md", 10)]) is None


def test_parse_targets():
    t = ollama.parse_targets("pc=http://192.168.1.20:11434/, http://gpu-box:11434")
    assert t == {"pc": "http://192.168.1.20:11434", "gpu-box": "http://gpu-box:11434"}
    with pytest.raises(ValueError):
        ollama.parse_targets("pc=ftp://x")
    assert ollama.valid_name("qwen3.5-9b:q4") and ollama.valid_name("me/coder")
    assert not ollama.valid_name("bad name") and not ollama.valid_name("../x")


class FakeOllama:
    """Enough of the Ollama API: HEAD/POST /api/blobs/<digest> (checks the digest), POST /api/create."""

    def __init__(self):
        self.blobs: dict[str, bytes] = {}
        self.created: list[dict] = []
        self.uploads = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/api/blobs/"):
            digest = path.rsplit("/", 1)[-1]
            if request.method == "HEAD":
                return httpx.Response(200 if digest in self.blobs else 404)
            body = request.read()
            if "sha256:" + hashlib.sha256(body).hexdigest() != digest:
                return httpx.Response(400, text="digest mismatch")
            self.blobs[digest] = body
            self.uploads += 1
            return httpx.Response(201)
        if path == "/api/create":
            spec = json.loads(request.content)
            missing = [d for d in spec["files"].values() if d not in self.blobs]
            if missing:
                return httpx.Response(400, json={"error": f"missing {missing}"})
            self.created.append(spec)
            return httpx.Response(200, json={"status": "success"})
        return httpx.Response(404)


@pytest.fixture
def lib(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "reg.sqlite3", cap_bytes=10**12,
                 ollama_targets={"pc": "http://pc:11434"}, public_url="http://nas:8770")
    s.ensure_dirs()
    conn = db.connect(s.db_path)

    def add(name, files):
        mid = conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) "
                           "VALUES (?,?,?,?,?,?,?)", (f"hf:org/{name}", "hf", f"org/{name}", name, "llm/general",
                                                      "active", db.now())).lastrowid
        rel = f"models/llm/general/org__{name}/{'a' * 40}"
        rid = conn.execute("INSERT INTO revisions(model_id, revision, path, size, status, downloaded_at) "
                           "VALUES (?,?,?,?,?,?)", (mid, "a" * 40, rel, 0, "present", db.now())).lastrowid
        for fname, data in files.items():
            p = s.root / rel / fname
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            conn.execute("INSERT INTO files(revision_id, relpath, size, sha256, upstream_check) VALUES (?,?,?,?,?)",
                         (rid, fname, len(data), hashlib.sha256(data).hexdigest(), "lfs-sha256"))
        return mid, rid

    mid, rid = add("Chat-9B-GGUF", {"Chat-9B-Q4_K_M.gguf": b"GGUF" + b"w" * 5000, "mmproj-Chat-F16.gguf": b"GGUFproj",
                                    "README.md": b"# card"})
    _, sharded = add("Big-GGUF", {"Big-00001-of-00002.gguf": b"GGUF1", "Big-00002-of-00002.gguf": b"GGUF2"})
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES ('best-chat','default',?,?)",
                 (rid, db.now()))
    fake = FakeOllama()
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c = TestClient(app, base_url="http://lib.test")
    return {"s": s, "conn": conn, "c": c, "mid": mid, "rid": rid, "sharded": sharded, "fake": fake,
            "http": httpx.Client(transport=httpx.MockTransport(fake))}


def test_stable_alias_url_and_range(lib):
    c = lib["c"]
    r = c.get("/dl/best-chat", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == f"/files/{lib['rid']}/Chat-9B-Q4_K_M.gguf"
    r = c.get("/dl/best-chat", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.content == b"GGUF"
    assert c.get("/dl/best-chat/README.md").content == b"# card"
    assert c.get("/dl/nope", follow_redirects=False).status_code == 404
    assert c.get("/dl/best-chat/../../../etc/passwd").status_code == 404
    data = c.get("/api/aliases").json()
    assert data[0]["url"] == "http://nas:8770/dl/best-chat"
    assert data[0]["file"] == "Chat-9B-Q4_K_M.gguf" and len(data[0]["sha256"]) == 64
    assert data[0]["projector_url"].endswith("/mmproj-Chat-F16.gguf")
    page = c.get(f"/model/{lib['mid']}").text
    assert "llama-server -mu http://nas:8770/files/" in page and "Send to Ollama" in page


def test_ollama_push_uploads_once_then_reuses(lib):
    c, conn, hdr = lib["c"], lib["conn"], {"origin": "http://lib.test"}
    r = c.post(f"/revision/{lib['rid']}/ollama", data={"target": "pc", "name": "chat-9b", "projector": "1"},
               headers=hdr, follow_redirects=False)
    assert r.status_code == 303
    for _ in range(2):
        job = worker.claim_next(conn)
        worker.run_job(lib["s"], conn, job, None, None, lib["http"])
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
        assert job["status"] == "done", job["message"]
        c.post(f"/revision/{lib['rid']}/ollama", data={"target": "pc", "name": "chat-9b-copy", "projector": "1"},
               headers=hdr, follow_redirects=False)
    fake = lib["fake"]
    assert fake.uploads == 2                                   # model + projector, uploaded once
    assert "2 already there" in job["message"]
    assert set(fake.created[0]["files"]) == {"Chat-9B-Q4_K_M.gguf", "mmproj-Chat-F16.gguf"}
    assert [x["model"] for x in fake.created] == ["chat-9b", "chat-9b-copy"]


def test_push_lane_skips_queued_downloads(lib):
    conn = lib["conn"]
    conn.execute("INSERT INTO jobs(kind, model_id, created_at, updated_at) VALUES ('download',?,?,?)",
                 (lib["mid"], db.now(), db.now()))
    lib["c"].post(f"/revision/{lib['rid']}/ollama", data={"target": "pc", "name": "chat"},
                  headers={"origin": "http://lib.test"})
    assert worker.claim_next(conn, push_lane=True)["kind"] == "ollama-push"
    assert worker.claim_next(conn, push_lane=False)["kind"] == "download"
    assert worker.claim_next(conn, push_lane=True) is None


def test_ollama_push_refusals(lib):
    c, hdr = lib["c"], {"origin": "http://lib.test"}
    ok = {"target": "pc", "name": "chat"}
    assert c.post(f"/revision/{lib['rid']}/ollama", data={**ok, "target": "elsewhere"}, headers=hdr).status_code == 400
    assert c.post(f"/revision/{lib['rid']}/ollama", data={**ok, "name": "bad name"}, headers=hdr).status_code == 400
    assert c.post(f"/revision/{lib['sharded']}/ollama", data=ok, headers=hdr).status_code == 400
    assert c.post(f"/revision/{lib['rid']}/ollama", data=ok).status_code == 403          # cross-origin guard


def test_ollama_error_fails_job(lib):
    conn = lib["conn"]
    lib["c"].post(f"/revision/{lib['rid']}/ollama", data={"target": "pc", "name": "chat"},
                  headers={"origin": "http://lib.test"})
    broken = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="boom")))
    job = worker.claim_next(conn)
    worker.run_job(lib["s"], conn, job, None, None, broken)
    job = conn.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
    assert job["status"] == "failed" and "HTTP 500" in job["message"]


def test_push_through_port_forward_retries_as_localhost(lib):
    """Ollama bound to localhost behind Tailscale serve / SSH: 403 with empty body unless Host is local."""
    fake = lib["fake"]

    def guarded(request):
        if request.headers.get("host", "").split(":")[0] not in ("localhost", "127.0.0.1"):
            return httpx.Response(403)
        return fake(request)
    http = httpx.Client(transport=httpx.MockTransport(guarded))
    assert ollama.check(httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"version": "0.40"}) if r.headers["host"] == "localhost" else httpx.Response(403))),
        "http://100.64.0.1:11434") == "0.40"
    lib["c"].post(f"/revision/{lib['rid']}/ollama", data={"target": "pc", "name": "chat"},
                  headers={"origin": "http://lib.test"})
    conn = lib["conn"]
    job = worker.claim_next(conn)
    worker.run_job(lib["s"], conn, job, None, None, http)
    job = conn.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
    assert job["status"] == "done", job["message"]
    assert fake.created[0]["model"] == "chat"
