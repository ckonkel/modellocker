import json

import httpx
import pytest
from fastapi.testclient import TestClient

from modellocker import config, db, machines, selfupdate, sourcekeys
from modellocker.web import create_app
from tests.test_library import GGUF_REPO, FakeRepo, add_model, env, queue, run_next  # noqa: F401 - fixtures

H = {"origin": "http://lib.test"}


def archive(s, conn, api):
    api.repos["org/Model-GGUF"] = FakeRepo(GGUF_REPO)
    mid = add_model(conn, patterns="*Q4_K_M*")
    queue(conn, mid)
    assert run_next(s, conn, api)["status"] == "done"
    rev = conn.execute("SELECT id FROM revisions WHERE model_id=?", (mid,)).fetchone()["id"]
    conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES ('best-coding','default',?,?)",
                 (rev, db.now()))
    return mid


class Upstream:
    """A fake model server: records requests, answers like llama-swap or Ollama."""
    def __init__(self, ollama=False):
        self.ollama, self.seen, self.pulled = ollama, [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, request.url.path, request.content))
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.13"}) if self.ollama else httpx.Response(404)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        if request.url.path == "/api/pull":
            self.pulled.append(json.loads(request.content)["model"])
            return httpx.Response(200, json={"status": "success"})
        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content)
            return httpx.Response(200, json={"choices": [{"message": {"content": f"hi from {body['model']}"}}]})
        return httpx.Response(404)


@pytest.fixture
def gw(env):
    s, conn, api = env
    up = Upstream()
    app = create_app(s, start_worker=False, api_factory=lambda: api, download=api.download, http_factory=lambda: None,
                     gateway_client=lambda: httpx.AsyncClient(transport=httpx.MockTransport(lambda r: up(r))))
    return TestClient(app, base_url="http://lib.test"), s, conn, api, up


def test_models_and_forwarding(gw):
    c, s, conn, api, up = gw
    archive(s, conn, api)
    ids = [m["id"] for m in c.get("/v1/models").json()["data"]]
    assert ids[0] == "best-coding" and "org/Model-GGUF" in ids
    msg = {"model": "best-coding", "messages": [{"role": "user", "content": "hi"}]}
    r = c.post("/v1/chat/completions", json=msg)
    assert r.status_code == 503 and "model server" in r.json()["error"]["message"]      # no machine has one yet
    machines.save(conn, "gaming-pc", 24, 64, runner_url="http://gaming-pc:8080/v1")
    machines.set_default(conn, "gaming-pc")
    r = c.post("/v1/chat/completions", json=msg)
    assert r.status_code == 200 and r.headers["x-modellocker-machine"] == "gaming-pc"
    assert r.json()["choices"][0]["message"]["content"] == "hi from best-coding"        # llama-swap: name unchanged
    assert c.post("/v1/chat/completions", json={**msg, "model": "nope/nope"}).status_code == 404
    r = c.post("/v1/chat/completions", json={**msg, "model": "org/Model-GGUF@laptop"})
    assert r.status_code == 503 and "laptop" in r.json()["error"]["message"]


def test_ollama_server_pulls_from_archive_first(gw):
    c, s, conn, api, up = gw
    archive(s, conn, api)
    up.ollama = True
    machines.save(conn, "box", 16, 32, runner_url="http://box:11434")
    machines.set_default(conn, "box")
    r = c.post("/v1/chat/completions", json={"model": "best-coding", "messages": []})
    assert r.status_code == 200
    assert up.pulled == ["lib.test/library/best-coding"]
    assert "hi from lib.test/library/best-coding" in r.text


def test_llama_swap_config(gw):
    c, s, conn, api, up = gw
    archive(s, conn, api)
    machines.save(conn, "gaming-pc", 24, 64)
    y = c.get("/api/llama-swap.yaml?machine=gaming-pc").text
    assert '"best-coding":' in y and "-mu http://lib.test/files/" in y and "${PORT}" in y
    s.host_library = "/srv/models"
    machines.save(conn, "gaming-pc", 24, 64, local=True)
    y = c.get("/api/llama-swap.yaml?machine=gaming-pc").text
    assert "-m /srv/models/" in y and "-mu" not in y
    assert c.get("/api/llama-swap.yaml?machine=nope").status_code == 404


