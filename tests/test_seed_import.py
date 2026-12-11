from modellocker import db, seed_import
from modellocker.config import Settings

ENTRIES = [
    {"source": "civitai:123456:654321", "tier": "image", "category": "image/checkpoints",
     "revision": "v654321", "patterns": [], "size": 7e9, "gated": False},
    {"source": "org/big-archive", "tier": "llm-archive", "category": "llm/general", "revision": "a" * 40,
     "patterns": ["*Q2*"], "size": 80e9, "gated": False},
    {"source": "org/gated", "tier": "image", "category": "image/checkpoints", "revision": "b" * 40,
     "patterns": [], "size": 5e9, "gated": "auto"},
    {"source": "ornith-ai/Ornith-1.5-9B-GGUF", "tier": "llm-gpu", "category": "llm/coding", "revision": "c" * 40,
     "patterns": ["*Q5_K_M*", "*mmproj*"], "size": 7e9, "gated": False},
    {"source": "org/small", "tier": "llm-gpu", "category": "llm/general", "revision": "d" * 40,
     "patterns": [], "size": 5e9, "gated": False},
]


def setup(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "reg.sqlite3", cap_bytes=10**12)
    s.ensure_dirs()
    return s, db.connect(s.db_path)


def test_plan_orders_by_tier_and_skips_gated(tmp_path):
    s, conn = setup(tmp_path)
    planned = seed_import.plan(conn, ENTRIES)
    assert [e["source"] for e, _ in planned] == [
        "ornith-ai/Ornith-1.5-9B-GGUF", "org/small", "civitai:123456:654321", "org/gated", "org/big-archive"]
    assert dict((e["source"], a) for e, a in planned)["org/gated"].startswith("skip: gated")


def test_apply_queues_pinned_revisions_once(tmp_path):
    s, conn = setup(tmp_path)
    n = seed_import.apply(conn, s.root, seed_import.plan(conn, ENTRIES))
    assert n == 4
    jobs = conn.execute("SELECT m.key, m.include_patterns, m.civitai_version, j.requested_revision FROM jobs j "
                        "JOIN models m ON m.id=j.model_id ORDER BY j.id").fetchall()
    assert jobs[0]["key"] == "hf:ornith-ai/Ornith-1.5-9B-GGUF"
    assert jobs[0]["requested_revision"] == "c" * 40
    assert jobs[0]["include_patterns"] == "*Q5_K_M*, *mmproj*"
    civ = [j for j in jobs if j["key"] == "civitai:123456"][0]
    assert civ["requested_revision"] == "654321" and civ["civitai_version"] == "654321"
    # second run: everything already queued
    assert all(a != "queue" for _, a in seed_import.plan(conn, ENTRIES))


def test_already_downloaded_revision_is_skipped(tmp_path):
    s, conn = setup(tmp_path)
    cur = conn.execute("INSERT INTO models(key, source, repo_id, name, category, status, created_at) "
                       "VALUES ('civitai:123456','civitai','123456','x','image/checkpoints','active',?)", (db.now(),))
    conn.execute("INSERT INTO revisions(model_id, revision, path, status, downloaded_at) VALUES (?,?,?,?,?)",
                 (cur.lastrowid, "v654321", "p", "active", db.now()))
    planned = dict((e["source"], a) for e, a in seed_import.plan(conn, ENTRIES))
    assert planned["civitai:123456:654321"] == "skip: already downloaded"


def test_descriptions_links_and_fit_render(tmp_path):
    from fastapi.testclient import TestClient
    from modellocker.web import create_app
    s, conn = setup(tmp_path)
    seed_import.apply(conn, s.root, seed_import.plan(conn, ENTRIES))
    whys = {"keep me"}
    conn.execute("UPDATE models SET notes='my own note' WHERE key='hf:org/small'")
    n = seed_import.apply_descriptions(conn, s.root, {"hf:ornith-ai/Ornith-1.5-9B-GGUF": "Coding model & fast.",
                                                     "hf:org/small": "would overwrite", "hf:missing/x": "nope"}, whys)
    assert n == 1
    c = TestClient(create_app(s, start_worker=False, api_factory=lambda: None, download=None,
                              http_factory=lambda: None), base_url="http://lib.test")
    page = c.get("/?view=rows").text
    assert "Coding model &amp; fast." in page and "my own note" in page
    assert 'href="https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF"' in page
    assert 'href="https://civitai.com/models/123456"' in page
    assert 'fit-badge fit-gpu' in page and 'fit-badge fit-no' in page   # 7 GB est vs 80 GB archive
    mid = conn.execute("SELECT id FROM models WHERE key='hf:ornith-ai/Ornith-1.5-9B-GGUF'").fetchone()["id"]
    detail = c.get(f"/model/{mid}").text
    assert '<p class="lead">Coding model &amp; fast.</p>' in detail and "fits in the GPU" in detail
