"""Smoke tests for `python -m modellocker`: each command runs in a real subprocess, as the container would."""
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest


@pytest.fixture
def env(tmp_path):
    e = dict(os.environ, MODELLOCKER_ROOT=str(tmp_path / "library"), MODELLOCKER_DB=str(tmp_path / "data" / "r.sqlite3"),
             MODELLOCKER_WORKERS="0", HF_HUB_OFFLINE="1")
    (tmp_path / "library").mkdir()
    (tmp_path / "data").mkdir()
    return e


def ml(env, *args, input=None):
    return subprocess.run([sys.executable, "-m", "modellocker", *args], env=env, capture_output=True, text=True,
                          input=input, timeout=60)


def test_demo_needs_yes_then_fills(env):
    assert ml(env, "demo").returncode == 1
    r = ml(env, "demo", "--yes")
    assert r.returncode == 0, r.stderr


def test_keys_create_list_revoke(env):
    ml(env, "demo", "--yes")                      # creates the schema
    r = ml(env, "keys", "create", "ci-bot", "--scopes", "read,queue")
    assert r.returncode == 0, r.stderr
    key = r.stdout.strip()
    assert len(key) > 20 and "Shown once" in r.stderr
    listed = ml(env, "keys", "list").stdout
    assert "ci-bot" in listed and key not in listed  # only the prefix is ever shown again
    assert "revoked 1 key(s)" in ml(env, "keys", "revoke", "ci-bot").stdout
    assert "REVOKED" in ml(env, "keys", "list").stdout


def test_snapshot_and_rebuild(env, tmp_path):
    ml(env, "demo", "--yes")
    r = ml(env, "snapshot")
    assert r.returncode == 0, r.stderr
    assert list((tmp_path / "library" / "registry-backups").iterdir())
    r = ml(env, "rebuild", "--dry-run")
    assert r.returncode == 0, r.stderr
    assert ml(env, "rebuild", "--bogus").returncode == 2


def test_server_starts_and_answers_healthz(env):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(env, MODELLOCKER_LISTEN_HOST="127.0.0.1", MODELLOCKER_LISTEN_PORT=str(port))
    p = subprocess.Popen([sys.executable, "-m", "modellocker"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).read().decode()
                break
            except OSError:
                if p.poll() is not None:
                    pytest.fail(p.stdout.read().decode())
                time.sleep(0.2)
        else:
            pytest.fail("server did not answer /healthz")
        assert "ok" in body.lower()
    finally:
        p.terminate()
        p.wait(10)
