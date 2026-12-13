"""Ollama registry (pull), recipes, API keys and the MCP server."""
import hashlib
import json
import struct

import httpx

from modellocker import agent, db, gguf, registry
from test_network import lib  # noqa: F401  (fixture)


def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def tiny_gguf(arch="gemma4", ftype=17, dims=(4, 8)) -> bytes:
    kv = [("general.architecture", 8, _s(arch)), ("general.file_type", 4, struct.pack("<I", ftype)),
          ("tokenizer.ggml.tokens", 9, struct.pack("<IQ", 8, 2) + _s("a") + _s("b")),
          ("tokenizer.chat_template", 8, _s("{{ messages }}"))]
    out = b"GGUF" + struct.pack("<IQQ", 3, 1, len(kv))
    for k, t, v in kv:
        out += _s(k) + struct.pack("<I", t) + v
    out += _s("tok.weight") + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims)
    out += struct.pack("<IQ", 0, 0)
    return out + b"\0" * 64


def test_gguf_header(tmp_path):
    p = tmp_path / "m.gguf"
    p.write_bytes(tiny_gguf())
    s = gguf.summary(p)
    assert {k: s[k] for k in ("architecture", "file_type", "parameter_size", "chat_template")} ==         {"architecture": "gemma4", "file_type": "Q5_K_M", "parameter_size": "32", "chat_template": "{{ messages }}"}
    p.write_bytes(b"GGUFnope")
    assert gguf.summary(p) == {}
    assert gguf.human_params(7_520_000_000) == "7.5B" and gguf.human_params(122_000_000_000) == "122B"


def _swap_main(lib, data: bytes):  # noqa: F811
    conn, s = lib["conn"], lib["s"]
    rev = conn.execute("SELECT * FROM revisions WHERE id=?", (lib["rid"],)).fetchone()
    (s.root / rev["path"] / "Chat-9B-Q4_K_M.gguf").write_bytes(data)
    conn.execute("UPDATE files SET size=?, sha256=? WHERE revision_id=? AND relpath='Chat-9B-Q4_K_M.gguf'",
                 (len(data), hashlib.sha256(data).hexdigest(), lib["rid"]))
    return hashlib.sha256(data).hexdigest()


def test_registry_pull_alias_and_repo(lib):  # noqa: F811
    c = lib["c"]
    sha = _swap_main(lib, tiny_gguf())
    assert c.get("/v2/").status_code == 200
    r = c.get("/v2/library/best-chat/manifests/latest")
    assert r.status_code == 200 and r.headers["content-type"].startswith(registry.MANIFEST_TYPE)
    m = r.json()
    kinds = [x["mediaType"].rsplit(".", 1)[-1] for x in m["layers"]]
    assert kinds == ["model", "projector", "params"]
    assert m["layers"][0]["digest"] == "sha256:" + sha
    cfg = c.get(f"/v2/library/best-chat/blobs/{m['config']['digest']}").json()
    assert cfg["renderer"] == "gemma4" and cfg["parser"] == "gemma4" and cfg["file_type"] == "Q5_K_M"
    params = c.get(f"/v2/library/best-chat/blobs/{m['layers'][2]['digest']}").json()
    assert params == {"stop": ["<turn|>"]}
    direct = c.get(f"/v2/library/best-chat/blobs/sha256:{sha}", follow_redirects=False)
    assert direct.status_code == 200 and direct.headers["location"] == f"/files/{lib['rid']}/Chat-9B-Q4_K_M.gguf"
    blob = c.get(f"/v2/library/best-chat/blobs/sha256:{sha}", headers={"Range": "bytes=0-3"})
    assert blob.status_code == 206 and blob.content == b"GGUF"
    assert c.head("/v2/library/best-chat/manifests/latest").status_code == 200
    # by repo, tag = quant
    assert c.get("/v2/org/Chat-9B-GGUF/manifests/Q4_K_M").json()["layers"][0]["digest"] == "sha256:" + sha
    assert c.get("/v2/org/chat-9b-gguf/manifests/latest").status_code == 200
    for bad in ("/v2/org/Chat-9B-GGUF/manifests/Q8_0", "/v2/library/nope/manifests/latest",
                "/v2/org/Big-GGUF/manifests/latest", "/v2/someone/else/manifests/latest"):
        r = c.get(bad)
        assert r.status_code == 404 and r.json()["errors"][0]["code"] == "MANIFEST_UNKNOWN", bad
    assert c.get("/v2/x/y/blobs/sha256:" + "0" * 64).status_code == 404
    assert c.get("/v2/x/y/blobs/../../etc").status_code in (400, 404)
    use = c.get("/api/use", params={"model": "best-chat"}).json()["use"]["ollama"]
    assert use["command"] == "ollama pull --insecure nas:8770/library/best-chat"
    assert "built-in recipe for gemma4" in use["notes"]


