import os
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from modellocker import __version__, collections as coll, db, recovery
from modellocker.config import Settings
from modellocker.web import create_app
from modellocker.worker import Worker
from tests.test_library import GGUF_REPO, FakeRepo, add_model, env, queue, run_next  # noqa: F401 - env is a fixture


def archive(s, conn, api):
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    return mid


def test_rebuild_from_the_models_after_losing_the_registry(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    conn.execute("UPDATE models SET notes='keep me' WHERE id=?", (mid,))
    conn.execute("UPDATE revisions SET pinned=1")
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES ('coder','default',?,?)",
                 (rev["id"], db.now()))
    conn.execute("INSERT INTO benchmarks(model_key, name, value, imported_at) VALUES ('hf:org/Model-GGUF','MMLU','71.2',?)",
                 (db.now(),))
    conn.execute("INSERT INTO alias_policies(name, profile, mode, updated_at) VALUES ('coder','default','notify',?)", (db.now(),))
    cid = coll.get_or_create(conn, "Daily drivers")
    coll.add(conn, cid, mid)
    db.write_manifest(conn, s.root)
    conn.close()
    s.db_path.unlink()
    for side in ("-wal", "-shm"):
        s.db_path.with_name(s.db_path.name + side).unlink(missing_ok=True)

    conn = db.connect(s.db_path)
    dry = recovery.rebuild(s, conn, dry_run=True, say=lambda _m: None)
    assert dry["added_revisions"] == 1 and conn.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 0
    rep = recovery.rebuild(s, conn, verify=True, say=lambda _m: None)
    assert rep["added_revisions"] == 1 and rep["added_models"] == 1 and not rep["problems"], rep
    assert rep["aliases"] == 1 and rep["collections"] == 1 and rep["policies"] == 1
    assert conn.execute("SELECT value FROM benchmarks WHERE model_key='hf:org/Model-GGUF'").fetchone()[0] == "71.2"
    m = conn.execute("SELECT * FROM models").fetchone()
    assert m["key"] == "hf:org/Model-GGUF" and m["category"] == "llm/general" and m["notes"] == "keep me"
    r = conn.execute("SELECT * FROM revisions").fetchone()
    assert r["path"] == rev["path"] and r["status"] == "present" and r["pinned"] == 1 and r["last_verified"]
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == n_files
    assert conn.execute("SELECT r.revision FROM aliases a JOIN revisions r ON r.id=a.revision_id").fetchone()[0] == "a" * 40
    # running it again changes nothing
    again = recovery.rebuild(s, conn, say=lambda _m: None)
    assert again["known"] == 1 and again["added_revisions"] == 0


def test_rebuild_reads_manifests_written_before_the_rename(env):
    s, conn, api = env
    archive(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    d = s.rev_dir(rev)
    d.chmod(0o755)   # revision folders are read-only
    (d / "modellocker-manifest.json").rename(d / "ai-library-manifest.json")
    d.chmod(0o555)
    conn.close()
    for side in ("", "-wal", "-shm"):
        s.db_path.with_name(s.db_path.name + side).unlink(missing_ok=True)
    conn = db.connect(s.db_path)
    rep = recovery.rebuild(s, conn, verify=True, say=lambda _m: None)
    assert rep["added_revisions"] == 1 and not rep["problems"], rep


def test_rebuild_marks_damaged_revisions(env):
    s, conn, api = env
    archive(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    conn.execute("DELETE FROM files")
    conn.execute("DELETE FROM revisions")
    p = s.root / rev["path"] / "model-Q4_K_M.gguf"
    os.chmod(p, 0o644)
    p.write_bytes(b"q5" * 100)                       # same size, different bytes
    assert not recovery.rebuild(s, conn, say=lambda _m: None)["problems"]   # sizes only: not caught
    conn.execute("DELETE FROM files")
    conn.execute("DELETE FROM revisions")
    rep = recovery.rebuild(s, conn, verify=True, say=lambda _m: None)
    assert "SHA-256 differs" in rep["problems"][0]
    assert conn.execute("SELECT status FROM revisions").fetchone()[0] == "corrupt"


def test_snapshot_is_consistent_and_leaves_out_the_session_secret(env):
    s, conn, api = env
    archive(s, conn, api)
    db.kv_set(conn, "session_secret", "s3cret")
    assert recovery.snapshot_due(conn, s)
    path = recovery.snapshot(s, conn)
    assert path.parent == s.root / "registry-backups"
    snap = sqlite3.connect(path)
    assert snap.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] == 1
    assert snap.execute("SELECT v FROM kv WHERE k='session_secret'").fetchone() is None
    snap.close()
    assert oct(path.stat().st_mode & 0o777) == "0o600" or os.name == "nt"
    assert not recovery.snapshot_due(conn, s)
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    assert recovery.snapshot_due(conn, s, now=later)
    s.registry_snapshots = 2
    for i in range(4):
        (path.parent / f"registry-2000010{i}-000000.sqlite3").write_bytes(b"old")
    recovery.snapshot(s, conn)
    assert len(list(path.parent.glob("registry-2*.sqlite3"))) == 2
    s.registry_snapshots = 0
    assert not recovery.snapshot_due(conn, s)


def test_copy_kept_before_an_upgrade(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "data" / "reg.sqlite3")
    s.ensure_dirs()
    assert recovery.before_upgrade(s) is None                 # fresh install: nothing to keep
    create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    assert recovery.before_upgrade(s) is None                 # same version
    c = db.connect(s.db_path)
    db.kv_set(c, "app_version", "0.1.0")
    c.close()
    kept = recovery.before_upgrade(s)
    assert kept and kept.name.startswith(f"before-{__version__}-")


def test_healthz_fails_when_a_worker_thread_died(tmp_path, monkeypatch):
    monkeypatch.setattr(Worker, "run", lambda self: self.stop_event.wait())   # idle threads, no network
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "data" / "reg.sqlite3")
    app = create_app(s, start_worker=True, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c = TestClient(app)
    assert c.get("/healthz").status_code == 200
    w = app.state.worker
    w.stop_event.set()
    w.join(timeout=10)
    r = c.get("/healthz")
    assert r.status_code == 503 and w.name in r.json()["dead_threads"]
    for t in [*app.state.workers, app.state.pusher]:
        t.stop_event.set()


def test_rebuild_without_library_json_keeps_two_part_categories(env):
    s, conn, api = env
    archive(s, conn, api)
    (s.root / "manifests" / "library.json").unlink(missing_ok=True)
    conn.close()
    s.db_path.unlink()
    for side in ("-wal", "-shm"):
        s.db_path.with_name(s.db_path.name + side).unlink(missing_ok=True)
    conn = db.connect(s.db_path)
    recovery.rebuild(s, conn, say=lambda _m: None)
    assert conn.execute("SELECT category FROM models").fetchone()[0] == "llm/general"


def test_snapshots_leave_out_tokens_and_the_webhook(env):
    s, conn, api = env
    archive(s, conn, api)
    conn.execute("INSERT INTO source_keys(name, value, set_at) VALUES ('huggingface','hf_secret',?)", (db.now(),))
    db.kv_set(conn, "setting:MODELLOCKER_NOTIFY_URL", "https://hooks.example/secret")
    snap = sqlite3.connect(recovery.snapshot(s, conn))
    assert snap.execute("SELECT COUNT(*) FROM source_keys").fetchone()[0] == 0
    assert snap.execute("SELECT v FROM kv WHERE k='setting:MODELLOCKER_NOTIFY_URL'").fetchone() is None
    snap.close()
