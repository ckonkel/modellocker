import hashlib
from types import SimpleNamespace

from fastapi.testclient import TestClient

from modellocker import db, explore, fit
from modellocker.config import Settings
from modellocker.web import create_app
from tests.test_agent import tiny_gguf

GB = 10**9


def sib(name, size):
    return SimpleNamespace(rfilename=name, size=size, blob_id="b", lfs=None)


class Api:
    def __init__(self):
        self.calls = []

    def list_models(self, **kw):
        self.calls.append(kw)
        return [SimpleNamespace(id="unsloth/Coder-9B-GGUF", downloads=1200, likes=40, pipeline_tag="text-generation",
                                last_modified="2026-12-01T00:00:00", gated=False, tags=["gguf"]),
                SimpleNamespace(id="org/Pic", downloads=5, likes=1, pipeline_tag="text-to-image",
                                last_modified="2026-11-01", gated=True, tags=["lora"])]

    def model_info(self, repo, files_metadata=False, token=None, **kw):
        return SimpleNamespace(id=repo, sha="c" * 40, pipeline_tag="text-generation", tags=["gguf"], downloads=9, likes=1,
                               gated=False, card_data={"license": "apache-2.0"}, siblings=[
                                   sib("README.md", 900), sib("Coder-9B-Q4_K_M.gguf", int(5.6 * GB)),
                                   sib("Coder-9B-Q8_0.gguf", int(9.8 * GB)), sib("Coder-9B-BF16-00001-of-00002.gguf", 9 * GB),
                                   sib("Coder-9B-BF16-00002-of-00002.gguf", 9 * GB),
                                   sib("mmproj-F16.gguf", 900_000_000), sib("mmproj-F32.gguf", 1_800_000_000)])


class Resp:
    def __init__(self, status, content):
        self.status_code, self.content = status, content


class Http:
    def __init__(self, data):
        self.data, self.ranges = data, []

    def get(self, url, headers=None, **kw):
        start, end = map(int, headers["Range"].removeprefix("bytes=").split("-"))
        self.ranges.append((url, start, end))
        return Resp(206, self.data[start:end + 1])


def test_variants_group_shards_and_pick_best_fit():
    d = explore.repo_variants(Api().model_info("x/y").siblings, "llm/coding", fit.Runner("pc", 12.8, 64))
    by = {v["label"]: v for v in d["variants"]}
    assert set(by) == {"Q4_K_M", "Q8_0", "BF16"}
    assert by["BF16"]["shards"] == 2 and by["BF16"]["size"] == 18 * GB and by["BF16"]["level"] == "offload"
    assert by["Q8_0"]["level"] == "gpu" and by["Q8_0"]["recommended"] and not by["Q4_K_M"]["recommended"]
    assert d["projectors"][0]["file"] == "mmproj-F16.gguf"          # F16 projector preferred
    assert explore.include_patterns(by["BF16"]["files"], "mmproj-F16.gguf") == \
        "Coder-9B-BF16-00001-of-00002.gguf, Coder-9B-BF16-00002-of-00002.gguf, mmproj-F16.gguf"


def test_guess_category():
    assert explore.guess_category("unsloth/Qwen3-Coder-30B-GGUF", "text-generation", []) == "llm/coding"
    assert explore.guess_category("x/flux-lora", "text-to-image", ["lora"]) == "image/loras"
    assert explore.guess_category("x/whisper", "automatic-speech-recognition", []) == "audio/speech-to-text"
    assert explore.guess_category("x/thing", None, ["gguf"]) == "llm/general"
    assert explore.guess_category("x/thing", "weird", []) == "other"


def test_peek_reads_header_over_ranges_and_caches(tmp_path):
    conn = db.connect(tmp_path / "r.sqlite3")
    data = tiny_gguf() + b"\0" * 5000
    http = Http(data)
    out = explore.peek(conn, http, "o/r", "c" * 40, "m.gguf")
    assert out["architecture"] == "gemma4" and out["file_type"] == "Q5_K_M" and out["chat_template"] is True
    assert http.ranges[0][0] == "https://huggingface.co/o/r/resolve/" + "c" * 40 + "/m.gguf"
    n = len(http.ranges)
    assert explore.peek(conn, http, "o/r", "c" * 40, "m.gguf")["architecture"] == "gemma4" and len(http.ranges) == n
    assert "error" in explore.peek(conn, Http(b"nope" * 10), "o/r", "c" * 40, "bad.gguf")


