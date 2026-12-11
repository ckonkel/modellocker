import json

import pytest
from fastapi.testclient import TestClient

from modellocker import demo
from modellocker.config import Settings
from modellocker.web import create_app


def test_demo_fills_empty_registry(tmp_path):
    seed = tmp_path / "list.json"
    seed.write_text(json.dumps([
        {"source": "unsloth/gemma-4-E4B-it-GGUF", "category": "llm/general", "revision": "a" * 40, "size": 5_000_000_000,
         "weight_files": ["gemma-4-E4B-it-Q4_K_M.gguf", "mmproj-F16.gguf"], "license": "gemma", "patterns": ["*Q4_K_M*"], "tier": "llm-gpu", "kind": "hf"},
        {"source": "openai/whisper-large-v3-turbo", "category": "audio/speech-to-text", "revision": "b" * 40,
         "size": 1_600_000_000, "weight_files": ["model.safetensors"], "license": "mit", "tier": "audio", "kind": "hf"}]))
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "d" / "r.sqlite3")
    assert "2 models" in demo.run(s, seed)
    f = s.root / "models/llm/general/unsloth__gemma-4-E4B-it-GGUF" / ("a" * 40) / "gemma-4-E4B-it-Q4_K_M.gguf"
    assert f.stat().st_size == 4_500_000_000
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c = TestClient(app)
    page = c.get("/").text
    assert "gemma-4-E4B-it-GGUF" in page and "Laptop kit" in page and "Fits my GPU" in page
    assert c.get("/model/1").status_code == 200 and c.get("/aliases").status_code == 200
    with pytest.raises(SystemExit):
        demo.run(s, seed)
