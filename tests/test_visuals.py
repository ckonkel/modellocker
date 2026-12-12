"""Publisher logos, category look, spec chips, verified seal."""
import json

import pytest
from fastapi.testclient import TestClient

from modellocker import db, visuals
from modellocker.config import Settings
from modellocker.web import create_app

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 200


class Resp:
    def __init__(self, status=200, body=b"", ctype="application/json"):
        self.status_code, self.content, self.headers = status, body, {"content-type": ctype}
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)
        return self


class Http:
    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def get(self, url, **kw):
        self.seen.append(url)
        r = self.routes.get(url)
        if r is None:
            return Resp(404, b"{}")
        if isinstance(r, (dict, list)):
            return Resp(200, json.dumps(r).encode())
        return r


@pytest.fixture
def env(tmp_path):
    s = Settings(root=tmp_path / "lib", db_path=tmp_path / "data" / "r.sqlite3", cap_bytes=10**12)
    app = create_app(s, start_worker=False, api_factory=lambda: None, download=None, http_factory=lambda: None)
    c = TestClient(app, base_url="http://lib.test")
    conn = db.connect(s.db_path)
    visuals.ensure(conn)
    return s, conn, c


def model(conn, repo, category="llm/general", source="hf", name=None, **kw):
    cols = {"key": f"{source}:{repo}", "source": source, "repo_id": repo, "name": name or repo.split("/")[-1],
            "category": category, "status": "active", "created_at": db.now(), **kw}
    mid = conn.execute(f"INSERT INTO models({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                       list(cols.values())).lastrowid
    return conn.execute("SELECT * FROM models WHERE id=?", (mid,)).fetchone()


def test_kind_and_initials():
    assert visuals.kind("llm/coding")["label"] == "Language" and visuals.kind("llm/coding")["sub"] == "coding"
    assert visuals.kind("image/vae")["icon"] == "image"
    assert visuals.kind("weird")["key"] == "other"
    assert visuals.initials("black-forest-labs") == "BF" and visuals.initials("Qwen") == "Q"
    assert visuals.tile_color("Qwen") == visuals.tile_color("qwen")


def test_specs_from_names_and_files(env):
    s, conn, c = env
    m = model(conn, "unsloth/Qwen3-30B-A3B-GGUF")
    rid = conn.execute("INSERT INTO revisions(model_id, revision, path, size, downloaded_at) VALUES (?,?,?,?,?)",
                       (m["id"], "a" * 40, "models/x", 10, db.now())).lastrowid
    conn.execute("INSERT INTO files(revision_id, relpath, size, sha256) VALUES (?,?,?,?)",
                 (rid, "Qwen3-30B-A3B-Q4_K_M.gguf", 10, "0" * 64))
    assert visuals.specs(conn, m) == ["30B", "3B active", "Q4_K_M", "GGUF"]
    m2 = model(conn, "org/thing", params="7B", context_len="32K", quant="AWQ")
    assert visuals.specs(conn, m2) == ["7B", "AWQ", "32K context"]


def test_logo_falls_back_to_user_and_ignores_gravatar(env):
    s, conn, c = env
    m = model(conn, "someone/model")
    model(conn, "noface/model")
    http = Http({
        "https://huggingface.co/api/users/someone/avatar": {"avatarUrl": "https://cdn.example/a.png"},
        "https://cdn.example/a.png": Resp(200, PNG, "image/png"),
        "https://huggingface.co/api/organizations/noface/avatar": {"avatarUrl": "https://www.gravatar.com/avatar/x?d=retro"},
    })
    assert visuals.run_one(s, conn, http) == "logo:hf:someone"
    assert visuals.run_one(s, conn, http) == "logo:hf:noface"
    lg = visuals.logo(conn, m)
    assert lg["url"] == "/visual/logo:hf:someone"
    assert c.get(lg["url"]).content == PNG
    assert visuals.logo(conn, model(conn, "noface/other"))["url"] == ""      # lettered tile instead
    assert visuals.run_one(s, conn, http) is None                          # nothing left, never asked twice
    html = c.get("/").text
    assert 'src="/visual/logo:hf:someone"' in html and 'class="mono"' in html and ">N<" in html


def test_visual_route_refuses_paths_outside_assets(env):
    s, conn, c = env
    (s.root / "secret.txt").write_text("x")
    conn.execute("INSERT INTO visuals(key, file, status, fetched_at) VALUES ('logo:hf:evil', '../secret.txt', 'ok', ?)",
                 (db.now(),))
    assert c.get("/visual/logo:hf:evil").status_code == 404
    assert c.get("/visual/nothing").status_code == 404


def test_errors_are_recorded_and_retried_later(env):
    s, conn, c = env
    model(conn, "flaky/model")

    class Boom:
        def get(self, url, **kw):
            raise OSError("offline")
    assert visuals.run_one(s, conn, Boom()) == "logo:hf:flaky"
    assert conn.execute("SELECT status FROM visuals").fetchone()[0] == "error"
    assert visuals.next_job(conn) is None                                 # not again until a week has passed
    conn.execute("UPDATE visuals SET fetched_at='2000-01-01T00:00:00+00:00'")
    assert visuals.next_job(conn)[0] == "logo:hf:flaky"


def test_seal_on_cards(env):
    s, conn, c = env
    m = model(conn, "org/sealed")
    conn.execute("INSERT INTO revisions(model_id, revision, path, size, downloaded_at, last_verified) VALUES (?,?,?,?,?,?)",
                 (m["id"], "b" * 40, "models/y", 1, db.now(), db.now()))
    assert "verified today" in c.get("/?view=cards").text
    assert "Every file matched its SHA-256 today" in c.get("/?view=rows").text     # the table: icon and age only
    conn.execute("UPDATE revisions SET status='corrupt'")
    assert "damaged" in c.get("/?view=cards").text and "damaged" in c.get("/?view=rows").text
