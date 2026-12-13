import hashlib
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from huggingface_hub import errors as hf_errors

from modellocker import db, fetch, prune, sources, watch, worker
from modellocker.config import Settings
from modellocker.web import create_app


# ---------- fakes ----------

def blob_sha1(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


@dataclass
class Lfs:
    size: int
    sha256: str
    pointer_size: int = 130


@dataclass
class Sib:
    rfilename: str
    size: int
    blob_id: str
    lfs: Lfs | None


class FakeRepo:
    def __init__(self, files: dict[str, bytes], sha: str = "a" * 40, license: str = "apache-2.0", lfs_ext=(".gguf", ".safetensors", ".bin")):
        self.files, self.sha, self.license, self.lfs_ext = files, sha, license, lfs_ext
        self.corrupt: set[str] = set()

    def siblings(self):
        out = []
        for name, data in self.files.items():
            lfs = Lfs(len(data), hashlib.sha256(data).hexdigest()) if name.endswith(self.lfs_ext) else None
            out.append(Sib(name, len(data), blob_sha1(data), lfs))
        return out


class FakeApi:
    def __init__(self):
        self.repos: dict[str, FakeRepo] = {}
        self.missing: set[str] = set()
        self.authors: dict[str, list[str]] = {}

    def model_info(self, repo_id, revision=None, files_metadata=False, token=None, **kw):
        if repo_id in self.missing:
            raise hf_errors.RepositoryNotFoundError("gone", response=SimpleNamespace(status_code=404, headers={}, request=None, url="x"))
        r = self.repos[repo_id]
        return SimpleNamespace(id=getattr(r, "renamed_to", None) or repo_id, sha=r.sha, siblings=r.siblings(),
                               card_data={"license": r.license}, gated=False)

    def list_models(self, author=None, sort=None, limit=None, token=None):
        return [SimpleNamespace(id=i, created_at=datetime.now(timezone.utc) - timedelta(days=400 if 'old' in i else 1)) for i in self.authors.get(author, [])]

    def download(self, repo_id, filename, revision=None, local_dir=None, token=None):
        r = self.repos[repo_id]
        p = Path(local_dir) / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        data = r.files[filename]
        if filename in r.corrupt:
            data = b"X" + data[1:]
        p.write_bytes(data)
        (Path(local_dir) / ".cache" / "huggingface").mkdir(parents=True, exist_ok=True)
        return str(p)


class FakeResp:
    def __init__(self, status=200, payload=None, body=b""):
        self.status_code, self.payload, self.body = status, payload, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")
        return self

    def json(self):
        return self.payload

    def iter_bytes(self, n):
        yield self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes

    def get(self, url, **kw):
        return self.routes[url]

    def stream(self, method, url, **kw):
        return self.routes[url]


@pytest.fixture
def env(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "data" / "reg.sqlite3", cap_bytes=10**9)
    s.ensure_dirs()
    conn = db.connect(s.db_path)
    api = FakeApi()
    yield s, conn, api
    for dirpath, dirs, files in os.walk(tmp_path):
        os.chmod(dirpath, 0o755)
        for f in files:
            os.chmod(os.path.join(dirpath, f), stat.S_IWUSR | stat.S_IRUSR)


def add_model(conn, repo="org/Model-GGUF", category="llm/general", patterns="", source="hf", status="approved"):
    conn.execute("INSERT INTO models(key, source, repo_id, name, category, include_patterns, status, created_at) "
                 "VALUES (?,?,?,?,?,?,?,?)", (f"{source}:{repo}", source, repo, repo.split("/")[-1], category, patterns, status, db.now()))
    return conn.execute("SELECT id FROM models WHERE key=?", (f"{source}:{repo}",)).fetchone()["id"]


def queue(conn, model_id, kind="download", revision_id=None, rev=""):
    cur = conn.execute("INSERT INTO jobs(kind, model_id, revision_id, requested_revision, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                       (kind, model_id, revision_id, rev, db.now(), db.now()))
    return cur.lastrowid


def run_next(s, conn, api, http=None):
    job = worker.claim_next(conn)
    worker.run_job(s, conn, job, api, api.download, http)
    return conn.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()


GGUF_REPO = {
    "README.md": b"# card",
    "LICENSE": b"apache",
    "model-Q4_K_M.gguf": b"q4" * 100,
    "model-Q8_0.gguf": b"q8" * 200,
    "big-docs.txt": b"x",
}


# ---------- sources ----------

@pytest.mark.parametrize("text,expected", [
    ("org/name", ("hf", "org/name", "")),
    ("https://huggingface.co/org/name", ("hf", "org/name", "")),
    ("huggingface.co/org/name/tree/abc123", ("hf", "org/name", "abc123")),
    ("https://civitai.com/models/123/cool-model?modelVersionId=456", ("civitai", "123", "456")),
    ("https://civitai.com/models/123", ("civitai", "123", "")),
])
def test_parse_sources(text, expected):
    src = sources.parse(text)
    assert (src.source, src.repo_id, src.revision) == expected


@pytest.mark.parametrize("bad", ["", "https://huggingface.co/datasets/a/b", "https://example.com/x", "civitai.com/user/x"])
def test_parse_rejects(bad):
    with pytest.raises(ValueError):
        sources.parse(bad)


def test_select_files_patterns_keep_docs():
    sibs = FakeRepo(GGUF_REPO).siblings()
    names = {s.rfilename for s in fetch.select_files(sibs, ["*Q4_K_M*"])}
    assert names == {"README.md", "LICENSE", "model-Q4_K_M.gguf", "big-docs.txt"}
    assert "model-Q8_0.gguf" in {s.rfilename for s in fetch.select_files(sibs, [])}


def test_select_skips_duplicate_unsafe_formats():
    sibs = FakeRepo({"model.safetensors": b"s", "pytorch_model.bin": b"p", "tf_model.h5": b"t", "config.json": b"{}"}).siblings()
    assert {s.rfilename for s in fetch.select_files(sibs, [])} == {"model.safetensors", "config.json"}
    only_pickle = FakeRepo({"pytorch_model.bin": b"p", "config.json": b"{}"}).siblings()
    assert "pytorch_model.bin" in {s.rfilename for s in fetch.select_files(only_pickle, [])}
    assert "pytorch_model.bin" in {s.rfilename for s in fetch.select_files(sibs, ["*.bin"])}


def test_select_ignores_large_renamed_copies(monkeypatch):
    monkeypatch.setattr(fetch, "SMALL_FILE_LIMIT", 10)
    sibs = FakeRepo({"m-Q4_K_M.gguf": b"q" * 50, "Old_Support/m-Q4_K_M.gguf_file": b"q" * 50,
                     "notes/big.txt": b"x" * 50, "README.md": b"#"}).siblings()
    assert {s.rfilename for s in fetch.select_files(sibs, ["*Q4_K_M*"])} == {"m-Q4_K_M.gguf", "README.md"}
    assert "notes/big.txt" in {s.rfilename for s in fetch.select_files(sibs, ["*Q4_K_M*", "notes/big.txt"])}


def test_safe_relpath():
    assert fetch.safe_relpath("a/b.gguf") == "a/b.gguf"
    for bad in ["../x", "/etc/passwd", "a//b"]:
        with pytest.raises(fetch.FetchError):
            fetch.safe_relpath(bad)


# ---------- downloads ----------

def test_hf_download_commits_immutable_snapshot(env):
    s, conn, api = env
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    job = run_next(s, conn, api)
    assert job["status"] == "done", job["message"]
    rev = conn.execute("SELECT * FROM revisions WHERE model_id=?", (mid,)).fetchone()
    assert rev["path"] == f"models/llm/general/org__Model-GGUF/{'a' * 40}"
    d = s.root / rev["path"]
    assert (d / "model-Q4_K_M.gguf").read_bytes() == GGUF_REPO["model-Q4_K_M.gguf"]
    assert not (d / "model-Q8_0.gguf").exists()
    assert not (d / ".cache").exists()
    assert json.loads((d / "modellocker-manifest.json").read_text())["revision"] == "a" * 40
    checks = {f["relpath"]: f["upstream_check"] for f in conn.execute("SELECT * FROM files WHERE revision_id=?", (rev["id"],))}
    assert checks["model-Q4_K_M.gguf"] == "lfs-sha256" and checks["README.md"] == "git-blob"
    m = conn.execute("SELECT * FROM models WHERE id=?", (mid,)).fetchone()
    assert m["status"] == "active" and m["license"] == "apache-2.0" and m["upstream_state"] == "ok"
    assert not os.access(d / "model-Q4_K_M.gguf", os.W_OK)
    assert (s.root / "manifests" / "library.json").exists()
    assert not list((s.root / "staging").iterdir())
    # same revision again: no second copy
    queue(conn, mid)
    assert "already archived" in run_next(s, conn, api)["message"]
    assert conn.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 1


def test_corrupt_download_fails_and_commits_nothing(env):
    s, conn, api = env
    repo = FakeRepo(GGUF_REPO)
    repo.corrupt.add("model-Q4_K_M.gguf")
    api.repos["org/Model-GGUF"] = repo
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    job = run_next(s, conn, api)
    assert job["status"] == "failed" and "sha256 mismatch" in job["message"]
    assert conn.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 0
    assert not list((s.root / "models").rglob("*.gguf"))
    assert conn.execute("SELECT status FROM models WHERE id=?", (mid,)).fetchone()[0] == "approved"


def test_pickle_goes_to_quarantine(env):
    s, conn, api = env
    api.repos["org/old"] = FakeRepo({"README.md": b"r", "pytorch_model.bin": b"pickle!"})
    mid = add_model(conn, repo="org/old")
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert rev["path"].startswith("quarantine/") and rev["quarantined"] == 1
    assert conn.execute("SELECT status FROM models WHERE id=?", (mid,)).fetchone()[0] == "quarantined"


def test_cap_is_enforced(env):
    s, conn, api = env
    s.cap_bytes = 50
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn)
    queue(conn, mid)
    job = run_next(s, conn, api)
    assert job["status"] == "failed" and "cap" in job["message"]


def test_no_matching_pattern_fails(env):
    s, conn, api = env
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q5_K_M*")
    queue(conn, mid)
    assert "no weight files match" in run_next(s, conn, api)["message"]


def test_verify_detects_corruption(env):
    s, conn, api = env
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    run_next(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert fetch.verify_revision(s, conn, rev["id"]) == "verified ok"
    f = s.root / rev["path"] / "model-Q4_K_M.gguf"
    os.chmod(f, 0o644)
    f.write_bytes(b"tampered" + f.read_bytes()[8:])
    assert fetch.verify_revision(s, conn, rev["id"]).startswith("CORRUPT")
    assert conn.execute("SELECT status FROM revisions WHERE id=?", (rev["id"],)).fetchone()[0] == "corrupt"


# ---------- civitai ----------

def civitai_routes(meta, body=b"weights", sha=None, fmt="SafeTensor"):
    sha = sha or hashlib.sha256(body).hexdigest().upper()
    ver = {"id": 456, "baseModel": "SDXL 1.0", "files": [
        {"name": "thing.safetensors", "sizeKB": len(body) / 1024, "hashes": {"SHA256": sha},
         "downloadUrl": "https://civitai.com/api/download/models/456", "metadata": {"format": fmt}}]}
    return {
        "https://civitai.com/api/v1/models/123": FakeResp(payload={"modelVersions": [{"id": 456}], **meta}),
        "https://civitai.com/api/v1/model-versions/456": FakeResp(payload=ver),
        "https://civitai.com/api/download/models/456": FakeResp(body=body),
    }


def test_civitai_download(env):
    s, conn, api = env
    mid = add_model(conn, repo="123", category="image/checkpoints", source="civitai")
    queue(conn, mid)
    job = run_next(s, conn, api, FakeHttp(civitai_routes({"allowCommercialUse": "None"})))
    assert job["status"] == "done", job["message"]
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert rev["revision"] == "v456"
    assert (s.root / rev["path"] / "thing.safetensors").read_bytes() == b"weights"
    assert (s.root / rev["path"] / "civitai-version.json").exists()
    assert conn.execute("SELECT base_model FROM models").fetchone()[0] == "SDXL 1.0"


@pytest.mark.parametrize("flag", ["poi", "minor"])
def test_civitai_refuses_excluded_models(env, flag):
    s, conn, api = env
    mid = add_model(conn, repo="123", category="image/loras", source="civitai")
    queue(conn, mid)
    job = run_next(s, conn, api, FakeHttp(civitai_routes({flag: True})))
    assert job["status"] == "failed" and "refused" in job["message"]
    assert conn.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 0


def test_civitai_hash_mismatch(env):
    s, conn, api = env
    mid = add_model(conn, repo="123", category="image/loras", source="civitai")
    queue(conn, mid)
    job = run_next(s, conn, api, FakeHttp(civitai_routes({}, sha="00" * 32)))
    assert job["status"] == "failed" and "mismatch" in job["message"]


# ---------- watch + prune ----------

def archive_revisions(s, conn, api, shas, repo="org/Model-GGUF"):
    mid = add_model(conn, repo=repo, patterns="*Q4_K_M*")
    for sha in shas:
        r = FakeRepo(GGUF_REPO, sha=sha)
        api.repos[repo] = r
        queue(conn, mid)
        assert run_next(s, conn, api)["status"] == "done"
    return mid


def test_watch_flags_updates_and_removals(env):
    s, conn, api = env
    mid = archive_revisions(s, conn, api, ["a" * 40])
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO, sha="b" * 40, license="other")
    s.watch_authors = ["someone"]
    api.authors["someone"] = ["someone/new-model", "someone/old-model"]
    report = watch.run_all(s, conn, api, None)
    assert report["summary"]["update-available"] == ["hf:org/Model-GGUF"]
    assert report["summary"]["discovered"] == ["someone/new-model"]
    kinds = {e["kind"] for e in conn.execute("SELECT kind FROM events")}
    assert {"new-revision", "license-change", "discovered"} <= kinds
    api.missing.add("org/Model-GGUF")
    watch.run_all(s, conn, api, None)
    assert conn.execute("SELECT upstream_state FROM models WHERE id=?", (mid,)).fetchone()[0] == "removed"
    assert watch.notify_text({"removed": ["hf:org/Model-GGUF"], "ok": ["x"]}).startswith("ModelLocker weekly check")
    assert watch.notify_text({"ok": ["x"]}) is None


def test_prune_keeps_newest_and_protects(env):
    s, conn, api = env
    mid = archive_revisions(s, conn, api, ["a" * 40, "b" * 40, "c" * 40])
    conn.execute("UPDATE revisions SET downloaded_at=? WHERE revision=?", ("2026-01-01T00:00:00+00:00", "a" * 40))
    cands = prune.candidates(conn, keep=2)
    assert [c["revision"] for c in cands] == ["a" * 40]
    rid = cands[0]["revision_id"]
    with pytest.raises(fetch.FetchError):
        prune.delete_revision(s, conn, rid, "wrong")
    conn.execute("UPDATE models SET upstream_state='removed' WHERE id=?", (mid,))
    assert prune.candidates(conn, keep=2) == []
    with pytest.raises(fetch.FetchError):
        prune.delete_revision(s, conn, rid, "a" * 40)
    conn.execute("UPDATE models SET upstream_state='ok' WHERE id=?", (mid,))
    path = s.root / conn.execute("SELECT path FROM revisions WHERE id=?", (rid,)).fetchone()[0]
    assert prune.delete_revision(s, conn, rid, "a" * 40) == "deleted"
    assert not path.exists()
    assert conn.execute("SELECT status FROM revisions WHERE id=?", (rid,)).fetchone()[0] == "deleted"


def test_aliased_revision_not_pruned(env):
    s, conn, api = env
    archive_revisions(s, conn, api, ["a" * 40, "b" * 40, "c" * 40])
    conn.execute("UPDATE revisions SET downloaded_at=? WHERE revision=?", ("2026-01-01T00:00:00+00:00", "a" * 40))
    rid = conn.execute("SELECT id FROM revisions WHERE revision=?", ("a" * 40,)).fetchone()[0]
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES ('best-x','default',?,?)", (rid, db.now()))
    assert prune.candidates(conn, keep=2) == []


# ---------- web ----------

@pytest.fixture
def client(env):
    s, conn, api = env
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=api.download, http_factory=lambda: None)
    return TestClient(app, base_url="http://lib.test"), s, conn, api


