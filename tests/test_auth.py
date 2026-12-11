from fastapi.testclient import TestClient

from modellocker import agent, auth, db
from modellocker.config import Settings
from modellocker.web import create_app

H = {"origin": "http://lib.test"}


def make(tmp_path, downloads="open"):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", password_hash=auth.hash_password("hunter2!"),
                 downloads=downloads, anon_scopes=[])
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    return app, TestClient(app, base_url="http://lib.test")


def test_password_hash_roundtrip():
    h = auth.hash_password("pw")
    assert auth.check_password("pw", h) and not auth.check_password("nope", h) and not auth.check_password("pw", "junk")


def test_pages_need_sign_in(tmp_path):
    app, c = make(tmp_path)
    r = c.get("/?view=rows", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/%3Fview%3Drows"
    assert c.get("/api/export").status_code == 401
    assert c.post("/add", data={"source": "a/b", "category": "other"}, headers=H).status_code == 401
    assert c.get("/healthz").status_code == 200 and c.get("/static/style.css").status_code == 200
    r = c.post("/login", data={"password": "wrong", "next": "/"}, headers=H, follow_redirects=False)
    assert "Wrong" in r.headers["location"] and auth.COOKIE not in r.cookies
    r = c.post("/login", data={"password": "hunter2!", "next": "//evil.example"}, headers=H, follow_redirects=False)
    assert r.headers["location"] == "/" and auth.COOKIE in r.cookies
    assert c.get("/").status_code == 200 and "Sign out" in c.get("/").text
    c.post("/logout", data={"everywhere": "1"}, headers=H)
    c.cookies.set(auth.COOKIE, r.cookies[auth.COOKIE])                  # old cookie: secret rotated
    assert c.get("/", follow_redirects=False).status_code == 303


def test_api_keys_and_download_modes(tmp_path):
    app, c = make(tmp_path)
    key = agent.create_key(app.state.conn, "bot", ["read"])
    assert c.get("/api/export", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert c.get("/dl/nothing").status_code == 404                         # open downloads: reaches the route
    rpc = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "search_library", "arguments": {}}}).json()
    assert rpc["result"]["isError"]                                        # no anonymous scopes with a password
    app2, c2 = make(tmp_path / "k", downloads="key")
    assert c2.get("/dl/nothing").status_code == 401 and c2.get("/hf/api/models/a/b").status_code == 401
    key2 = agent.create_key(app2.state.conn, "hf", ["read"])
    assert c2.get("/dl/nothing", headers={"Authorization": f"Bearer {key2}"}).status_code == 404


def test_limiter():
    lim = auth.Limiter()
    for _ in range(5):
        lim.fail("1.2.3.4")
    assert lim.blocked("1.2.3.4") and not lim.blocked("5.6.7.8")
