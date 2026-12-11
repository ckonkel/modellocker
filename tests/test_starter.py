import json

from tests.test_library import client, env  # noqa: F401 - fixtures

H = {"origin": "http://lib.test"}


def test_starter_page_and_queue(client, tmp_path, monkeypatch):
    c, s, conn, api = client
    lst = tmp_path / "starter.json"
    lst.write_text(json.dumps([
        {"source": "org/Small-GGUF", "category": "llm/general", "tier": "llm-gpu", "patterns": ["*Q4_K_M*"],
         "why": "A small all-rounder", "revision": "a" * 40, "license": "mit", "gated": False, "size": 4e9},
        {"source": "org/Huge-GGUF", "category": "llm/general", "tier": "llm-archive", "patterns": [],
         "why": "Too big for most", "revision": "b" * 40, "license": "mit", "gated": False, "size": 400e9},
    ]))
    s.starter_list = lst
    r = c.get("/starter")
    assert r.status_code == 200
    assert "Small-GGUF" in r.text and "A small all-rounder" in r.text and "Too big" in r.text
    r = c.post("/starter", data={"source": ["org/Small-GGUF"]}, headers=H, follow_redirects=False)
    assert r.status_code in (302, 303)
    m = conn.execute("SELECT id, include_patterns FROM models WHERE key='hf:org/Small-GGUF'").fetchone()
    assert m and m["include_patterns"] == "*Q4_K_M*"
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE model_id=? AND kind='download'", (m["id"],)).fetchone()[0] == 1
    assert conn.execute("SELECT 1 FROM models WHERE key='hf:org/Huge-GGUF'").fetchone() is None
    assert "queued" in c.get("/starter").text   # already queued shows as such


def test_empty_library_shows_welcome(client):
    c, s, conn, api = client
    r = c.get("/")
    assert "Welcome to your model archive" in r.text and "/starter" in r.text
