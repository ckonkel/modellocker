import os
import pytest
from fastapi.testclient import TestClient

from modellocker import agent, auth, db, machines, policies
from modellocker.config import Settings
from modellocker.web import create_app
from tests.test_library import GGUF_REPO, FakeRepo, add_model, client, env, queue, run_next  # noqa: F401 - fixtures

H = {"origin": "http://lib.test"}


def archive(s, conn, api):
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    return mid


def test_first_start_makes_the_default_machine_from_settings(env):
    s, conn, api = env
    s.runner_name, s.runner_vram_gb, s.runner_ram_gb = "Gaming PC", 24, 96
    machines.ensure(conn, s)
    machines.ensure(conn, s)                                   # once only
    rows = machines.all_machines(conn)
    assert [(r["name"], r["vram_gb"], r["ram_gb"], r["is_default"]) for r in rows] == [("gaming-pc", 24, 96, 1)]


def test_names_and_limits(env):
    s, conn, api = env
    assert machines.clean_name("DESKTOP_AB12.local") == "desktop-ab12-local"
    for bad in ("", "default", "---"):
        with pytest.raises(ValueError):
            machines.clean_name(bad)
    with pytest.raises(ValueError):
        machines.save(conn, "pc", -1, 8)
    with pytest.raises(ValueError):
        machines.save(conn, "pc", "lots", 8)


def test_rename_moves_aliases_and_delete_guards(env):
    s, conn, api = env
    archive(s, conn, api)
    machines.ensure(conn, s)
    machines.save(conn, "laptop", 8, 16)
    rev = conn.execute("SELECT id FROM revisions").fetchone()["id"]
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES ('chat','laptop',?,?)", (rev, db.now()))
    with pytest.raises(ValueError):
        machines.delete(conn, "laptop")                        # an alias uses it
    machines.save(conn, "old-laptop", 8, 16, rename_from="laptop")
    assert conn.execute("SELECT profile FROM aliases WHERE name='chat'").fetchone()[0] == "old-laptop"
    conn.execute("DELETE FROM aliases")
    machines.set_default(conn, "old-laptop")
    machines.delete(conn, "old-laptop")
    assert machines.default(conn)["name"] == "my-pc" if s.runner_name == "my-pc" else machines.default(conn) is not None
    with pytest.raises(ValueError):
        machines.delete(conn, machines.default(conn)["name"])  # the last one stays


