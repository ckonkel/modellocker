"""The /hf endpoint, exercised with the real huggingface_hub client over real HTTP."""
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from test_network import lib  # noqa: F401  (fixture: two GGUF models, alias best-chat)


@pytest.fixture
def server(lib):  # noqa: F811
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = lib["c"].app
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", lib
    srv.should_exit = True
    t.join(5)


def test_huggingface_hub_downloads_from_archive(server, tmp_path, monkeypatch):
    base, lib = server
    import huggingface_hub
    from huggingface_hub import HfApi, hf_hub_download, snapshot_download
    endpoint = base + "/hf"
    monkeypatch.setenv("HF_HUB_DISABLE_XET", "1")
    api = HfApi(endpoint=endpoint, token=False)
    info = api.model_info("org/Chat-9B-GGUF")
    assert info.sha == "a" * 40
    assert {s.rfilename for s in info.siblings} == {"Chat-9B-Q4_K_M.gguf", "mmproj-Chat-F16.gguf", "README.md"}
    p = hf_hub_download("org/Chat-9B-GGUF", "Chat-9B-Q4_K_M.gguf", endpoint=endpoint, cache_dir=tmp_path / "c", token=False)
    assert open(p, "rb").read().startswith(b"GGUF")
    snap = snapshot_download("library/best-chat", endpoint=endpoint, cache_dir=tmp_path / "c2", token=False)
    assert sorted(x.name for x in __import__("pathlib").Path(snap).iterdir()) == \
        ["Chat-9B-Q4_K_M.gguf", "README.md", "mmproj-Chat-F16.gguf"]
    with pytest.raises(huggingface_hub.errors.RepositoryNotFoundError):
        api.model_info("someone/not-archived")
    with pytest.raises(huggingface_hub.errors.EntryNotFoundError):
        hf_hub_download("org/Chat-9B-GGUF", "nope.gguf", endpoint=endpoint, cache_dir=tmp_path / "c3", token=False)
    files = api.list_repo_files("org/Big-GGUF")
    assert sorted(files) == ["Big-00001-of-00002.gguf", "Big-00002-of-00002.gguf"]


def test_llamacpp_manifest_and_use(server):
    base, lib = server
    m = httpx.get(base + "/hf/v2/org/Chat-9B-GGUF/manifests/Q4_K_M").json()
    assert m["ggufFile"]["rfilename"] == "Chat-9B-Q4_K_M.gguf" and m["mmprojFile"]["rfilename"] == "mmproj-Chat-F16.gguf"
    assert httpx.get(base + "/hf/v2/org/Chat-9B-GGUF/manifests/latest").status_code == 200
    assert httpx.get(base + "/hf/v2/org/Chat-9B-GGUF/manifests/Q8_0").status_code == 404
    refs = httpx.get(base + "/hf/api/models/org/Chat-9B-GGUF/refs").json()      # newer llama.cpp resolves main here
    assert refs["branches"][0]["targetCommit"] == "a" * 40
    big = httpx.get(base + "/hf/v2/org/Big-GGUF/manifests/latest").json()
    assert big["ggufFile"]["rfilename"] == "Big-00001-of-00002.gguf"
    r = httpx.get(base + "/hf/org/Chat-9B-GGUF/resolve/main/Chat-9B-Q4_K_M.gguf", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.content == b"GGUF" and r.headers["x-repo-commit"] == "a" * 40
    use = httpx.get(base + "/api/use", params={"model": "best-chat"}).json()
    assert use["repo"] == "library/best-chat" and use["main_file"] == "Chat-9B-Q4_K_M.gguf"
    assert use["use"]["llama.cpp"]["command"] == "MODEL_ENDPOINT=http://nas:8770/hf/ llama-server -hf library/best-chat:Q4_K_M"
    assert use["use"]["huggingface_hub"]["command"] == "HF_ENDPOINT=http://nas:8770/hf hf download library/best-chat"
    assert httpx.get(base + "/api/use", params={"model": "nope"}).status_code == 404