def test_pages_render(client):
    c, s, conn, api = client
    for path in ["/", "/add", "/jobs", "/updates", "/storage", "/aliases", "/discovered", "/healthz", "/api/export"]:
        assert c.get(path).status_code == 200, path


def test_post_requires_same_origin(client):
    c, *_ = client
    r = c.post("/add", data={"source": "org/x", "category": "llm/general"})
    assert r.status_code == 403
    r = c.post("/add", data={"source": "org/x", "category": "llm/general"}, headers={"origin": "http://evil.test"})
    assert r.status_code == 403


def test_add_download_browse_flow(client):
    c, s, conn, api = client
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    h = {"origin": "http://lib.test"}
    r = c.post("/add", data={"source": "https://huggingface.co/org/Model-GGUF", "category": "llm/coding",
                             "include_patterns": "*Q4_K_M*", "download_now": "1"}, headers=h, follow_redirects=False)
    assert r.status_code == 303
    mid = int(r.headers["location"].rsplit("/", 1)[1])
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE status='queued'").fetchone()[0] == 1
    run_next(s, conn, api)
    page = c.get(f"/model/{mid}")
    assert page.status_code == 200 and "model-Q4_K_M.gguf" in page.text
    rid = conn.execute("SELECT id FROM revisions").fetchone()[0]
    assert c.get(f"/files/{rid}/model-Q4_K_M.gguf").content == GGUF_REPO["model-Q4_K_M.gguf"]
    assert c.get(f"/files/{rid}/../../../data/reg.sqlite3").status_code == 404
    assert c.get(f"/files/{rid}/%2e%2e/%2e%2e/x").status_code == 404
    card = c.get(f"/card/{rid}?file=README.md")
    assert card.status_code == 200 and "# card" in card.text
    r = c.post("/alias", data={"name": "Best-Coding", "revision_id": rid}, headers=h, follow_redirects=False)
    assert r.status_code == 303
    assert "best-coding" in c.get("/aliases").text
    exported = c.get("/api/export").json()
    assert exported["aliases"][0]["name"] == "best-coding"


