import sqlite3

import pytest

from modellocker import benchmarks, db, evals
from modellocker.config import Settings
from test_benchmarks import DATA, setup


def test_resolve_modes():
    pub = [{"name": "Arena", "value": "1320", "url": ""}]
    assert evals.resolve("", "published", "gpu", pub)["rows"] == pub
    off = evals.resolve("off", "published", "gpu", pub)
    assert off["rows"] == [] and not off["inherited"]
    assert evals.resolve("", "off", "gpu", pub)["inherited"]
    loc = evals.resolve("local", "published", "no", pub)
    assert loc["rows"] == pub and "too big" in loc["note"]
    assert "not run yet" in evals.resolve("local", "published", "gpu", pub)["note"]
    own = [{"name": "smoke", "value": "9/10", "url": ""}]
    assert evals.resolve("local", "published", "gpu", pub, own)["local"]


def test_bad_default_is_refused(monkeypatch):
    monkeypatch.setenv("MODELLOCKER_EVALS", "sometimes")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("MODELLOCKER_EVALS", "OFF")
    assert Settings.from_env().evals == "off"


def test_old_database_gets_eval_mode_column(tmp_path):
    path = tmp_path / "old.sqlite3"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE models (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, source TEXT NOT NULL, "
                "repo_id TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, created_at TEXT NOT NULL)")
    raw.commit()
    raw.close()
    conn = db.connect(path)
    assert "eval_mode" in {r["name"] for r in conn.execute("PRAGMA table_info(models)")}
    db.connect(path).close()                     # second run is a no-op


def test_eval_mode_in_ui(tmp_path):
    from fastapi.testclient import TestClient
    from modellocker.web import create_app
    s, conn = setup(tmp_path)
    benchmarks.apply(conn, s.root, DATA)
    c = TestClient(create_app(s, start_worker=False, api_factory=lambda: None, download=None,
                              http_factory=lambda: None), base_url="http://lib.test")
    mid = conn.execute("SELECT id FROM models WHERE key='hf:ornith-ai/Ornith-1.5-9B-GGUF'").fetchone()["id"]
    hdr = {"origin": "http://lib.test"}
    form = {"name": "Ornith", "category": "llm/coding", "status": "approved", "eval_mode": "off"}
    assert c.post(f"/model/{mid}/edit", data=form, headers=hdr, follow_redirects=False).status_code == 303
    assert "Evals are off for this model" in c.get(f"/model/{mid}").text
    assert "SWE-bench Verified 62%" not in c.get("/").text
    form["eval_mode"] = "local"
    c.post(f"/model/{mid}/edit", data=form, headers=hdr, follow_redirects=False)
    page = c.get("/").text
    assert "local · pending" in page and "SWE-bench Verified 62%" in page
    form["eval_mode"] = "bogus"
    assert c.post(f"/model/{mid}/edit", data=form, headers=hdr, follow_redirects=False).status_code == 400
