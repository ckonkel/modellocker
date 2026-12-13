"""New versions: ask, download automatically, or locked."""
from modellocker import db, watch, worker
from tests.test_library import GGUF_REPO, FakeRepo, client, env, run_next  # noqa: F401 - fixtures
from tests.test_machines import archive

H = {"origin": "http://lib.test"}


def kinds(conn, mid):
    return [r["kind"] for r in conn.execute("SELECT kind FROM events WHERE model_id=? ORDER BY id", (mid,))]


def test_auto_update_downloads_a_new_revision_once_and_says_so_after_it_verifies(client):
    c, s, conn, api = client
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET auto_update=1, track=1 WHERE id=?", (mid,))
    api.repos["org/Model-GGUF"] = FakeRepo(dict(GGUF_REPO, **{"model-Q4_K_M.gguf": b"Q4" * 100}), sha="b" * 40)
    rep = watch.run_all(s, conn, api, None)
    assert rep["summary"]["auto-update-queued"] == ["hf:org/Model-GGUF"]
    job = conn.execute("SELECT * FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()
    assert job["requested_revision"] == "b" * 40 and '"auto": true' in job["params"]
    ev = conn.execute("SELECT detail FROM events WHERE kind='auto-update-queued'").fetchone()["detail"]
    assert ev.startswith("hf:org/Model-GGUF: aaaaaaaaaaaa -> bbbbbbbbbbbb") and "to download" in ev
    assert "auto-updated" not in kinds(conn, mid)                        # not until it has verified
    watch.run_all(s, conn, api, None)                                    # the next check doesn't queue it again
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE model_id=? AND kind='download'", (mid,)).fetchone()[0] == 2
    assert run_next(s, conn, api)["status"] == "done"
    assert "auto-updated" in kinds(conn, mid)
    assert conn.execute("SELECT COUNT(*) FROM revisions WHERE model_id=? AND status='present'", (mid,)).fetchone()[0] == 2
    assert 'Updates<span class="count">' in c.get("/").text              # it's news


def test_held_when_it_would_pass_the_size_limit(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET auto_update=1 WHERE id=?", (mid,))
    api.repos["org/Model-GGUF"] = FakeRepo(dict(GGUF_REPO, **{"model-Q4_K_M.gguf": b"Q4" * 100}), sha="b" * 40)
    s.cap_bytes = 250                                                    # the archive is nearly full
    watch.run_all(s, conn, api, None)
    assert "auto-update-held" in kinds(conn, mid)
    assert "archive size limit. Nothing downloaded" in conn.execute(
        "SELECT detail FROM events WHERE kind='auto-update-held'").fetchone()["detail"]
    assert not conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()
    s.cap_bytes = 10**12                                                 # space freed: the same revision goes ahead
    watch.run_all(s, conn, api, None)
    assert conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()


def test_skipped_when_the_license_changed(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET auto_update=1, upstream_license='apache-2.0' WHERE id=?", (mid,))
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO, sha="b" * 40, license="other")
    watch.run_all(s, conn, api, None)
    detail = conn.execute("SELECT detail FROM events WHERE kind='auto-update-skipped'").fetchone()["detail"]
    assert "license changed (apache-2.0 -> other)" in detail
    assert not conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO, sha="c" * 40, license="other")   # the next commit stays held
    watch.run_all(s, conn, api, None)
    assert not conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()
    watch.db.kv_set(conn, watch.hold_key(mid), "")                       # what choosing again or downloading does
    watch.run_all(s, conn, api, None)
    assert conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()


def test_ask_me_and_locked_never_download(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO, sha="b" * 40)
    watch.run_all(s, conn, api, None)                                    # Ask me: listed, not downloaded
    assert conn.execute("SELECT upstream_state FROM models WHERE id=?", (mid,)).fetchone()[0] == "update-available"
    assert not conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()
    conn.execute("UPDATE models SET auto_update=1, track=0 WHERE id=?", (mid,))   # locked wins over a stray flag
    watch.run_all(s, conn, api, None)
    assert not conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status='queued'", (mid,)).fetchone()


def test_one_control_for_new_versions(client):
    c, s, conn, api = client
    mid = archive(s, conn, api)
    page = c.get(f"/model/{mid}").text
    assert 'data-mode="ask"' in page and "Download automatically" in page and "You review and download them" in page
    r = c.post(f"/model/{mid}/updates", data={"mode": "auto"}, headers=H, follow_redirects=False)
    assert r.headers["location"].endswith("?lock=auto")
    assert "New versions download after each check" in c.get(r.headers["location"]).text
    assert tuple(conn.execute("SELECT track, auto_update FROM models WHERE id=?", (mid,)).fetchone()) == (1, 1)
    assert "auto-updates" in c.get("/").text
    c.post(f"/model/{mid}/updates", data={"mode": "locked"}, headers=H)                  # locking turns auto off
    assert tuple(conn.execute("SELECT track, auto_update FROM models WHERE id=?", (mid,)).fetchone()) == (0, 0)
    c.post(f"/model/{mid}/updates", data={"mode": "auto"}, headers=H)                    # and auto unlocks
    assert tuple(conn.execute("SELECT track, auto_update FROM models WHERE id=?", (mid,)).fetchone()) == (1, 1)
    c.post(f"/model/{mid}/updates", data={"mode": "ask"}, headers=H)
    assert tuple(conn.execute("SELECT track, auto_update FROM models WHERE id=?", (mid,)).fetchone()) == (1, 0)
    assert c.post(f"/model/{mid}/updates", data={"mode": "sometimes"}, headers=H).status_code == 422


def test_the_add_forms_and_the_settings_default(client):
    c, s, conn, api = client
    assert '<option value="ask" selected>' in c.get("/add?source=org/x").text
    c.post("/add", data={"source": "org/One", "category": "llm/general", "updates": "auto"}, headers=H)
    c.post("/add", data={"source": "org/Two", "category": "llm/general", "updates": "locked"}, headers=H)
    s.auto_update_default = True
    c.post("/add", data={"source": "org/Three", "category": "llm/general"}, headers=H)   # no choice sent: the default
    c.post("/add", data={"source": "org/Four", "category": "llm/general", "lock": "1"}, headers=H)  # old checkbox
    got = {r["repo_id"]: (r["track"], r["auto_update"]) for r in conn.execute("SELECT repo_id, track, auto_update FROM models")}
    assert got == {"org/One": (1, 1), "org/Two": (0, 0), "org/Three": (1, 1), "org/Four": (0, 0)}
    assert '<option value="auto" selected>' in c.get("/add?source=org/x").text


def test_a_failed_auto_download_says_so_and_is_tried_again(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET auto_update=1 WHERE id=?", (mid,))
    api.repos["org/Model-GGUF"] = FakeRepo(dict(GGUF_REPO, **{"model-Q4_K_M.gguf": b"Q4" * 100}), sha="b" * 40)

    def broken(*a, **k):
        raise OSError("connection reset")
    for attempt in range(watch.MAX_AUTO_TRIES + 1):
        watch.run_all(s, conn, api, None)
        job = worker.claim_next(conn)
        if attempt == watch.MAX_AUTO_TRIES:
            assert job is None                                           # gave up on this revision
            break
        worker.run_job(s, conn, job, api, broken, None)
    assert kinds(conn, mid).count("auto-update-failed") == watch.MAX_AUTO_TRIES
    assert "auto-updated" not in kinds(conn, mid)


def test_nothing_new_is_not_called_an_update(env):
    s, conn, api = env
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET auto_update=1, upstream_state='update-available', upstream_sha=? WHERE id=?",
                 ("a" * 40, mid))                                        # upstream moved back to what we have
    watch.auto_update(s, conn, api, None)
    assert run_next(s, conn, api)["status"] == "done"
    assert "auto-updated" not in kinds(conn, mid) and "auto-update-skipped" in kinds(conn, mid)


def test_only_sources_with_exact_revisions_and_readding_keeps_the_choice(client):
    c, s, conn, api = client
    mid = archive(s, conn, api)
    c.post(f"/model/{mid}/updates", data={"mode": "auto"}, headers=H)
    c.post("/add", data={"source": "org/Model-GGUF", "category": "llm/general", "updates": "ask",
                         "include": "*Q8_0*"}, headers=H)                # another quant of a model you have
    assert conn.execute("SELECT auto_update FROM models WHERE id=?", (mid,)).fetchone()[0] == 1
    conn.execute("UPDATE models SET source='url' WHERE id=?", (mid,))
    assert c.post(f"/model/{mid}/updates", data={"mode": "auto"}, headers=H).status_code == 422
    assert "Download automatically" not in c.get(f"/model/{mid}").text.split('id="upd-mode"')[1].split("</select>")[0] \
        or 'value="auto" selected' in c.get(f"/model/{mid}").text   # shown only while it's still the saved choice



def test_two_processes_migrating_at_once(tmp_path):
    conn = db.connect(tmp_path / "r.sqlite3")                            # every column is already there

    class Stale:                                                         # what a second process saw a moment earlier
        def execute(self, sql, *a):
            if sql.startswith("PRAGMA table_info"):
                return []
            return conn.execute(sql, *a)
    db.migrate(Stale())                                                  # adding them again is not an error