def test_card_escapes_html(client):
    c, s, conn, api = client
    api.repos["org/evil"] = FakeRepo({"README.md": b"<script>alert(1)</script>", "m.gguf": b"w"})
    mid = add_model(conn, repo="org/evil")
    queue(conn, mid)
    run_next(s, conn, api)
    rid = conn.execute("SELECT id FROM revisions").fetchone()[0]
    text = c.get(f"/card/{rid}?file=README.md").text
    assert "<script>alert(1)</script>" not in text and "&lt;script&gt;" in text


def test_discovered_dismiss_is_remembered(client):
    c, s, conn, api = client
    s.watch_authors = ["someone"]
    api.authors["someone"] = ["someone/thing"]
    watch.discover(s, conn, api)
    mid = conn.execute("SELECT id FROM models WHERE key='hf:someone/thing'").fetchone()[0]
    r = c.post(f"/model/{mid}/dismiss", headers={"origin": "http://lib.test"}, follow_redirects=False)
    assert r.status_code == 303
    assert watch.discover(s, conn, api) == []


# ---------- guarded downloads ----------

def test_guarded_download_retries_then_gives_up_and_cleans_partials(tmp_path):
    staging = tmp_path / "st"
    calls = []

    def flaky(repo_id, filename, revision=None, local_dir=None, token=None):
        calls.append(1)
        d = Path(local_dir) / ".cache" / "huggingface" / "download"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"x.{len(calls)}.incomplete").write_bytes(b"p" * 10)
        raise ConnectionError("reset")

    with pytest.raises(fetch.FetchError, match="after 3 attempts"):
        fetch.guarded_download(flaky, staging, "org/m", "m.gguf", revision="r", token=None, interval=0.01)
    assert len(calls) == 3
    assert fetch.partials(staging) == []


