"""Live checks against the real sources. Skipped unless MODELLOCKER_LIVE=1; .github/workflows/live.yml runs them
weekly so a changed search page or API fails CI before anyone notices in the app."""
import os

import httpx
import pytest
from huggingface_hub import HfApi

from modellocker import db, finder
from modellocker import fit as fitmod
from modellocker import providers
from modellocker.explore import search

pytestmark = pytest.mark.skipif(os.environ.get("MODELLOCKER_LIVE") != "1", reason="live network check")


@pytest.fixture(scope="module")
def http():
    with httpx.Client(headers={"User-Agent": "modellocker-live-check/1.0"}) as c:
        yield c


def test_hugging_face_search(tmp_path):
    hits = search(db.connect(tmp_path / "r.sqlite3"), HfApi(), "qwen3 gguf", limit=5)
    assert hits and all("/" in h.id for h in hits)


def test_ollama_search_page(http):
    names = [r["title"] for r in finder.ollama(http, "qwen3")]
    assert len(names) >= 3 and any(n.startswith("qwen3") for n in names), names


def test_ollama_tags_page_and_registry(http, tmp_path):
    rows = finder.ollama_tags(db.connect(tmp_path / "r.sqlite3"), http, "qwen3", fitmod.DEFAULT)
    assert len(rows) >= 3 and all(r["size"] > 10**8 for r in rows), rows      # more than the fallback 'latest'
    assert finder.ollama_exact(http, "qwen3") == "qwen3" and finder.ollama_exact(http, "no-such-model-zz9") == ""
    _, man = providers.ollama_manifest(http, "library/qwen3:latest")
    assert man.get("layers")


def test_modelscope_search(http):
    rows = finder.modelscope(http, "qwen3")
    assert rows and all(r["id"].startswith("ms:") and r["org"] for r in rows), rows[:2]


def test_civitai_search(http):
    rows = finder.civitai(http, "flux")
    assert rows and all(r["id"].startswith("civitai.com/models/") for r in rows), rows[:2]
