"""Fixes from the public-readiness audit."""
import json

import pytest

from modellocker import db, netguard
from modellocker.agent import log_call
from modellocker.auth import safe_next


def test_redact_hides_tokens_and_secret_settings():
    out = db.redact({"source": "huggingface", "token": "hf_abcdefghijklmnopqrstuvwxyz123",
                     "values": {"MODELLOCKER_NOTIFY_URL": "https://hooks.example/x", "MODELLOCKER_WATCH_HOURS": "24"}})
    assert out["token"] == db.HIDDEN and out["source"] == "huggingface"
    assert out["values"]["MODELLOCKER_NOTIFY_URL"] == db.HIDDEN and out["values"]["MODELLOCKER_WATCH_HOURS"] == "24"
    assert db.redact({"token": ""}) == {"token": ""}
    assert db.HIDDEN in db.redact_text("bad token hf_abcdefghijklmnopqrstuvwxyz123 refused")
    sha = "a" * 64
    assert db.redact_text(f"archived at {sha}") == f"archived at {sha}"


def test_log_call_and_migration_scrub(tmp_path):
    conn = db.connect(tmp_path / "r.sqlite3")
    log_call(conn, None, "set_source_key", {"source": "civitai", "token": "c" * 32}, True)
    assert "c" * 32 not in conn.execute("SELECT args FROM api_log").fetchone()[0]
    conn.execute("INSERT INTO api_log(at, key_id, tool, args, ok, detail) VALUES (?,?,?,?,?,?)",
                 (db.now(), None, "set_source_key", json.dumps({"token": "hf_" + "x" * 30}), 1, ""))
    db.kv_set(conn, "api-log-redacted", "0")
    db.migrate(conn)
    assert all("hf_x" not in r[0] for r in conn.execute("SELECT args FROM api_log"))


@pytest.mark.parametrize("target,ok", [("/model/3", True), ("/", True), ("//evil.com", False), ("/\\evil.com", False),
                                       ("https://evil.com", False), ("/\tevil", False)])
def test_safe_next(target, ok):
    assert (safe_next(target) == target) is ok




def test_host_rules(monkeypatch):
    assert netguard.host_allowed("localhost:8770") and netguard.host_allowed("192.168.1.20:8770")
    assert netguard.host_allowed("[::1]:8770") and netguard.host_allowed("nas:8770")
    assert netguard.host_allowed("nas.local") and netguard.host_allowed("box.tail1234.ts.net")
    assert not netguard.host_allowed("attacker.com") and not netguard.host_allowed("models.example.org:443")
    assert netguard.host_allowed("models.example.org", "https://models.example.org")
    monkeypatch.setenv("MODELLOCKER_ALLOWED_HOSTS", "models.example.org, other.example.net")
    assert netguard.host_allowed("other.example.net:8770")


def test_blocked_addresses():
    for ip in ("169.254.169.254", "fe80::1", "100.100.100.200", "fd00:ec2::254", "::ffff:169.254.169.254"):
        assert netguard.blocked_address(ip), ip
    for ip in ("192.168.1.20", "10.0.0.5", "8.8.8.8", "::1"):
        assert not netguard.blocked_address(ip), ip


def test_fetch_guard_refuses_metadata(monkeypatch):
    import httpx
    monkeypatch.setattr(netguard.socket, "getaddrinfo", lambda h, p: [(2, 1, 6, "", ("169.254.169.254", 0))])
    with pytest.raises(netguard.BlockedAddress):
        netguard.check_request(httpx.Request("GET", "http://metadata.example/latest"))


def _app(tmp_path, password=None):
    from fastapi.testclient import TestClient
    from modellocker import auth
    from modellocker.config import Settings
    from modellocker.web import create_app
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3",
                 password_hash=auth.hash_password(password) if password else None)
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    return app, TestClient


def test_sign_out_everywhere_needs_a_session(tmp_path):
    from modellocker import auth
    app, TC = _app(tmp_path, "hunter2!")
    c = TC(app, base_url="http://lib.test")
    H = {"origin": "http://lib.test"}
    r = c.post("/login", data={"password": "hunter2!", "next": "/"}, headers=H, follow_redirects=False)
    cookie = r.cookies[auth.COOKIE]
    stranger = TC(app, base_url="http://lib.test")
    stranger.post("/logout", data={"everywhere": "1"}, headers=H)
    c.cookies.set(auth.COOKIE, cookie)
    assert c.get("/", follow_redirects=False).status_code == 200          # still signed in
    r = c.post("/login", data={"password": "hunter2!", "next": "/\\evil.example"}, headers=H, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_unknown_host_refused_without_password(tmp_path):
    app, TC = _app(tmp_path)
    r = TC(app, base_url="http://attacker.example.com").get("/")
    assert r.status_code == 421 and "MODELLOCKER_ALLOWED_HOSTS" in r.text
    assert TC(app, base_url="http://attacker.example.com").get("/healthz").status_code == 200   # uptime checks
    ok = TC(app, base_url="http://nas:8770").get("/")
    assert ok.status_code == 200
    assert ok.headers["x-content-type-options"] == "nosniff" and ok.headers["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in ok.headers["content-security-policy"]
    app2, _ = _app(tmp_path / "b", "pw-pw-pw")
    assert TC(app2, base_url="http://models.example.com").get("/healthz").status_code == 200   # password: any name


def test_missing_pages_are_pages(tmp_path):
    app, TC = _app(tmp_path)
    c = TC(app, base_url="http://nas:8770")
    page = {"accept": "text/html"}
    for path in ("/nope-nothing", "/model/does-not-exist", "/model/999999"):
        r = c.get(path, headers=page)
        assert r.status_code == 404 and "Back to the library" in r.text, path
    assert c.get("/api/models/999999", headers=page).headers["content-type"].startswith("application/json")
    assert c.get("/nope").json() == {"detail": "Not Found"}               # scripts still get JSON