def test_guarded_download_watchdog_keeps_only_newest_partial(tmp_path):
    import time
    staging = tmp_path / "st"
    sizes = []

    def restarting(repo_id, filename, revision=None, local_dir=None, token=None):
        d = Path(local_dir) / ".cache" / "huggingface" / "download"
        d.mkdir(parents=True, exist_ok=True)
        for i in range(30):                      # the library restarting the transfer with new temp files
            (d / f"x.{i}.incomplete").write_bytes(b"p" * 10)
            time.sleep(0.01)
            sizes.append(len(fetch.partials(Path(local_dir))))
        raise ConnectionError("still failing")

    with pytest.raises(fetch.FetchError, match="restarted"):
        fetch.guarded_download(restarting, staging, "org/m", "m.gguf", revision="r", token=None,
                               interval=0.005, max_restarts=20)
    assert max(sizes) < 10                       # never piles up like the 727-file incident
    assert fetch.partials(staging) == []


def test_guarded_download_passes_through_success(tmp_path):
    staging = tmp_path / "st"
    out = fetch.guarded_download(lambda *a, **k: "ok", staging, "org/m", "m.gguf", revision="r", token=None)
    assert out == "ok"


def test_review_update_and_reuse_unchanged_weights(env):
    from modellocker import review
    s, conn, api = env
    api.repos["org/Model-GGUF"] = FakeRepo(dict(GGUF_REPO))
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    files = dict(GGUF_REPO, **{"README.md": b"# better card", "model-Q2_K.gguf": b"q2" * 10})
    api.repos["org/Model-GGUF"] = FakeRepo(files, sha="b" * 40)
    m = conn.execute("SELECT * FROM models WHERE id=?", (mid,)).fetchone()
    d = review.diff(s, conn, m, api, None)
    states = {r["path"]: r["state"] for r in d["rows"]}
    assert states["README.md"] == "changed" and states["model-Q4_K_M.gguf"] == "same"
    assert not d["weights_changed"] and "weights are identical" in d["verdict"]
    assert d["reused"] == len(GGUF_REPO["model-Q4_K_M.gguf"]) and "model-Q2_K.gguf" in d["new_upstream_files"]
    queue(conn, mid)
    job = run_next(s, conn, api)
    assert job["status"] == "done" and "1 unchanged file reused" in job["message"], job["message"]
    old, new = conn.execute("SELECT path FROM revisions WHERE model_id=? ORDER BY id", (mid,)).fetchall()
    a, b = s.root / old["path"] / "model-Q4_K_M.gguf", s.root / new["path"] / "model-Q4_K_M.gguf"
    assert os.stat(a).st_ino == os.stat(b).st_ino                         # hard link, no second copy
    api.repos["org/Model-GGUF"] = FakeRepo(dict(files, **{"model-Q4_K_M.gguf": b"Q4" * 100}), sha="c" * 40)
    d = review.diff(s, conn, m, api, None)
    assert d["weights_changed"] and "different model file" in d["verdict"]