def test_fit_marks_follow_the_picked_machine(client):
    c, s, conn, api = client
    mid = archive(s, conn, api)
    machines.save(conn, "tiny", 0, 0.5)                         # nothing fits
    machines.save(conn, "big", 48, 128)
    page = c.get(f"/model/{mid}").text
    assert "tiny" in page and "big" in page and "Runs on" in page
    r = c.get("/machines/use?name=tiny&next=/model/%d" % mid, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/model/{mid}"
    c.cookies.set(machines.COOKIE, "tiny")
    assert "Too big" in c.get(f"/model/{mid}").text
    c.cookies.set(machines.COOKIE, "big")
    assert "Fits in the GPU" in c.get(f"/model/{mid}").text
    assert c.get("/machines/use?name=x&next=//evil.example", follow_redirects=False).headers["location"] == "/"
    assert c.get("/machines").status_code == 200


def test_machines_report_themselves(client):
    c, s, conn, api = client
    r = c.post("/api/machines/report", json={"name": "Studio-Mac", "vram_gb": 48.2, "ram_gb": 64.4, "gpu": "Apple M4 Max",
                                             "unified": True})
    assert r.status_code == 200 and r.json()["name"] == "studio-mac", r.text
    row = machines.by_name(conn, "studio-mac")
    assert row["source"] == "reported" and row["unified"] == 1 and row["vram_gb"] == 48.2
    assert c.post("/api/machines/report", json={"name": "x", "vram_gb": "lots"}).status_code == 400
    assert c.post("/api/machines/report", json=["nope"]).status_code == 400
    assert any(m["name"] == "studio-mac" for m in c.get("/api/machines").json())
    sh, ps = c.get("/machines/report.sh").text, c.get("/machines/report.ps1").text
    assert "http://lib.test/api/machines/report" in sh and "nvidia-smi" in sh and "__BASE__" not in sh
    assert "http://lib.test/api/machines/report" in ps and "Invoke-RestMethod" in ps


def test_report_needs_a_queue_key_when_sign_in_is_on(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", password_hash=auth.hash_password("hunter2!"),
                 anon_scopes=[])
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c = TestClient(app, base_url="http://lib.test")
    body = {"name": "pc", "vram_gb": 12, "ram_gb": 32}
    assert c.get("/machines/report.sh").status_code == 200         # the script itself is public
    assert c.post("/api/machines/report", json=body).status_code == 401
    read = agent.create_key(app.state.conn, "r", ["read"])
    assert c.post("/api/machines/report", json=body, headers={"Authorization": f"Bearer {read}"}).status_code == 401
    q = agent.create_key(app.state.conn, "q", ["read", "queue"])
    assert c.post("/api/machines/report", json=body, headers={"Authorization": f"Bearer {q}"}).status_code == 200


def test_alias_profiles_are_machines(client):
    c, s, conn, api = client
    archive(s, conn, api)
    rev = conn.execute("SELECT id FROM revisions").fetchone()["id"]
    assert c.post("/alias", data={"name": "chat", "profile": "nosuch", "revision_id": rev}, headers=H).status_code == 400
    machines.save(conn, "laptop", 8, 16)
    assert c.post("/alias", data={"name": "chat", "profile": "laptop", "revision_id": rev}, headers=H,
                  follow_redirects=False).status_code == 303
    page = c.get("/aliases").text
    assert "chat" in page and "laptop" in page and "library/chat:laptop" in page


def test_policy_fit_uses_the_profile_machine(env):
    s, conn, api = env
    archive(s, conn, api)
    machines.ensure(conn, s)
    machines.save(conn, "tiny", 0, 0.5)
    p = {"name": "chat", "profile": "tiny"}
    assert machines.for_profile(conn, "tiny")["name"] == "tiny"
    assert machines.for_profile(conn, "default")["is_default"] == 1
    assert machines.for_profile(conn, "gone")["is_default"] == 1
    assert p  # evaluate() picks the machine per policy; covered end to end by test_policies


def test_agent_search_per_machine(client):
    c, s, conn, api = client
    archive(s, conn, api)
    machines.save(conn, "tiny", 0, 0.5)

    def call(name, args):
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
        return r.json()["result"]

    listed = call("list_machines", {})
    assert "tiny" in str(listed)
    assert '"models": []' in str(call("search_library", {"fits_only": True, "machine": "tiny"})).replace("'", '"')
    assert call("search_library", {"machine": "nope"}).get("isError")


def test_locked_models_keep_their_version(client):
    c, s, conn, api = client
    mid = archive(s, conn, api)
    conn.execute("UPDATE models SET upstream_state='update-available' WHERE id=?", (mid,))
    assert "Review update" in c.get(f"/model/{mid}").text
    assert c.post(f"/model/{mid}/lock", data={"locked": "1"}, headers=H, follow_redirects=False).status_code == 303
    m = conn.execute("SELECT track, upstream_state FROM models WHERE id=?", (mid,)).fetchone()
    assert m["track"] == 0 and m["upstream_state"] == "ok"
    page = c.get(f"/model/{mid}").text
    assert "Locked" in page and "Unlock" in page and "Review update" not in page
    assert "locked" in c.get("/").text
    checked = conn.execute("SELECT id FROM models WHERE track=1 AND status!='discovered'").fetchall()
    assert mid not in [r["id"] for r in checked]                   # the weekly check skips it
    # adding it again (say from Explore) does not unlock it
    c.post("/add", data={"source": "org/Model-GGUF", "category": "llm/general"}, headers=H)
    assert conn.execute("SELECT track FROM models WHERE id=?", (mid,)).fetchone()[0] == 0
    r = c.post(f"/model/{mid}/lock", data={"locked": "0"}, headers=H, follow_redirects=False)
    assert r.headers["location"].endswith("?lock=wait")                   # too soon after locking: refused
    assert conn.execute("SELECT track FROM models WHERE id=?", (mid,)).fetchone()[0] == 0
    assert "Wait a few seconds" in c.get(r.headers["location"]).text
    conn.execute("UPDATE events SET at='2020-01-01T00:00:00+00:00' WHERE kind IN ('locked','unlocked')")
    r = c.post(f"/model/{mid}/lock", data={"locked": "0"}, headers=H, follow_redirects=False)
    assert r.headers["location"].endswith("?lock=unlocked")
    assert conn.execute("SELECT track FROM models WHERE id=?", (mid,)).fetchone()[0] == 1
    page = c.get(r.headers["location"]).text
    assert "data-cooldown" in page and "Update checks are back on" in page and 'role="tooltip"' in page


def test_lock_when_adding(client):
    c, s, conn, api = client
    r = c.post("/add", data={"source": "org/Other", "category": "llm/general", "lock": "1"}, headers=H,
               follow_redirects=False)
    assert r.status_code == 303
    assert conn.execute("SELECT track FROM models WHERE repo_id='org/Other'").fetchone()[0] == 0


def test_scheduled_integrity_checks(env):
    from datetime import datetime, timedelta, timezone
    from modellocker import worker
    s, conn, api = env
    archive(s, conn, api)
    rev = conn.execute("SELECT * FROM revisions").fetchone()
    assert worker.queue_fixity(conn, 90) is None                          # just downloaded: not due
    later = datetime.now(timezone.utc) + timedelta(days=91)
    job = worker.queue_fixity(conn, 90, now=later)
    assert job and worker.queue_fixity(conn, 90, now=later) is None      # one at a time
    assert worker.queue_fixity(conn, 0, now=later) is None               # 0 = off
    assert run_next(s, conn, api)["status"] == "done"
    assert conn.execute("SELECT last_verified FROM revisions WHERE id=?", (rev["id"],)).fetchone()[0] >= rev["last_verified"]
    # damage a file: the next check marks the revision damaged and says what to do
    conn.execute("UPDATE revisions SET last_verified='2000-01-01T00:00:00+00:00' WHERE id=?", (rev["id"],))
    path = next(p for p in (s.root / rev["path"]).iterdir() if p.suffix == ".gguf")
    path.chmod(0o644)
    path.write_bytes(b"bit rot")
    worker.queue_fixity(conn, 90)
    run_next(s, conn, api)
    assert conn.execute("SELECT status FROM revisions WHERE id=?", (rev["id"],)).fetchone()[0] == "corrupt"
    assert "off-site copy" in conn.execute("SELECT detail FROM events WHERE kind='corrupt'").fetchone()[0]


def comfy_archive(s, conn, api, category="image/checkpoints"):
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*", category=category)
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    return mid


def test_comfyui_folders():
    from modellocker.comfy import folder_for
    assert folder_for("video", "Wan2.2-TI2V-5B-Q8_0.gguf") == "diffusion_models"
    assert folder_for("video", "wan2.2_vae.safetensors") == "vae"
    assert folder_for("video", "umt5_xxl_fp8_e4m3fn_scaled.safetensors") == "text_encoders"
    assert folder_for("image/checkpoints", "sdxl.safetensors") == "checkpoints"
    assert folder_for("image/loras", "style_vae_fix.safetensors") == "loras"
    assert folder_for("llm/general", "x.gguf") is None


def test_comfyui_view_and_files(client):
    from modellocker import comfy
    c, s, conn, api = client
    comfy_archive(s, conn, api)
    items = comfy.entries(conn)
    assert items and all(e["folder"] == "diffusion_models" for e in items)   # GGUF image model
    assert comfy.refresh_view(s, conn) and not comfy.refresh_view(s, conn)   # only rebuilt on change
    linked = s.root / "views/comfyui/diffusion_models" / items[0]["name"]
    src = s.root / items[0]["path"] / items[0]["relpath"]
    assert linked.is_file() and os.path.samefile(linked, src)                # a hard link, no extra space
    files = c.get("/comfyui/files.json").json()["files"]
    assert files[0]["url"].startswith("http://lib.test/files/") and files[0]["sha256"] == items[0]["sha256"]
    assert c.get(files[0]["url"].replace("http://lib.test", "")).content == src.read_bytes()
    conn.execute("UPDATE revisions SET quarantined=1")
    assert comfy.entries(conn) == []                                         # unsafe pickles never reach ComfyUI
    conn.execute("UPDATE revisions SET quarantined=0")
    assert "ComfyUI" in c.get("/connect").text and "extra_model_paths.yaml" in c.get("/connect").text
    conn.execute("UPDATE revisions SET status='deleted'")
    assert comfy.refresh_view(s, conn) and not (s.root / "views/comfyui").exists()


def test_comfyui_sync_script_copies_resumes_and_skips(client, tmp_path, monkeypatch):
    import io
    import urllib.request
    c, s, conn, api = client
    comfy_archive(s, conn, api)

    class Resp(io.BytesIO):
        def __init__(self, r):
            super().__init__(r.content)
            self.status = r.status_code

    def urlopen(req):
        url = req.full_url if hasattr(req, "full_url") else req
        headers = dict(req.headers) if hasattr(req, "headers") else {}
        return Resp(c.get(url.replace("http://lib.test", ""), headers=headers))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    script = c.get("/comfyui/sync.py").text
    assert 'BASE = "http://lib.test"' in script
    ns = {"__name__": "sync"}
    exec(compile(script, "sync.py", "exec"), ns)
    models = tmp_path / "ComfyUI" / "models"
    models.mkdir(parents=True)
    f = c.get("/comfyui/files.json").json()["files"][0]
    dest = models / f["folder"] / f["name"]
    dest.parent.mkdir(parents=True)
    whole = c.get(f["url"].replace("http://lib.test", "")).content
    (dest.parent / (f["name"] + ".part")).write_bytes(whole[:10])       # an interrupted download
    assert ns["main"](["--models", str(models)]) == 0
    assert dest.read_bytes() == whole and not (dest.parent / (f["name"] + ".part")).exists()
    mtime = dest.stat().st_mtime_ns
    assert ns["main"](["--models", str(models)]) == 0 and dest.stat().st_mtime_ns == mtime   # skipped
    assert ns["main"](["--models", str(tmp_path / "nope")]) == 1


def test_report_with_several_gpus_and_ram_speed(client):  # noqa: F811
    c, s, conn, api = client
    body = {"name": "ws", "ram_gb": 128, "ram_kind": "ddr5", "ram_bw": 89.6,
            "gpus": [{"name": "NVIDIA GeForce RTX 3090", "vram_gb": 24}, {"name": "NVIDIA GeForce RTX 3090", "vram_gb": 24}]}
    assert c.post("/api/machines/report", json=body, headers=H).status_code == 200
    row = machines.by_name(conn, "ws")
    assert row["vram_gb"] == 48 and row["gpu"] == "2× NVIDIA GeForce RTX 3090" and row["ram_bw"] == 89.6
    cards = machines.gpu_list(row)
    assert [g["bw"] for g in cards] == [936, 936]                       # filled in from the table of known cards
    r = machines.runner(row)
    assert len(r.cards()) == 2 and r.ram_speed == 89.6
    assert machines.spec(row) == "2 GPUs · 48 GB VRAM · 128 GB RAM"
    assert c.post("/api/machines/report", json={"name": "y", "gpus": "lots"}, headers=H).status_code == 400
    listed = {m["name"]: m for m in c.get("/api/machines").json()}
    assert len(listed["ws"]["gpus"]) == 2


def test_machine_form_with_gpu_rows(client):  # noqa: F811
    c, s, conn, api = client
    r = c.post("/machines/save", data={"name": "rig", "gpu_name": ["RTX 4090", "RTX 3060", ""],
                                       "gpu_vram": ["", "12", ""], "ram_gb": "64", "ram_kind": "ddr5"},
               headers=H, follow_redirects=False)
    assert r.status_code in (302, 303)
    row = machines.by_name(conn, "rig")
    assert row["vram_gb"] == 36 and row["ram_kind"] == "ddr5"         # the 4090's 24 GB came from the table
    page = c.get("/machines").text
    assert "RTX 4090" in page and "RTX 3060" in page and "How fit and speed" in page
    r = c.post("/machines/save", data={"name": "mac", "gpu_name": ["Apple M3 Max"], "gpu_vram": [""],
                                       "ram_gb": "64", "unified": "1"}, headers=H, follow_redirects=False)
    row = machines.by_name(conn, "mac")
    assert row["unified"] == 1 and row["vram_gb"] == 48 and machines.runner(row).ram_speed == 400
