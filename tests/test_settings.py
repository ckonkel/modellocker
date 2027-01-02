"""The Settings page: saved values, environment locks, validation, MCP."""
from modellocker import appsettings, db
from modellocker.config import Settings
from test_agent import rpc
from test_network import lib  # noqa: F401  (fixture)

SAME = {"Origin": "http://lib.test"}


def _form(s: Settings, **changes) -> dict:
    form = {r["f"].env: r["value"] for r in appsettings.rows(s)}
    form.update(changes)
    return form


def test_save_applies_now_and_after_restart(lib, tmp_path):  # noqa: F811
    c, conn, s = lib["c"], lib["conn"], lib["s"]
    page = c.get("/settings")
    assert page.status_code == 200 and "Check upstream every" in page.text and 'href="/settings"' in page.text
    form = _form(s, MODELLOCKER_WATCH_HOURS="24", MODELLOCKER_CAP_GB="500", MODELLOCKER_MAINTENANCE_HOURS="22-6",
                 MODELLOCKER_WATCH_AUTHORS="Qwen, google", MODELLOCKER_EVALS="off")
    form.pop("MODELLOCKER_PICTURES")                         # an unticked checkbox sends only the hidden 0
    r = c.post("/settings", headers=SAME, data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/settings?saved=1"
    assert (s.watch_interval_hours, s.cap_bytes, s.maintenance_hours) == (24, 500 * 10**9, (22, 6))
    assert s.watch_authors == ["Qwen", "google"] and s.evals == "off" and s.fetch_pictures is False
    # a fresh process reads them back
    fresh = Settings(root=s.root, db_path=s.db_path)
    appsettings.apply(conn, fresh)
    assert (fresh.watch_interval_hours, fresh.cap_bytes, fresh.fetch_pictures) == (24, 500 * 10**9, False)
    # back to the default: nothing stored
    c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_WATCH_HOURS="168"))
    assert db.kv_get(conn, "setting:MODELLOCKER_WATCH_HOURS") is None and s.watch_interval_hours == 168


def test_bad_values_save_nothing(lib):  # noqa: F811
    c, conn, s = lib["c"], lib["conn"], lib["s"]
    r = c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_WATCH_HOURS="24", MODELLOCKER_MAINTENANCE_HOURS="soon",
                                         MODELLOCKER_NOTIFY_URL="ftp://x"))
    assert r.status_code == 400 and "Nothing was saved" in r.text and 'value="soon"' in r.text
    assert s.watch_interval_hours == 168 and db.kv_get(conn, "setting:MODELLOCKER_WATCH_HOURS") is None


def test_environment_locks_a_setting(lib, monkeypatch):  # noqa: F811
    c, conn, s = lib["c"], lib["conn"], lib["s"]
    monkeypatch.setenv("MODELLOCKER_CAP_GB", "2000")
    s.cap_bytes = 2000 * 10**9
    page = c.get("/settings").text
    assert "Set by <code>MODELLOCKER_CAP_GB</code>" in page
    c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_CAP_GB="5"))
    assert s.cap_bytes == 2000 * 10**9 and db.kv_get(conn, "setting:MODELLOCKER_CAP_GB") is None
    db.kv_set(conn, "setting:MODELLOCKER_CAP_GB", "5")      # saved earlier, before the variable was set
    appsettings.apply(conn, s)
    assert s.cap_bytes == 2000 * 10**9


def test_mcp_settings(lib, monkeypatch):  # noqa: F811
    from modellocker import agent
    c, conn, s = lib["c"], lib["conn"], lib["s"]
    listed = rpc(c, "tools/call", {"name": "list_settings", "arguments": {}}).json()["result"]["structuredContent"]
    assert {"env": "MODELLOCKER_VERIFY_DAYS", "value": "90", "default": "90", "locked": False} \
        .items() <= next(x for x in listed["settings"] if x["env"] == "MODELLOCKER_VERIFY_DAYS").items()
    key = agent.create_key(conn, "ops", ["read", "mutate"])
    call = lambda v: rpc(c, "tools/call", {"name": "set_settings", "arguments": {"values": v}}, key=key) \
        .json()["result"]["structuredContent"]  # noqa: E731
    assert call({"MODELLOCKER_VERIFY_DAYS": "30"}) == {"ok": True, "errors": {}} and s.verify_days == 30
    assert s.watch_interval_hours == 168                        # untouched fields keep their value
    assert not call({"MODELLOCKER_PASSWORD": "x"})["ok"]          # not a setting
    monkeypatch.setenv("MODELLOCKER_PRUNE", "report")
    assert "environment" in call({"MODELLOCKER_PRUNE": "auto"})["errors"]["MODELLOCKER_PRUNE"]
    assert call({"MODELLOCKER_VERIFY_DAYS": "-1"})["errors"]["MODELLOCKER_VERIFY_DAYS"]


def test_explain_terms_toggle(lib):  # noqa: F811
    from modellocker import glossary
    assert "4 bits" in glossary.quant_tip("Q4_K_M") and "i-quant" in glossary.quant_tip("IQ2_S")
    assert "16-bit" in glossary.quant_tip("BF16")
    c, s = lib["c"], lib["s"]
    assert 'class="term"' in c.get("/add?source=org/Thing").text
    css, js = c.get("/static/style.css").text, c.get("/static/app.js").text
    assert "overflow: hidden;" not in css.split("table { width: 100%;", 1)[1].split("}", 1)[0]
    assert ".term-tip { position: fixed;" in css and "right: 0;" in css
    assert "term-tip" in js and "has-tip" in js
    c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_HINTS="0"))
    assert s.hints is False and 'class="term"' not in c.get("/add?source=org/Thing").text


def test_discovered_review_and_dismiss(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    mid = conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) "
                       "VALUES ('hf:pub/Thing-Coder-7B-GGUF','hf','pub/Thing-Coder-7B-GGUF','Thing','other','discovered',?)",
                       (db.now(),)).lastrowid
    page = c.get("/discovered").text
    assert 'href="/explore/pub/Thing-Coder-7B-GGUF"' in page and "coding" in page.lower()    # guessed from the name
    r = c.post(f"/model/{mid}/dismiss", headers=SAME, follow_redirects=False)
    assert r.status_code == 303 and db.kv_get(conn, "dismissed:hf:pub/Thing-Coder-7B-GGUF")


def test_dismiss_all_discovered(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    for name in ("A-GGUF", "B-GGUF"):
        conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) "
                     "VALUES (?,'hf',?,?,'other','discovered',?)", (f"hf:pub/{name}", f"pub/{name}", name, db.now()))
    assert "Dismiss all 2?" in c.get("/discovered").text
    r = c.post("/discovered/dismiss-all", headers=SAME, follow_redirects=False)
    assert r.status_code == 303
    assert conn.execute("SELECT COUNT(*) FROM models WHERE status='discovered'").fetchone()[0] == 0
    assert db.kv_get(conn, "dismissed:hf:pub/A-GGUF") and db.kv_get(conn, "dismissed:hf:pub/B-GGUF")
    assert "Dismiss all" not in c.get("/discovered").text