def test_pause_resume_cancel_and_parallel_guard(env):
    s, conn, api = env
    files = {"README.md": b"#", "a-Q4_K_M-00001-of-00002.gguf": b"a" * 50, "a-Q4_K_M-00002-of-00002.gguf": b"b" * 50}
    api.repos["org/Model-GGUF"] = FakeRepo(files)
    mid = add_model(conn)
    jid = queue(conn, mid)
    calls = []
    real = api.download

    def download(repo_id, filename, **kw):
        calls.append(filename)
        out = real(repo_id, filename, **{k: v for k, v in kw.items() if k != "tqdm_class"})
        if filename.endswith("00001-of-00002.gguf"):
            conn.execute("UPDATE jobs SET control='pause' WHERE id=?", (jid,))     # user clicks Pause mid-job
        return out
    job = worker.claim_next(conn)
    worker.run_job(s, conn, job, api, download, None)
    j = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    assert j["status"] == "paused" and j["control"] == ""
    assert conn.execute("SELECT status FROM models WHERE id=?", (mid,)).fetchone()[0] == "approved"
    conn.execute("UPDATE jobs SET status='queued' WHERE id=?", (jid,))            # Resume
    calls.clear()
    worker.run_job(s, conn, worker.claim_next(conn), api, download, None)
    assert conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "done"
    assert "a-Q4_K_M-00001-of-00002.gguf" not in calls                         # finished file not fetched again
    # cancel removes staging; two downloads of one model never run at once
    api.repos["org/Model-GGUF"] = FakeRepo(files, sha="b" * 40)
    j1, j2 = queue(conn, mid), queue(conn, mid)
    first = worker.claim_next(conn)
    assert first["id"] == j1 and worker.claim_next(conn) is None
    conn.execute("UPDATE jobs SET control='cancel' WHERE id=?", (j1,))
    worker.run_job(s, conn, first, api, api.download, None)
    j = conn.execute("SELECT * FROM jobs WHERE id=?", (j1,)).fetchone()
    assert j["status"] == "cancelled" and not (j["staging"] and Path(j["staging"]).exists())
    assert worker.claim_next(conn)["id"] == j2


def test_plain_errors():
    from modellocker.errors import explain
    assert "gated" in explain("GatedRepoError: 401 Client Error")
    assert "full" in explain("OSError: [Errno 28] No space left on device")
    assert "smaller quant" in explain("Ollama: model requires more system memory (12 GiB) than is available")
    assert explain("zoom room 1429 bytes") == "" and explain(None) == ""
