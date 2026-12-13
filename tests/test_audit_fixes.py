"""What the pre-launch audit found, kept fixed: deleting a model, honest badges and messages, forms that answer with a page."""
from modellocker import db, machines
from test_network import lib  # noqa: F401  (fixture)

H = {"origin": "http://lib.test"}
PAGE = {**H, "accept": "text/html"}


def test_delete_a_model(lib):  # noqa: F811
    c, conn, s = lib["c"], lib["conn"], lib["s"]
    r = c.post(f"/model/{lib['mid']}/delete", headers=H, follow_redirects=False)      # an alias points at it
    assert r.status_code == 303 and "/model/" in r.headers["location"]
    assert "Aliases still point at it (best-chat)" in c.get(r.headers["location"]).text
    assert conn.execute("SELECT 1 FROM models WHERE id=?", (lib["mid"],)).fetchone()

    rev = conn.execute("SELECT * FROM revisions WHERE id=?", (lib["sharded"],)).fetchone()
    folder = s.root / rev["path"]
    staging = s.root / ".staging" / "job-9"                       # a paused download's partial files
    (staging / "part").mkdir(parents=True)
    (staging / "part" / "x.gguf").write_bytes(b"GG")
    conn.execute("INSERT INTO jobs(kind, model_id, status, staging, created_at, updated_at) VALUES "
                 "('download',?,'paused',?,?,?)", (rev["model_id"], str(staging), db.now(), db.now()))
    assert folder.is_dir() and "Delete model" in c.get(f"/model/{rev['model_id']}").text
    r = c.post(f"/model/{rev['model_id']}/delete", headers=H, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/?deleted=")
    assert "Big-GGUF deleted" in c.get(r.headers["location"]).text
    assert not folder.exists() and not folder.parent.exists() and not staging.exists()
    assert not conn.execute("SELECT 1 FROM models WHERE id=?", (rev["model_id"],)).fetchone()
    assert not conn.execute("SELECT 1 FROM revisions WHERE model_id=?", (rev["model_id"],)).fetchone()
    assert db.kv_get(conn, "dismissed:hf:org/Big-GGUF")                  # a watched publisher won't bring it back
    assert c.get(f"/model/{rev['model_id']}", headers={"accept": "text/html"}).status_code == 404


def test_updates_badge_counts_news_not_your_own_actions(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    for kind in ("added", "archived", "alias", "machine", "deleted"):
        db.event(conn, kind, "you did this")
    assert 'Updates<span class="count">' not in c.get("/").text
    db.event(conn, "new-revision", "hf:org/x: new upstream abc")
    db.event(conn, "upstream-gated", "hf:org/y is now gated upstream")
    assert 'Updates<span class="count">2</span>' in c.get("/").text


def test_adding_a_machine_never_overwrites_one(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    placeholder = machines.default(conn)
    assert placeholder["source"] == "settings" and placeholder["name"] == "my-pc"
    r = c.post("/machines/save", data={"name": "my-pc", "ram_gb": "8"}, headers=H, follow_redirects=False)
    assert "already a machine called my-pc" in c.get(r.headers["location"]).text
    assert machines.by_name(conn, "my-pc")["source"] == "settings"               # untouched
    # the first real computer takes over from the made-up one, here and in this browser
    r = c.post("/machines/save", data={"name": "gaming-pc", "gpu_name": ["RTX 4090"], "gpu_vram": [""], "ram_gb": "64"},
               headers=H, follow_redirects=False)
    assert machines.default(conn)["name"] == "gaming-pc" and "ml_machine=gaming-pc" in r.headers["set-cookie"]
    c.post("/machines/save", data={"name": "laptop", "ram_gb": "16"}, headers=H)
    assert machines.default(conn)["name"] == "gaming-pc"                        # later ones don't


def test_new_key_shows_once_at_the_top_and_mistakes_explain_themselves(lib):  # noqa: F811
    c = lib["c"]
    r = c.post("/connect/keys", data={"name": "claude-code", "scopes": ["read"]}, headers=H, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/connect?shown=")
    page = c.get(r.headers["location"]).text
    assert "New API key for claude-code" in page and page.index('id="new-key"') < page.index("<h2>Load a model</h2>")
    assert "ak_" not in r.headers["location"] and "New API key" not in c.get(r.headers["location"]).text  # once
    for data, msg in [({"name": "claude-code", "scopes": ["read"]}, "already a key called claude-code"),
                      ({"name": "has space", "scopes": ["read"]}, "Key names use letters"),
                      ({"name": "ok-name"}, "Tick at least one")]:
        r = c.post("/connect/keys", data=data, headers=H, follow_redirects=False)
        assert r.status_code == 303 and msg in c.get(r.headers["location"]).text


def test_forms_answer_with_a_page_not_json(lib):  # noqa: F811
    c = lib["c"]
    r = c.post("/alias", data={"name": "Bad Name!", "revision_id": lib["rid"], "next": f"/model/{lib['mid']}"},
               headers=H, follow_redirects=False)
    assert r.headers["location"].startswith(f"/model/{lib['mid']}?error=")
    assert "Alias names use lowercase" in c.get(r.headers["location"]).text
    r = c.post(f"/model/{lib['mid']}/edit", data={"category": "nope"}, headers=PAGE)
    assert r.status_code == 400 and "That didn't work" in r.text and "Unknown category." in r.text
    r = c.post("/alias", data={"name": "x"}, headers=PAGE)                          # a required field missing
    assert r.status_code == 422 and "Missing or not valid: revision id" in r.text
    assert c.post(f"/model/{lib['mid']}/edit", data={"category": "nope"}, headers=H).json()["detail"]   # scripts get JSON
    assert "Nothing here" in c.get("/card/999", headers={"accept": "text/html"}).text


def test_connect_fills_in_a_real_model_and_says_who_can_reach_it(lib):  # noqa: F811
    c, s = lib["c"], lib["s"]
    page = c.get("/connect").text
    assert "ollama pull --insecure nas:8770/org/Chat-9B-GGUF:Q4_K_M" in page and "&lt;org&gt;/&lt;repo&gt;:&lt;quant&gt;" not in page
    assert "Only this computer can reach" not in page
    s.public_url = ""
    page = c.get("/connect", headers={"host": "localhost:8770"}).text
    assert "Only this computer can reach the archive" in page


def test_downloading_model_page_says_so(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    mid = conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) VALUES "
                       "('hf:org/New','hf','org/New','New','llm/general','approved',?)", (db.now(),)).lastrowid
    conn.execute("INSERT INTO jobs(kind, model_id, status, created_at, updated_at) VALUES ('download',?,'queued',?,?)",
                 (mid, db.now(), db.now()))
    page = c.get(f"/model/{mid}").text
    assert 'http-equiv="refresh"' in page and "Waiting to download" in page and "Not downloaded yet" not in page
    assert 'class="pill s-approved"' not in page and "upstream: unknown" not in page


def test_revoked_keys_can_be_removed_live_ones_cannot(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    c.post("/connect/keys", data={"name": "old", "scopes": ["read"]}, headers=H)
    c.post("/connect/keys", data={"name": "live", "scopes": ["read"]}, headers=H)
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM api_keys")}
    c.post(f"/connect/keys/{ids['live']}/remove", headers=H)                      # not revoked: stays
    c.post(f"/connect/keys/{ids['old']}/revoke", headers=H)
    assert f"/connect/keys/{ids['old']}/remove" in c.get("/connect").text
    c.post(f"/connect/keys/{ids['old']}/remove", headers=H)
    assert [r[0] for r in conn.execute("SELECT name FROM api_keys")] == ["live"]
    c.post("/connect/keys", data={"name": "old", "scopes": ["read"]}, headers=H)  # the name is free again
    assert conn.execute("SELECT COUNT(*) FROM api_keys WHERE name='old'").fetchone()[0] == 1