def test_unknown_arch_pulls_with_defaults_then_learns(lib):  # noqa: F811
    conn, c = lib["conn"], lib["c"]
    sha = _swap_main(lib, tiny_gguf(arch="newarch"))
    m = c.get("/v2/library/best-chat/manifests/latest").json()
    assert [x["mediaType"].rsplit(".", 1)[-1] for x in m["layers"]] == ["model", "projector"]
    assert "No Ollama recipe for newarch" in c.get("/api/use", params={"model": "best-chat"}).json()["use"]["ollama"]["recipe_hint"]

    def show(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == {"model": "chat"}
        return httpx.Response(200, json={"template": "{{ .System }}{{ .Prompt }}", "template_source": "modelfile",
                                         "modelfile": 'FROM x\nPARAMETER stop "<end>"\nPARAMETER stop <eot>\n'
                                                      "PARAMETER temperature 0.6\nPARAMETER top_k 20\n"})
    client = httpx.Client(transport=httpx.MockTransport(show))
    rev = conn.execute("SELECT * FROM revisions WHERE id=?", (lib["rid"],)).fetchone()
    path = lib["s"].root / rev["path"] / "Chat-9B-Q4_K_M.gguf"
    assert registry.learn(conn, client, "http://pc:11434", "chat", path, sha) == "newarch"
    m = c.get("/v2/library/best-chat/manifests/latest").json()
    layers = {x["mediaType"].rsplit(".", 1)[-1]: x for x in m["layers"]}
    assert c.get(f"/v2/a/b/blobs/{layers['template']['digest']}").text == "{{ .System }}{{ .Prompt }}"
    assert c.get(f"/v2/a/b/blobs/{layers['params']['digest']}").json() == \
        {"stop": ["<end>", "<eot>"], "temperature": 0.6, "top_k": 20}


def rpc(c, method, params=None, key=None, mid=1, **kw):
    h = {"Authorization": f"Bearer {key}"} if key else {}
    return c.post("/mcp", json={"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}},
                  headers={**h, **kw.pop("headers", {})})


def test_mcp_tools_and_scopes(lib):  # noqa: F811
    c, conn = lib["c"], lib["conn"]
    init = rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()
    assert init["result"]["serverInfo"]["name"] == "modellocker" and init["result"]["protocolVersion"] == "2025-06-18"
    assert c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    names = {t["name"] for t in rpc(c, "tools/list").json()["result"]["tools"]}
    assert {"search_library", "how_to_use", "download_model", "delete_revision"} <= names
    found = rpc(c, "tools/call", {"name": "search_library", "arguments": {"query": "chat"}}).json()["result"]
    assert [m["repo"] for m in found["structuredContent"]["models"]] == ["org/Chat-9B-GGUF"]
    assert found["structuredContent"]["models"][0]["aliases"] == ["best-chat"]
    use = rpc(c, "tools/call", {"name": "how_to_use", "arguments": {"model": "best-chat", "harness": "llama"}}).json()
    assert list(use["result"]["structuredContent"]["use"]) == ["llama.cpp"]
    det = rpc(c, "tools/call", {"name": "model_details", "arguments": {"model": "best-chat"}}).json()["result"]
    assert det["structuredContent"]["revisions"][0]["files"][0]["sha256"]
    # anonymous = read only
    refused = rpc(c, "tools/call", {"name": "download_model", "arguments": {"model": "best-chat"}}).json()["result"]
    assert refused["isError"] and "queue" in refused["content"][0]["text"]
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    # with a key
    key = agent.create_key(conn, "claude", ["read", "queue"])
    ok = rpc(c, "tools/call", {"name": "download_model", "arguments": {"model": "org/Chat-9B-GGUF"}}, key=key).json()
    job = ok["result"]["structuredContent"]["job_id"]
    assert conn.execute("SELECT kind FROM jobs WHERE id=?", (job,)).fetchone()["kind"] == "download"
    st = rpc(c, "tools/call", {"name": "job_status", "arguments": {"job_id": job}}, key=key).json()["result"]
    assert st["structuredContent"]["status"] == "queued"
    push = rpc(c, "tools/call", {"name": "push_to_ollama", "arguments": {"model": "best-chat", "target": "pc",
                                                                           "name": "chat"}}, key=key).json()["result"]
    params = json.loads(conn.execute("SELECT params FROM jobs WHERE id=?", (push["structuredContent"]["job_id"],))
                        .fetchone()["params"])
    assert params == {"target": "pc", "name": "chat", "files": ["Chat-9B-Q4_K_M.gguf", "mmproj-Chat-F16.gguf"]}
    bad_target = rpc(c, "tools/call", {"name": "push_to_ollama", "arguments": {"model": "best-chat", "target": "evil",
                                                                                "name": "x"}}, key=key).json()["result"]
    assert bad_target["isError"]
    mut = rpc(c, "tools/call", {"name": "set_alias", "arguments": {"alias": "x", "model": "best-chat"}}, key=key).json()
    assert mut["result"]["isError"] and "mutate" in mut["result"]["content"][0]["text"]
    # mutate key: alias + guarded delete
    admin = agent.create_key(conn, "admin", ["read", "mutate"])
    rpc(c, "tools/call", {"name": "set_alias", "arguments": {"alias": "best-big", "model": "org/Big-GGUF"}}, key=admin)
    assert conn.execute("SELECT 1 FROM aliases WHERE name='best-big'").fetchone()
    nope = rpc(c, "tools/call", {"name": "delete_revision", "arguments": {"revision_id": lib["rid"], "confirm": "a" * 40}},
               key=admin).json()["result"]
    assert nope["isError"] and "alias" in nope["content"][0]["text"]
    wrong = rpc(c, "tools/call", {"name": "delete_revision", "arguments": {"revision_id": lib["sharded"],
                                                                           "confirm": "nope"}}, key=admin).json()["result"]
    assert wrong["isError"]
    # bad key, revoked key, cross-site browser POST
    assert rpc(c, "tools/list", key="ak_nope").status_code == 401
    agent.revoke_key(conn, "claude")
    assert rpc(c, "tools/list", key=key).status_code == 401
    assert rpc(c, "tools/list", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/mcp").status_code == 405
    log = c.get("/api/agent/log").json()
    assert {"tool": "download_model", "key": None, "ok": 0} .items() <= log[-1].items() or \
        any(r["tool"] == "download_model" and r["ok"] == 0 and r["key"] is None for r in log)
    assert any(r["key"] == "claude" and r["tool"] == "download_model" and r["ok"] == 1 for r in log)


def test_anon_scopes_can_require_keys(lib):  # noqa: F811
    lib["s"].anon_scopes = []
    r = rpc(lib["c"], "tools/call", {"name": "search_library", "arguments": {}}).json()["result"]
    assert r["isError"] and "read" in r["content"][0]["text"]
    assert lib["c"].get("/api/agent/log").status_code == 401


def test_push_learns_recipe(lib):  # noqa: F811
    from modellocker import worker
    conn, fake = lib["conn"], lib["fake"]
    _swap_main(lib, tiny_gguf(arch="qwen35"))

    orig = fake.__call__

    def with_show(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.21"})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"template": "{{ .Prompt }}", "template_source": "renderer_parser",
                                             "modelfile": "RENDERER qwen3.5\nPARSER qwen3.5\nPARAMETER temperature 1\n"})
        return orig(request)
    http = httpx.Client(transport=httpx.MockTransport(with_show))
    jid = conn.execute("INSERT INTO jobs(kind, model_id, revision_id, params, created_at, updated_at) VALUES "
                       "('ollama-push',?,?,?,?,?)", (lib["mid"], lib["rid"], json.dumps(
                           {"target": "pc", "name": "chat", "files": ["Chat-9B-Q4_K_M.gguf"]}), db.now(), db.now())).lastrowid
    job = worker.claim_next(conn, True)
    worker.run_job(lib["s"], conn, job, None, None, http)
    msg = conn.execute("SELECT status, message FROM jobs WHERE id=?", (jid,)).fetchone()
    assert msg["status"] == "done" and "learned the qwen35 recipe" in msg["message"]
    rec = registry.recipe(conn, "qwen35")
    assert rec["renderer"] == "qwen3.5" and rec["template"] == "" and rec["params"] == {"temperature": 1}
