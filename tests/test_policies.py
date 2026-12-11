import os
import stat
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from modellocker import db, policies
from modellocker.config import Settings
from modellocker.web import create_app

H = {"origin": "http://lib.test"}
NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def ago(hours):
    return (NOW - timedelta(hours=hours)).isoformat(timespec="seconds")


@pytest.fixture
def env(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_vram_gb=16, runner_ram_gb=32,
                 prune_mode="auto", prune_grace_days=7, keep_revisions=1)
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    yield s, app.state.conn, TestClient(app, base_url="http://lib.test")
    for dirpath, dirs, files in os.walk(tmp_path):
        os.chmod(dirpath, 0o755)
        for f in files:
            os.chmod(os.path.join(dirpath, f), stat.S_IWUSR | stat.S_IRUSR)


def model(conn, s, repo, cat="llm/coding", score=None, revs=((48, 8e9),)):
    mid = conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) VALUES (?,?,?,?,?,?,?)",
                       (f"hf:{repo}", "hf", repo, repo.split("/")[1], cat, "active", db.now())).lastrowid
    ids = []
    for i, (age, size) in enumerate(revs):
        path = f"models/{cat}/{repo.replace('/', '__')}/r{i}"
        (s.root / path).mkdir(parents=True, exist_ok=True)
        (s.root / path / "m-Q4_K_M.gguf").write_bytes(b"x")
        rid = conn.execute("INSERT INTO revisions(model_id, revision, path, size, downloaded_at) VALUES (?,?,?,?,?)",
                           (mid, f"{repo}-r{i}".ljust(40, "0"), path, int(size), ago(age))).lastrowid
        conn.execute("INSERT INTO files(revision_id, relpath, size, sha256) VALUES (?,?,?,?)", (rid, "m-Q4_K_M.gguf", int(size), "ab" * 32))
        ids.append(rid)
    if score is not None:
        conn.execute("INSERT INTO benchmarks(model_key, name, value, imported_at) VALUES (?,?,?,?)",
                     (f"hf:{repo}", "LiveCodeBench", f"{score}%", db.now()))
    return mid, ids


def alias(conn, name, rid):
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES (?,?,?,?)", (name, "default", rid, db.now()))


def target(conn, name):
    return conn.execute("SELECT revision_id FROM aliases WHERE name=?", (name,)).fetchone()[0]


def test_follow_model_waits_for_soak(env):
    s, conn, c = env
    _, (old, new) = model(conn, s, "a/Coder", revs=((100, 8e9), (5, 8e9)))
    alias(conn, "coder", old)
    policies.set_policy(conn, "coder", "default", "auto", "model", soak_hours=24)
    assert policies.evaluate(conn, s, NOW) == [] and target(conn, "coder") == old       # new one is only 5 h old
    out = policies.evaluate(conn, s, NOW + timedelta(hours=20))
    assert out[0]["action"] == "upgraded" and target(conn, "coder") == new
    policies.rollback(conn, s, "coder", "default")
    assert target(conn, "coder") == old
    assert conn.execute("SELECT mode FROM alias_policies").fetchone()[0] == "notify"   # no flip-flop


def test_category_best_score_gated_on_fit_and_gain(env):
    s, conn, c = env
    _, (cur,) = model(conn, s, "a/Coder", score=60)
    _, (big,) = model(conn, s, "b/Huge", score=80, revs=((48, 200e9),))                   # does not fit 16 GB + 32 GB
    _, (better,) = model(conn, s, "c/Better", score=63)
    alias(conn, "best-coding", cur)
    policies.set_policy(conn, "best-coding", "default", "notify", "category", "LiveCodeBench", min_gain=5)
    assert policies.evaluate(conn, s, NOW) == [] and target(conn, "best-coding") == cur   # 63 < 60 + 5
    policies.set_policy(conn, "best-coding", "default", "notify", "category", "LiveCodeBench", min_gain=2)
    out = policies.evaluate(conn, s, NOW)
    assert out[0]["action"] == "suggested" and out[0]["revision_id"] == better and target(conn, "best-coding") == cur
    assert policies.evaluate(conn, s, NOW) == []                                            # same news, no repeat event
    r = c.post("/alias/policy", data={"name": "best-coding", "mode": "auto", "follow": "category", "metric": "LiveCodeBench",
                                      "min_gain": "2", "fit": "gpu", "soak_hours": "24"}, headers=H, follow_redirects=False)
    assert r.status_code == 303 and target(conn, "best-coding") == better
    page = c.get("/aliases").text
    assert "Switches by itself when a model in the same category scores higher on LiveCodeBench by 2.0+" in page and "Roll back" in page
    assert db.export(conn)["alias_policies"][0]["metric"] == "LiveCodeBench"
    assert "Huge" not in conn.execute("SELECT GROUP_CONCAT(detail) FROM events").fetchone()[0]


def test_scheduled_prune_grace_and_pin(env):
    s, conn, c = env
    _, (r0, r1, r2) = model(conn, s, "a/Coder", revs=((300, 5e9), (200, 5e9), (10, 5e9)))
    rep = policies.prune_plan(conn, s, NOW)
    assert {p["revision_id"] for p in rep["planned"]} == {r0, r1} and rep["deleted"] == []
    assert "Keep (pin)" in c.get("/storage").text
    conn.execute("UPDATE revisions SET pinned=1 WHERE id=?", (r1,))
    rep = policies.prune_plan(conn, s, NOW + timedelta(days=8))
    assert rep["deleted"] == [r0] and rep["freed_bytes"] == 5e9
    status = dict(conn.execute("SELECT id, status FROM revisions").fetchall())
    assert status == {r0: "deleted", r1: "present", r2: "present"}
    assert not (s.root / f"models/llm/coding/a__Coder/r0").exists()
    assert policies.prune_due(conn, s, NOW + timedelta(days=8, hours=1)) is False


def test_report_mode_never_deletes(env):
    s, conn, c = env
    s.prune_mode = "report"
    _, (r0, r1) = model(conn, s, "a/Coder", revs=((300, 5e9), (10, 5e9)))
    policies.prune_plan(conn, s, NOW)
    rep = policies.prune_plan(conn, s, NOW + timedelta(days=30))
    assert rep["deleted"] == [] and conn.execute("SELECT status FROM revisions WHERE id=?", (r0,)).fetchone()[0] == "present"
    assert "would be deleted" in conn.execute("SELECT detail FROM events WHERE kind='prune-report'").fetchone()[0]