def test_explore_pages_and_add_pins_commit(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc")
    api = Api()
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=None,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")
    page = c.get("/explore?q=coder").text                     # Explore is now the search on Add
    assert "Coder-9B-GGUF" in page and api.calls[-1]["search"] == "coder" and 'href="/explore/unsloth/Coder-9B-GGUF"' in page
    page = c.get("/explore/unsloth/Coder-9B-GGUF").text
    assert "Q8_0" in page and "best fit" in page and "gemma4" in page and "llm/coding" in page
    r = c.post("/add", data={"source": "huggingface.co/unsloth/Coder-9B-GGUF/tree/" + "c" * 40, "category": "llm/coding",
                             "include_patterns": "Coder-9B-Q8_0.gguf", "projector": "mmproj-F16.gguf", "download_now": "1"},
               headers={"origin": "http://lib.test"}, follow_redirects=False)
    assert r.status_code == 303
    conn = app.state.conn
    m = conn.execute("SELECT * FROM models").fetchone()
    assert m["include_patterns"] == "Coder-9B-Q8_0.gguf, mmproj-F16.gguf"
    assert conn.execute("SELECT requested_revision FROM jobs").fetchone()[0] == "c" * 40
    assert "in library" in c.get("/add?q=coder&src=hf").text


def test_discover_nav_browse_and_filters(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc")
    api = Api()
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=None,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")

    # Empty /discover makes no outbound API calls and shows the sidebar link directly under Library
    empty_resp = c.get("/discover")
    assert empty_resp.headers.get("cache-control") == "no-cache"
    empty = empty_resp.text
    assert api.calls == []
    assert empty.index('href="/"') < empty.index('href="/discover"') < empty.index('href="/import"')
    assert '<a href="/discover" class="on" data-keep-state="discover">' in empty
    assert '<a href="/discovered" class="on">' not in empty

    # /discovered (labelled "Watching") stays distinct from /discover
    disc = c.get("/discovered").text
    assert '<a href="/discovered" class="on">' in disc and "<h1>Watching</h1>" in disc
    assert '<a href="/discover" class="on"' not in disc

    # Browsing trending/popular on Hugging Face and applying sort + GGUF filters
    browsed = c.get("/discover?src=hf&sort=downloads&browse=1").text
    assert "Coder-9B-GGUF" in browsed and 'data-sort-col="likes"' in browsed
    assert 'data-col="likes" data-sort-val="40" class="sub num">40</td>' in browsed
    assert 'data-col-toggle="updated"' in browsed and 'data-col="updated" data-sort-val="2026-12-01T00:00:00" class="sub num" title="2026-12-01">' in browsed
    assert 'data-col-reorder-toggle' in browsed
    assert browsed.index('data-sort-col="model"') < browsed.index('data-sort-col="updated"') < browsed.index('data-sort-col="kind"')
    assert "days ago" in browsed or "today" in browsed or "yesterday" in browsed or "months ago" in browsed
    assert api.calls[-1]["sort"] == "downloads" and "search" not in api.calls[-1]

    filtered = c.get("/discover?q=coder&src=hf&sort=likes&gguf=1").text
    assert "Coder-9B-GGUF" in filtered
    assert api.calls[-1]["search"] == "coder" and api.calls[-1]["sort"] == "likes" and api.calls[-1]["filter"] == "gguf"

    # Exploring a repo highlights Discover in the sidebar and links back to Discover
    repo_page = c.get("/explore/unsloth/Coder-9B-GGUF").text
    assert '<a href="/discover" class="on" data-keep-state="discover">' in repo_page
    assert 'href="/discover?src=hf&amp;q=Coder-9B-GGUF"' in repo_page or 'href="/discover?src=hf&q=Coder-9B-GGUF"' in repo_page


def test_discover_gpu_dropdown_fit_filter_and_capabilities(tmp_path):
    from modellocker import machines as machinesmod
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="bigbox",
                 runner_vram_gb=24, runner_ram_gb=64)

    class MultiSizeApi(Api):
        def list_models(self, **kw):
            self.calls.append(kw)
            return [
                SimpleNamespace(id="unsloth/Small-8B-Instruct-GGUF", downloads=5000, likes=120,
                                pipeline_tag="text-generation", last_modified="2026-12-20T12:00:00+00:00",
                                gated=False, tags=["gguf", "conversational", "reasoning"],
                                gguf={"total": 8_000_000_000, "chat_template": "<tools><tool_call></tool_call>"}),
                SimpleNamespace(id="unsloth/Huge-70B-GGUF", downloads=9000, likes=300,
                                pipeline_tag="text-generation", last_modified="2026-12-19T12:00:00+00:00",
                                gated=False, tags=["gguf"],
                                gguf={"total": 70_000_000_000}),
                SimpleNamespace(id="Qwen/Qwen3-14B", downloads=4000, likes=80,
                                pipeline_tag="image-text-to-text", last_modified="2026-12-18T12:00:00+00:00",
                                gated=False, tags=["vision"],
                                safetensors={"parameters": {"BF16": 14_000_000_000}}),
            ]

    app = create_app(s, start_worker=False, api_factory=MultiSizeApi, download=None,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    machinesmod.save(app.state.conn, "smallbox", 11.8, 16.5, gpu="GTX 1080 Ti")
    c = TestClient(app, base_url="http://lib.test")

    # Size and capability helpers
    sz_gguf, est = explore.estimate_size("x/y", gguf={"total": 10_000_000_000})
    assert est and 6_000_000_000 <= sz_gguf <= 6_500_000_000
    sz_st, _ = explore.estimate_size("x/y", safetensors={"parameters": {"BF16": 8_000_000_000, "FP8": 2_000_000_000}})
    assert sz_st == 18_000_000_000

    # Dropdown lists registered cards; filtering to smallbox (11.8 GB) keeps 8B GGUF and hides 70B GGUF & 28 GB BF16
    page = c.get("/discover?src=hf&browse=1&machine=smallbox").text
    assert "GTX 1080 Ti (11.8 GB) — smallbox" in page and "24 GB GPU — bigbox" in page
    assert "Small-8B-Instruct-GGUF" in page
    assert "Huge-70B-GGUF" not in page and "Qwen3-14B" not in page
    assert "1 of 3 results fit on" in page
    # Capability color-dot tags rendered for Small-8B, with sortable header and filter bar hooks
    assert "cap-tag cap-tools" in page and "cap-tag cap-reasoning" in page and "cap-tag cap-gguf" in page
    assert 'data-sort-col="capabilities" data-sort-type="caps"' in page and 'data-cap-filters' in page

    # No card filter selected: shows all models with fleet-aware fit badges across registered cards
    fleet_page = c.get("/discover?src=hf&browse=1").text
    assert "All models (no card filter)" in fleet_page
    assert "showing fit" not in fleet_page and "fit for" not in fleet_page
    assert "2/2 GPUs" in fleet_page and "With RAM" in fleet_page
    assert "bigbox: GPU" in fleet_page and "smallbox: GPU" in fleet_page

    # fit=all shows all models with fit badges for smallbox
    all_page = c.get("/discover?src=hf&browse=1&machine=smallbox&fit=all").text
    assert "Small-8B-Instruct-GGUF" in all_page and "Huge-70B-GGUF" in all_page and "Qwen3-14B" in all_page
    assert "cap-tag cap-vision" in all_page and "Too big" in all_page


def test_discover_lazy_loading_pagination(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc",
                 runner_vram_gb=12, runner_ram_gb=64)

    class ManyModelsApi(Api):
        def list_models(self, **kw):
            self.calls.append(kw)
            lim = int(kw.get("limit") or 50)
            items = [
                SimpleNamespace(id=f"org/Model-{i:02d}-GGUF", downloads=5000 - i * 10, likes=100 - i,
                                pipeline_tag="text-generation", last_modified="2026-12-20T12:00:00+00:00",
                                gated=False, tags=["gguf"], gguf={"total": 4_000_000_000})
                for i in range(45)
            ]
            return items[:lim]

    app = create_app(s, start_worker=False, api_factory=ManyModelsApi, download=None,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")

    # Page 1 returns 20 models and exposes the lazy-load footer pointing at /discover/more
    page1 = c.get("/discover?src=hf&browse=1").text
    assert "Model-00-GGUF" in page1 and "Model-19-GGUF" in page1 and "Model-20-GGUF" not in page1
    assert 'data-load-more' in page1 and 'data-more-url="/discover/more?src=hf&amp;browse=1"' in page1
    assert 'data-next-page="2"' in page1 and 'data-result-key="hf:org/Model-00-GGUF"' in page1

    # Page 2 fetches the next 20 models and keeps has_more=True
    r2 = c.get("/discover/more?src=hf&browse=1&page=2")
    assert r2.status_code == 200 and r2.headers.get("cache-control") == "no-cache"
    d2 = r2.json()
    assert d2["count"] == 20 and d2["raw_count"] == 20 and d2["has_more"] is True and d2["next_page"] == 3
    assert "Model-20-GGUF" in d2["html"] and "Model-39-GGUF" in d2["html"] and "Model-00-GGUF" not in d2["html"]

    # Page 3 returns the final 5 models and signals has_more=False
    d3 = c.get("/discover/more?src=hf&browse=1&page=3").json()
    assert d3["count"] == 5 and d3["raw_count"] == 5 and d3["has_more"] is False
    assert "Model-40-GGUF" in d3["html"] and "Model-44-GGUF" in d3["html"]

    # Empty/out-of-bounds /discover/more calls return empty cleanly without hitting upstream
    assert c.get("/discover/more").json()["has_more"] is False
    assert c.get("/discover/more?src=hf&browse=1&page=1").json()["has_more"] is False
    assert c.get("/discover/more?src=hf&browse=1&page=99").json()["has_more"] is False


def test_agent_finds_inspects_and_adds_a_quant(tmp_path):
    from modellocker import agent
    from tests.test_agent import rpc
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc", anon_scopes=["read"])
    app = create_app(s, start_worker=False, api_factory=Api, download=None,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")
    conn = app.state.conn

    def tool(name, args, key=None):
        return rpc(c, "tools/call", {"name": name, "arguments": args}, key=key).json()["result"]
    import json
    hits = json.loads(tool("search_huggingface", {"query": "coder"})["content"][0]["text"])
    assert hits[0]["id"] == "unsloth/Coder-9B-GGUF"
    d = tool("inspect_huggingface_repo", {"repo": "unsloth/Coder-9B-GGUF", "peek_file": "Coder-9B-Q8_0.gguf"})["structuredContent"]
    best = next(v for v in d["variants"] if v["recommended"])
    assert best["label"] == "Q8_0" and d["peek"]["architecture"] == "gemma4"
    assert tool("add_model", {"source": "unsloth/Coder-9B-GGUF", "files": best["files"]})["isError"]   # anonymous: read only
    key = agent.create_key(conn, "bot", ["read", "queue"])
    out = tool("add_model", {"source": "unsloth/Coder-9B-GGUF", "files": best["files"] + ["mmproj-F16.gguf"]}, key)
    out = out["structuredContent"]
    m = conn.execute("SELECT * FROM models WHERE id=?", (out["model_id"],)).fetchone()
    assert out["category"] == "llm/coding" and out["job_id"] and m["include_patterns"] == "Coder-9B-Q8_0.gguf, mmproj-F16.gguf"


def test_multi_quant_download_navigation_serving_and_removal(tmp_path):
    from modellocker import fetch, machines as machinesmod, recovery, worker
    from tests.test_library import FakeApi, FakeRepo

    gguf_bytes = tiny_gguf()
    repo_files = {
        "README.md": b"# card",
        "config.json": b"{}",
        "model-LoRA.gguf": gguf_bytes + b"L" * 20,
        "backup/model-Q4_K_M.gguf": gguf_bytes + b"B" * 100,
        "model-Q4_K_M.gguf": gguf_bytes + b"4" * 100,
        "model-Q5_K_M.gguf": gguf_bytes + b"5" * 200,
        "model-Q8_0.gguf": gguf_bytes + b"8" * 400,
    }
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc",
                 runner_vram_gb=24, runner_ram_gb=64, ollama_targets={"pc": "http://ollama.test"})
    api = FakeApi()
    api.repos["org/Model-GGUF"] = FakeRepo(repo_files)
    api.list_models = lambda **kw: [SimpleNamespace(
        id="org/Model-GGUF", downloads=1200, likes=30, pipeline_tag="text-generation",
        last_modified="2026-12-20T12:00:00+00:00", gated=False, tags=["gguf"],
        gguf={"total": 8_000_000_000})]
    downloaded: list[str] = []
    orig_dl = api.download

    def tracked_dl(repo_id, filename, revision=None, local_dir=None, token=None):
        res = orig_dl(repo_id, filename, revision=revision, local_dir=local_dir, token=token)
        downloaded.append(filename)
        return res

    app = create_app(s, start_worker=False, api_factory=lambda: api, download=tracked_dl,
                     http_factory=lambda: Http(gguf_bytes + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")
    conn = app.state.conn
    hdr = {"origin": "http://lib.test"}
    try:
        # 1. Picker renders consistent Available quants + Status column, and skips -LoRA.gguf for best-fit
        picker = c.get("/explore/org/Model-GGUF").text
        assert "Available quants" in picker and "<th>Status</th>" in picker and "Not downloaded" in picker
        assert 'type="checkbox" name="include_patterns"' in picker
        d0 = explore.repo_detail(conn, api, "org/Model-GGUF", fit.Runner("pc", 24, 64))
        rec = next(v for v in d0["variants"] if v["recommended"])
        assert "LoRA" not in rec["key"]

        empty_post = c.post("/add", data={"source": "huggingface.co/org/Model-GGUF/tree/" + "a" * 40,
                                          "category": "llm/general", "from_picker": "1", "stay_on_explore": "1",
                                          "download_now": "1"},
                            headers=hdr, follow_redirects=False)
        assert empty_post.status_code == 303 and "/explore/org/Model-GGUF?error=" in empty_post.headers["location"]

        # 2. Download first quant (Q4_K_M) from picker: stays right on /explore/org/Model-GGUF (no redirect to /model/1)
        r1 = c.post("/add", data={"source": "huggingface.co/org/Model-GGUF/tree/" + "a" * 40,
                                  "category": "llm/general", "include_patterns": "model-Q4_K_M.gguf",
                                  "from_picker": "1", "stay_on_explore": "1", "download_now": "1",
                                  "notes": "two-machine model"},
                    headers=hdr, follow_redirects=False)
        assert r1.status_code == 303 and r1.headers["location"].startswith("/explore/org/Model-GGUF?notice=")
        mid = conn.execute("SELECT id FROM models WHERE repo_id='org/Model-GGUF'").fetchone()["id"]

        # Before running the job: Status column shows Queued for root Q4_K_M only (NOT backup/model-Q4_K_M.gguf), and Paused when paused
        queued_page = c.get("/explore/org/Model-GGUF").text
        assert ">Queued<" in queued_page and "Available quants" in queued_page and "Add to library" in queued_page
        d_queued = explore.repo_detail(conn, api, "org/Model-GGUF", fit.Runner("pc", 24, 64))
        by_key = {v["key"]: v["state"] for v in d_queued["variants"]}
        assert by_key["model-Q4_K_M.gguf"] == "queued" and by_key["backup/model-Q4_K_M.gguf"] == "available"

        conn.execute("UPDATE jobs SET status='paused' WHERE model_id=?", (mid,))
        assert ">Paused<" in c.get("/explore/org/Model-GGUF").text
        conn.execute("UPDATE jobs SET status='queued' WHERE model_id=?", (mid,))

        job1 = worker.claim_next(conn)
        worker.run_job(s, conn, job1, api, tracked_dl, None)
        assert conn.execute("SELECT status FROM jobs WHERE id=?", (job1["id"],)).fetchone()[0] == "done"
        assert "model-Q4_K_M.gguf" in downloaded and "backup/model-Q4_K_M.gguf" not in downloaded

        # 3. Model page links to Pick quants, and Discover/Add row links ALWAYS open /explore/org/Model-GGUF
        mpage = c.get(f"/model/{mid}").text
        assert 'href="/explore/org/Model-GGUF"' in mpage and "Pick quants" in mpage
        dpage = c.get("/discover?src=hf&q=Model").text
        assert "in library" in dpage and 'class="row-link" href="/explore/org/Model-GGUF"' in dpage
        apage = c.get("/add?src=hf&q=Model").text
        assert "in library" in apage and 'class="row-link" href="/explore/org/Model-GGUF"' in apage

        # 4. Returning to /explore/org/Model-GGUF keeps identical layout & shows Downloaded vs Not downloaded
        picker2 = c.get("/explore/org/Model-GGUF").text
        assert "Available quants" in picker2 and "Add to library" in picker2 and "two-machine model" in picker2
        assert ">Downloaded<" in picker2 and ">Not downloaded<" in picker2
        assert 'value="model-Q4_K_M.gguf"' in picker2 and "checked disabled" in picker2
        assert "Open in Library" in picker2

        # 5. Add a second quant (Q5_K_M) at the SAME upstream commit SHA: stays on picker, merges patterns, downloads only Q5_K_M
        downloaded.clear()
        r2 = c.post("/add", data={"source": "huggingface.co/org/Model-GGUF/tree/" + "a" * 40,
                                  "category": "llm/general", "include_patterns": "model-Q5_K_M.gguf",
                                  "from_picker": "1", "stay_on_explore": "1", "download_now": "1"},
                    headers=hdr, follow_redirects=False)
        assert r2.status_code == 303 and r2.headers["location"].startswith("/explore/org/Model-GGUF?notice=")
        m_row = conn.execute("SELECT include_patterns, notes FROM models WHERE id=?", (mid,)).fetchone()
        assert m_row["include_patterns"] == "model-Q4_K_M.gguf, model-Q5_K_M.gguf"
        assert m_row["notes"] == "two-machine model"

        job2 = worker.claim_next(conn)
        worker.run_job(s, conn, job2, api, tracked_dl, None)
        job2_row = conn.execute("SELECT status, message FROM jobs WHERE id=?", (job2["id"],)).fetchone()
        assert job2_row["status"] == "done" and "updated" in job2_row["message"]
        assert downloaded == ["model-Q5_K_M.gguf"]   # Q4_K_M + README/config reused without re-download

        rev = conn.execute("SELECT * FROM revisions WHERE model_id=?", (mid,)).fetchone()
        rev_files = {r["relpath"] for r in conn.execute("SELECT relpath FROM files WHERE revision_id=?", (rev["id"],))}
        assert {"model-Q4_K_M.gguf", "model-Q5_K_M.gguf", "README.md", "config.json"} <= rev_files
        assert (s.rev_dir(rev) / "model-Q4_K_M.gguf").is_file() and (s.rev_dir(rev) / "model-Q5_K_M.gguf").is_file()

        # 6. Model page, /api/use, /hf/v2, /v1/models and llama-swap.yaml expose both quants
        mpage2 = c.get(f"/model/{mid}?quant=Q4_K_M").text
        assert "Archived quants:" in mpage2 and "?quant=Q5_K_M" in mpage2
        u4 = c.get("/api/use?model=org/Model-GGUF&quant=Q4_K_M").json()
        u5 = c.get("/api/use?model=org/Model-GGUF:Q5_K_M").json()
        assert u4["main_file"] == "model-Q4_K_M.gguf" and u4["selected_quant"] == "Q4_K_M"
        assert u5["main_file"] == "model-Q5_K_M.gguf" and u5["selected_quant"] == "Q5_K_M"
        assert len(u4["quants"]) == 2
        assert c.get("/hf/v2/org/Model-GGUF/manifests/Q4_K_M").json()["ggufFile"]["rfilename"] == "model-Q4_K_M.gguf"
        assert c.get("/hf/v2/org/Model-GGUF/manifests/Q5_K_M").json()["ggufFile"]["rfilename"] == "model-Q5_K_M.gguf"

        v1_ids = [x["id"] for x in c.get("/v1/models").json()["data"]]
        assert "org/Model-GGUF" in v1_ids and "org/Model-GGUF:Q4_K_M" in v1_ids and "org/Model-GGUF:Q5_K_M" in v1_ids
        machinesmod.save(conn, "pc", 24, 64)
        swap = c.get("/api/llama-swap.yaml?machine=pc").text
        assert '"org/Model-GGUF:Q4_K_M":' in swap and '"org/Model-GGUF:Q5_K_M":' in swap

        # 7. Per-quant alias resolves the chosen quant (not just the larger one) and survives registry rebuild
        ar = c.post("/alias", data={"name": "fast-code", "profile": "default", "revision_id": rev["id"],
                                    "quant": "Q4_K_M", "next": f"/model/{mid}"}, headers=hdr, follow_redirects=False)
        assert ar.status_code == 303
        dl = c.get("/dl/fast-code", follow_redirects=False)
        assert dl.status_code == 307 and dl.headers["location"].endswith("/model-Q4_K_M.gguf")
        assert c.get("/api/aliases").json()[0]["file"] == "model-Q4_K_M.gguf"
        assert c.get("/api/aliases").json()[0]["quant"] == "Q4_K_M"
        assert c.get("/hf/v2/library/fast-code/manifests/latest").json()["ggufFile"]["rfilename"] == "model-Q4_K_M.gguf"

        # Push a specific quant (Q4_K_M) rather than the larger Q5_K_M
        pr = c.post(f"/revision/{rev['id']}/ollama",
                    data={"target": "pc", "name": "model:q4_k_m", "main_file": "model-Q4_K_M.gguf"},
                    headers=hdr, follow_redirects=False)
        assert pr.status_code == 303
        import json as jsonmod
        push_job = conn.execute("SELECT id, params FROM jobs WHERE kind='ollama-push' ORDER BY id DESC LIMIT 1").fetchone()
        assert jsonmod.loads(push_job["params"])["files"] == ["model-Q4_K_M.gguf"]
        conn.execute("UPDATE jobs SET status='done' WHERE id=?", (push_job["id"],))

        # Rebuild into a fresh DB restores both quants and the alias's quant
        fresh_conn = db.connect(tmp_path / "d" / "rebuilt.sqlite3")
        rep = recovery.rebuild(s, fresh_conn)
        assert rep["added_revisions"] == 1 and rep["aliases"] == 1
        assert fresh_conn.execute("SELECT quant FROM aliases WHERE name='fast-code'").fetchone()[0] == "Q4_K_M"
        fresh_conn.close()

        # 8. Removing a quant: refused while an alias targets Q4_K_M; allowed for Q5_K_M and frees space cleanly
        blocked = c.post(f"/revision/{rev['id']}/remove-quant", data={"quant": "model-Q4_K_M.gguf"},
                         headers=hdr, follow_redirects=False)
        assert blocked.status_code == 303 and "fast-code" in blocked.headers["location"]
        assert (s.rev_dir(rev) / "model-Q4_K_M.gguf").is_file()

        removed = c.post(f"/revision/{rev['id']}/remove-quant", data={"quant": "model-Q5_K_M.gguf"},
                         headers=hdr, follow_redirects=False)
        assert removed.status_code == 303 and "notice=" in removed.headers["location"]
        assert not (s.rev_dir(rev) / "model-Q5_K_M.gguf").exists()
        assert (s.rev_dir(rev) / "model-Q4_K_M.gguf").is_file()
        assert conn.execute("SELECT include_patterns FROM models WHERE id=?", (mid,)).fetchone()[0] == "model-Q4_K_M.gguf"

        # Removing the last remaining quant is refused (use Delete model instead)
        last_rm = c.post(f"/revision/{rev['id']}/remove-quant", data={"quant": "model-Q4_K_M.gguf"},
                         headers=hdr, follow_redirects=False)
        assert last_rm.status_code == 303 and "error=" in last_rm.headers["location"]
    finally:
        if s.root.exists():
            fetch.make_writable(s.root)


def test_multi_quant_simultaneous_checkbox_selection(tmp_path):
    from modellocker import fetch
    from tests.test_library import FakeApi, FakeRepo, GGUF_REPO, run_next

    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3", runner_name="pc")
    api = FakeApi()
    api.repos["org/Model-GGUF"] = FakeRepo({**GGUF_REPO, "model-BF16.gguf": b"bf" * 400})
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=api.download,
                     http_factory=lambda: Http(tiny_gguf() + b"\0" * 100))
    c = TestClient(app, base_url="http://lib.test")
    conn = app.state.conn
    try:
        r = c.post("/add", data={"source": "huggingface.co/org/Model-GGUF/tree/" + "a" * 40,
                                 "category": "llm/general",
                                 "include_patterns": ["model-Q4_K_M.gguf", "model-Q8_0.gguf"],
                                 "from_picker": "1", "download_now": "1"},
                   headers={"origin": "http://lib.test"}, follow_redirects=False)
        assert r.status_code == 303
        assert run_next(s, conn, api)["status"] == "done"
        rev = conn.execute("SELECT id FROM revisions").fetchone()
        files = {row[0] for row in conn.execute("SELECT relpath FROM files WHERE revision_id=?", (rev["id"],))}
        assert "model-Q4_K_M.gguf" in files and "model-Q8_0.gguf" in files and "model-BF16.gguf" not in files
    finally:
        if s.root.exists():
            fetch.make_writable(s.root)