def test_this_computer_tab(gw):
    c, s, conn, api, up = gw
    mid = archive(s, conn, api)
    assert 'data-tab="local"' not in c.get(f"/model/{mid}").text
    s.host_library = "./library"                      # relative: no usable path
    assert 'data-tab="local"' not in c.get(f"/model/{mid}").text
    s.host_library = "/srv/models"
    page = c.get(f"/model/{mid}").text
    assert 'data-tab="local"' in page and "llama-server -m /srv/models/" in page


def test_source_keys(gw, monkeypatch):
    c, s, conn, api, up = gw
    monkeypatch.delenv("HF_TOKEN", raising=False)
    r = c.post("/connect/sources", data={"name": "huggingface", "value": "hf_abcdefghijklmnop", "action": "save"},
               headers=H, follow_redirects=False)
    assert r.status_code == 303 and s.hf_token == "hf_abcdefghijklmnop"
    page = c.get("/connect").text
    assert "hf_abcdefghijklmnop" not in page and "mnop" not in page
    st = c.get("/api/status").json()
    assert [x for x in st["sources"] if x["name"] == "huggingface"][0]["configured"]
    assert "hf_abcdefghijklmnop" not in json.dumps(st)
    sourcekeys.save(conn, s, "huggingface", "")
    assert s.hf_token is None
    with pytest.raises(ValueError):
        sourcekeys.save(conn, s, "huggingface", "two words")
    monkeypatch.setenv("HF_TOKEN", "hf_fromenvironment1")
    s.hf_token = "hf_fromenvironment1"
    sourcekeys.save(conn, s, "huggingface", "hf_savedbutignored")
    assert s.hf_token == "hf_fromenvironment1"           # the environment wins


def test_status_and_version(gw):
    c, s, conn, api, up = gw
    st = c.get("/api/status").json()
    assert st["models"] == 0 and st["setup_todo"] and st["version"]["current"]
    assert selfupdate.newer("99.0.0") and not selfupdate.newer("0.0.1") and not selfupdate.newer("")

    class Http:
        def get(self, url, **kw):
            return httpx.Response(200, json={"tag_name": "v99.1.0", "html_url": "https://example.test/r"},
                                  request=httpx.Request("GET", url))
    out = selfupdate.check(conn, Http())
    assert out["update_available"] and out["latest"] == "99.1.0"
    assert "ModelLocker 99.1.0 is out" in c.get("/").text
    assert "docker compose pull" in c.get("/about").text
    assert c.get("/api/version").json()["latest"] == "99.1.0"
    assert conn.execute("SELECT COUNT(*) FROM events WHERE kind='modellocker-update'").fetchone()[0] == 1
    selfupdate.check(conn, Http())                        # the same release again: no second event
    assert conn.execute("SELECT COUNT(*) FROM events WHERE kind='modellocker-update'").fetchone()[0] == 1


def test_maintenance_window():
    assert config._hours("2-6") == (2, 6) and config._hours("") is None and config._hours("x") is None
    assert config.in_window((2, 6), 3) and not config.in_window((2, 6), 7)
    assert config.in_window((22, 6), 23) and config.in_window((22, 6), 1) and not config.in_window((22, 6), 12)
    assert config.in_window(None, 12)


def test_local_machine_holds_ram_back(env):
    s, conn, api = env
    machines.save(conn, "server", 24, 64)
    plain = machines.runner(machines.by_name(conn, "server")).ram_usable_gb
    machines.save(conn, "server", 24, 64, local=True)
    assert machines.runner(machines.by_name(conn, "server")).ram_usable_gb == plain - 2.0
    machines.save(conn, "other", 8, 16, local=True)       # only one computer is the server
    assert not machines.by_name(conn, "server")["local"]
    with pytest.raises(ValueError):
        machines.save(conn, "other", 8, 16, runner_url="ftp://x")


def test_theme_switch_and_confirm_dialog(gw):
    c, *_ = gw
    page = c.get("/").text
    assert "data-theme-switch" in page and 'id="confirm"' in page and "ml-theme" in page


def test_llms_txt(gw):
    c, *_ = gw
    t = c.get("/llms.txt").text
    assert "http://lib.test/mcp" in t and "/v1" in t and "server_status" in t


def test_openapi_schema(gw):
    c, *_ = gw
    paths = c.get("/api/openapi.json").json()["paths"]
    assert "/v1/models" in paths and "/api/status" in paths
    ids = [op["operationId"] for ops in paths.values() for op in ops.values() if isinstance(op, dict)]
    assert len(ids) == len(set(ids))
