from fastapi.testclient import TestClient

from modellocker import agent, db
from modellocker.config import Settings
from modellocker.web import create_app
from tests.test_agent import rpc

H = {"origin": "http://lib.test"}


def test_views_and_collections(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3")
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c, conn = TestClient(app, base_url="http://lib.test"), app.state.conn
    ids = []
    for repo, cat in (("a/Coder-GGUF", "llm/coding"), ("b/Chat-GGUF", "llm/general"), ("c/Pic", "image/checkpoints")):
        ids.append(conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) VALUES "
                                "(?,?,?,?,?,?,?)", (f"hf:{repo}", "hf", repo, repo.split("/")[1], cat, "active", db.now())).lastrowid)
    r = c.post("/views", data={"name": "Coding", "query": "category=llm/coding&bogus=1&view=rows"}, headers=H,
               follow_redirects=False)
    assert r.headers["location"] == "/?category=llm%2Fcoding&view=rows"
    page = c.get("/").text
    assert 'href="/?category=llm%2Fcoding&amp;view=rows"' in page and ">Coding<" not in page or "Coding" in page
    c.post("/collections", data={"model_id": ids[0], "name": "Laptop kit"}, headers=H)
    c.post("/collections", data={"model_id": ids[1], "name": "laptop kit"}, headers=H)       # same slug
    page = c.get("/?collection=laptop-kit&view=rows").text
    assert "Coder-GGUF" in page and "Chat-GGUF" in page and "Pic" not in page and "<h1>Laptop kit</h1>" in page
    assert "Laptop kit" in c.get(f"/model/{ids[0]}").text
    c.post("/collections/laptop-kit/edit", data={"name": "Laptop kit", "notes": "runs on 8 GB"}, headers=H)
    assert "runs on 8 GB" in c.get("/?collection=laptop-kit").text
    key = agent.create_key(conn, "bot", ["read", "mutate"])
    out = rpc(c, "tools/call", {"name": "add_to_collection", "arguments": {"model": "c/Pic", "collection": "Art"}}, key=key).json()
    assert out["result"]["structuredContent"]["collection"] == "art"
    found = rpc(c, "tools/call", {"name": "search_library", "arguments": {"collection": "laptop-kit"}}).json()
    assert {m["repo"] for m in found["result"]["structuredContent"]["models"]} == {"a/Coder-GGUF", "b/Chat-GGUF"}
    assert {x["slug"] for x in db.export(conn)["collections"]} == {"laptop-kit", "art"}
    c.post("/collections/laptop-kit/remove", data={"model_id": ids[0]}, headers=H)
    assert "Coder-GGUF" not in c.get("/?collection=laptop-kit&view=rows").text
    c.post("/collections/art/delete", headers=H)
    assert conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0] == 1
