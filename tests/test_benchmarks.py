import json

import pytest

from modellocker import benchmarks, db, seed_import
from modellocker.config import Settings

ENTRIES = [
    {"source": "ornith-ai/Ornith-1.5-9B-GGUF", "tier": "llm-5070", "category": "llm/coding", "revision": "c" * 40,
     "patterns": ["*Q5_K_M*"], "size": 7e9, "gated": False},
    {"source": "org/small", "tier": "llm-5070", "category": "llm/general", "revision": "d" * 40,
     "patterns": [], "size": 5e9, "gated": False},
]

DATA = {
    "hf:ornith-ai/Ornith-1.5-9B-GGUF": [
        {"name": "SWE-bench Verified", "value": "62%", "source": "Artificial Analysis",
         "url": "https://artificialanalysis.ai/x", "self_reported": False, "basis": ""},
        {"name": "Arena", "value": "1320", "source": "LMArena", "url": "https://lmarena.ai/x", "basis": ""},
        {"name": "MMLU-Pro", "value": "71", "source": "Ornith", "url": "https://hf.co/x", "self_reported": True,
         "basis": "base: Ornith-1.5-9B"},
        {"name": "fourth", "value": "1", "source": "x", "url": ""},
    ],
    "hf:org/small": [],
    "hf:not/in-library": [{"name": "Elo", "value": "900", "source": "AA", "url": "https://a.b"}],
}


def setup(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "reg.sqlite3", cap_bytes=10**12)
    s.ensure_dirs()
    conn = db.connect(s.db_path)
    seed_import.apply(conn, s.root, seed_import.plan(conn, ENTRIES))
    return s, conn


def test_apply_replaces_caps_and_exports(tmp_path):
    s, conn = setup(tmp_path)
    assert benchmarks.apply(conn, s.root, DATA) == 4          # 3 (capped) + 0 + 1 for a model not added yet
    assert benchmarks.apply(conn, s.root, DATA) == 4          # idempotent: replaced, not duplicated
    rows = benchmarks.by_key(conn)["hf:ornith-ai/Ornith-1.5-9B-GGUF"]
    assert [r["name"] for r in rows] == ["SWE-bench Verified", "Arena", "MMLU-Pro"]
    assert benchmarks.summary(rows) == "SWE-bench Verified 62% · Arena 1320"
    assert "self-reported, base: Ornith-1.5-9B" in benchmarks.tip(rows)
    manifest = json.loads((s.root / "manifests" / "library.json").read_text())
    m = next(m for m in manifest["models"] if m["key"] == "hf:ornith-ai/Ornith-1.5-9B-GGUF")
    assert m["benchmarks"][0]["value"] == "62%"


def test_rejects_non_http_links(tmp_path):
    s, conn = setup(tmp_path)
    with pytest.raises(ValueError):
        benchmarks.apply(conn, s.root, {"hf:org/small": [{"name": "x", "value": "1", "url": "javascript:alert(1)"}]})


def test_scores_render_in_table_and_model_page(tmp_path):
    from fastapi.testclient import TestClient
    from modellocker.web import create_app
    s, conn = setup(tmp_path)
    benchmarks.apply(conn, s.root, DATA)
    c = TestClient(create_app(s, start_worker=False, api_factory=lambda: None, download=None,
                              http_factory=lambda: None), base_url="http://lib.test")
    assert "SWE-bench Verified 62% · Arena 1320" in c.get("/").text          # cards
    page = c.get("/?view=rows").text
    assert ">Scores<" in page and "SWE-bench Verified 62% · Arena 1320" in page
    assert 'href="https://artificialanalysis.ai/x"' in page
    mid = conn.execute("SELECT id FROM models WHERE key='hf:ornith-ai/Ornith-1.5-9B-GGUF'").fetchone()["id"]
    detail = c.get(f"/model/{mid}").text
    assert "MMLU-Pro" in detail and "(self-reported)" in detail and "base: Ornith-1.5-9B" in detail
    small = conn.execute("SELECT id FROM models WHERE key='hf:org/small'").fetchone()["id"]
    assert "No published scores yet" in c.get(f"/model/{small}").text
