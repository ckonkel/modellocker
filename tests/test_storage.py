import hashlib
import os
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from modellocker import db, prune, storage, worker
from modellocker.config import Settings
from modellocker.web import create_app
from tests.test_library import FakeApi, FakeRepo, GGUF_REPO, add_model, queue

H = {"origin": "http://lib.test"}


class FakeStore:
    objects: dict = {}

    def __init__(self, settings):
        self.prefix = "lib"

    def target(self, rel):
        return f"s3://bucket/{self.prefix}/{rel}"

    def head(self, rel):
        o = self.objects.get(rel)
        return {"size": len(o[0]), "sha256": o[1]} if o else None

    def upload(self, path, rel, sha):
        self.objects[rel] = (Path(path).read_bytes(), sha)

    def download(self, rel, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(self.objects[rel][0])


@pytest.fixture
def env(tmp_path, monkeypatch):
    FakeStore.objects = {}
    monkeypatch.setattr(storage, "store_factory", FakeStore)
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", locations={"fast": tmp_path / "nvme"},
                 s3_url="s3://bucket/lib", s3_auto=True)
    api = FakeApi()
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=api.download, http_factory=lambda: None)
    yield s, app.state.conn, api, TestClient(app, base_url="http://lib.test")
    for dirpath, dirs, files in os.walk(tmp_path):
        os.chmod(dirpath, 0o755)
        for f in files:
            os.chmod(os.path.join(dirpath, f), stat.S_IWUSR | stat.S_IRUSR)


def drain(s, conn, api):
    while (job := worker.claim_next(conn)) is not None:
        worker.run_job(s, conn, job, api, api.download, None)
    return conn.execute("SELECT kind, status, message FROM jobs ORDER BY id").fetchall()


def test_location_move_backup_restore(env):
    s, conn, api, c = env
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    conn.execute("UPDATE models SET location='fast' WHERE id=?", (mid,))
    queue(conn, mid)
    jobs = drain(s, conn, api)
    assert [(j["kind"], j["status"]) for j in jobs] == [("download", "done"), ("backup", "done")], [dict(j) for j in jobs]
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert rev["location"] == "fast" and (s.root.parent / "nvme" / rev["path"] / "model-Q4_K_M.gguf").exists()
    assert any(k.endswith("model-Q4_K_M.gguf") for k in FakeStore.objects)
    page = c.get(f"/model/{mid}").text
    assert "off-site copy" in page and "on fast" in page
    assert c.get(f"/files/{rev['id']}/model-Q4_K_M.gguf").content == GGUF_REPO["model-Q4_K_M.gguf"]
    c.post(f"/revision/{rev['id']}/move", data={"location": "main"}, headers=H)
    drain(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert rev["location"] == "" and (s.root / rev["path"] / "model-Q4_K_M.gguf").exists()
    assert not (s.root.parent / "nvme" / rev["path"]).exists()
    # damage locally, restore from the off-site copy
    p = s.root / rev["path"] / "model-Q4_K_M.gguf"
    os.chmod(p, 0o644)
    p.write_bytes(b"broken")
    conn.execute("UPDATE revisions SET status='corrupt' WHERE id=?", (rev["id"],))
    assert "Restore from off-site copy" in c.get(f"/model/{mid}").text
    c.post(f"/revision/{rev['id']}/restore", data={}, headers=H)
    jobs = drain(s, conn, api)
    assert jobs[-1]["status"] == "done", jobs[-1]["message"]
    assert p.read_bytes() == GGUF_REPO["model-Q4_K_M.gguf"]
    assert conn.execute("SELECT status FROM revisions").fetchone()[0] == "present"
    page = c.get("/storage").text
    assert "fast" in page and "1 revision backed up" in page


def test_move_refuses_damaged_copy(env):
    s, conn, api, c = env
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    drain(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    p = s.root / rev["path"] / "model-Q4_K_M.gguf"
    os.chmod(p, 0o644)
    p.write_bytes(b"broken")
    with pytest.raises(Exception, match="does not match"):
        storage.move_revision(s, conn, rev["id"], "fast")
    assert p.exists() and conn.execute("SELECT location FROM revisions").fetchone()[0] == ""
