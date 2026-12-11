import hashlib
import json
import os
import stat

import pytest
from fastapi.testclient import TestClient

from modellocker import db, importer, worker
from modellocker.config import Settings
from modellocker.web import create_app

H = {"origin": "http://lib.test"}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def blob_sha1(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()


@pytest.fixture
def env(tmp_path):
    imp = tmp_path / "import"
    # Hugging Face cache: snapshots are symlinks into blobs named by sha256 (LFS) or git sha1
    repo = imp / "hf" / "models--org--Chat-GGUF"
    snap = repo / "snapshots" / ("a" * 40)
    (repo / "blobs").mkdir(parents=True)
    snap.mkdir(parents=True)
    weights, card = b"GGUF" + b"w" * 200, b"# card"
    for data, name, blobname in ((weights, "Chat-Q4_K_M.gguf", sha(weights)), (card, "README.md", blob_sha1(card))):
        (repo / "blobs" / blobname).write_bytes(data)
        os.symlink(repo / "blobs" / blobname, snap / name)
    # Ollama store
    ol = imp / "ollama"
    (ol / "blobs").mkdir(parents=True)
    model, tmpl = b"GGUF" + b"o" * 100, b"{{ .Prompt }}"
    for data in (model, tmpl):
        (ol / "blobs" / f"sha256-{sha(data)}").write_bytes(data)
    mf = ol / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / "8b"
    mf.parent.mkdir(parents=True)
    mf.write_text(json.dumps({"layers": [
        {"mediaType": "application/vnd.ollama.image.model", "digest": f"sha256:{sha(model)}", "size": len(model)},
        {"mediaType": "application/vnd.ollama.image.template", "digest": f"sha256:{sha(tmpl)}", "size": len(tmpl)}]}))
    # plain folders: a loose file in the root, and a diffusers-style folder
    plain = imp / "plain"
    (plain / "sdxl-thing" / "unet").mkdir(parents=True)
    (plain / "loose-Q8_0.gguf").write_bytes(b"GGUF" + b"l" * 50)
    (plain / "sdxl-thing" / "model_index.json").write_text("{}")
    (plain / "sdxl-thing" / "unet" / "diffusion.safetensors").write_bytes(b"s" * 80)
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3",
                 import_dirs=[imp / "hf", imp / "ollama", plain])
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    yield {"s": s, "app": app, "conn": app.state.conn, "c": TestClient(app, base_url="http://lib.test"), "repo": repo,
           "snap": snap, "weights": weights}
    for dirpath, dirs, files in os.walk(tmp_path):
        os.chmod(dirpath, 0o755)
        for f in files:
            p = os.path.join(dirpath, f)
            if not os.path.islink(p):
                os.chmod(p, stat.S_IWUSR | stat.S_IRUSR)


def run_jobs(env):
    conn, s = env["conn"], env["s"]
    while (job := worker.claim_next(conn)) is not None:
        worker.run_job(s, conn, job, None, None, None)


def test_scan_recognises_each_kind(env):
    cands = {c.name: c for c in importer.scan(env["conn"], env["s"].import_dirs)}
    assert set(cands) == {"Chat-GGUF", "qwen3:8b", "loose-Q8_0", "sdxl-thing"}
    hf = cands["Chat-GGUF"]
    assert (hf.source, hf.repo_id, hf.revision, hf.category) == ("hf", "org/Chat-GGUF", "a" * 40, "llm/general")
    assert {f["check"] for f in hf.files} == {"lfs-sha256", "git-blob"}
    ol = cands["qwen3:8b"]
    assert ol.source == "ollama" and ol.repo_id == "library/qwen3:8b"
    assert {f["rel"] for f in ol.files} == {"model.gguf", "template", "ollama-manifest.json"}
    assert cands["sdxl-thing"].category == "image/checkpoints" and len(cands["sdxl-thing"].files) == 2
    assert cands["loose-Q8_0"].source == "local"


def test_import_through_ui_verifies_and_archives(env):
    c, conn = env["c"], env["conn"]
    page = c.get("/import?scan=1").text
    assert "Chat-GGUF" in page and "Hugging Face cache" in page
    cands = {x.name: x for x in importer.scan(conn, env["s"].import_dirs)}
    r = c.post("/import", data={"pick": [cands["Chat-GGUF"].id, cands["qwen3:8b"].id, cands["loose-Q8_0"].id],
                                f"cat_{cands['loose-Q8_0'].id}": "llm/coding", "mode": "copy"}, headers=H, follow_redirects=False)
    assert r.headers["location"] == "/jobs"
    run_jobs(env)
    jobs = conn.execute("SELECT status, message FROM jobs ORDER BY id").fetchall()
    assert all(j["status"] == "done" for j in jobs), [dict(j) for j in jobs]
    assert "2 checked against the source's hashes" in jobs[0]["message"]
    m = conn.execute("SELECT * FROM models WHERE key='hf:org/Chat-GGUF'").fetchone()
    rev = conn.execute("SELECT * FROM revisions WHERE model_id=?", (m["id"],)).fetchone()
    assert rev["revision"] == "a" * 40 and (env["s"].root / rev["path"] / "Chat-Q4_K_M.gguf").read_bytes() == env["weights"]
    assert m["track"] == 1
    loose = conn.execute("SELECT * FROM models WHERE source='local'").fetchone()
    assert loose["category"] == "llm/coding" and loose["track"] == 0
    assert conn.execute("SELECT revision FROM revisions WHERE model_id=?", (loose["id"],)).fetchone()[0].startswith("local-")
    assert env["snap"].joinpath("Chat-Q4_K_M.gguf").exists()                     # originals untouched
    again = {x.name: x for x in importer.scan(conn, env["s"].import_dirs)}
    assert again["Chat-GGUF"].in_library == m["id"] and again["loose-Q8_0"].in_library


def test_damaged_file_is_refused(env):
    blob = env["repo"] / "blobs" / sha(env["weights"])
    blob.write_bytes(b"GGUF" + b"X" * 200)                                       # same size, different bytes
    cand = next(x for x in importer.scan(env["conn"], env["s"].import_dirs) if x.name == "Chat-GGUF")
    env["c"].post("/import", data={"pick": [cand.id]}, headers=H)
    run_jobs(env)
    job = env["conn"].execute("SELECT * FROM jobs").fetchone()
    assert job["status"] == "failed" and "damaged" in job["message"] and "Chat-Q4_K_M.gguf" in job["message"]
    assert env["conn"].execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 0
