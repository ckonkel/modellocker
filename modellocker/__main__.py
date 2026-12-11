import argparse
import logging
import os
import sys

import uvicorn

from .config import Settings
from .web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
# Plain HTTP downloads resume a half-finished file after a pause or restart; Xet transfers start the file over.
# Set HF_HUB_DISABLE_XET=0 to use Xet anyway (it can be faster on fast links).
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
if len(sys.argv) > 1 and sys.argv[1] == "hash-password":
    import getpass
    from .auth import hash_password
    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Again: ") or len(pw) < 8:
        sys.exit("passwords differ or are shorter than 8 characters")
    print(hash_password(pw))
    print("Put this in MODELLOCKER_PASSWORD_HASH (in modellocker.env, wrap it in single quotes; in a compose file, write every $ as $$).", file=sys.stderr)
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "demo":
    from . import demo
    sys.exit(demo.main(sys.argv[2:]))
if len(sys.argv) > 1 and sys.argv[1] in ("rebuild", "snapshot"):
    from . import recovery
    sys.exit(recovery.main(sys.argv[1:]))
if len(sys.argv) > 1 and sys.argv[1] == "keys":
    from . import agent, db
    ap = argparse.ArgumentParser(prog="python -m modellocker keys", description="API keys for agents (MCP, /api)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("name")
    c.add_argument("--scopes", default="read", help="comma list of read, queue, mutate")
    sub.add_parser("list")
    rv = sub.add_parser("revoke")
    rv.add_argument("name_or_prefix")
    a = ap.parse_args(sys.argv[2:])
    conn = db.connect(Settings.from_env().db_path)
    if a.cmd == "create":
        key = agent.create_key(conn, a.name, [s.strip() for s in a.scopes.split(",") if s.strip()])
        print(key)
        print("Shown once. Use it as: Authorization: Bearer <key>", file=sys.stderr)
    elif a.cmd == "list":
        for r in conn.execute("SELECT * FROM api_keys ORDER BY id"):
            print(f"{r['prefix']}...  {r['name']:<20} {r['scopes']:<20} created {r['created_at']}  "
                  f"last used {r['last_used'] or 'never'}{'  REVOKED' if r['revoked_at'] else ''}")
    else:
        print(f"revoked {agent.revoke_key(conn, a.name_or_prefix)} key(s)")
    sys.exit(0)

if len(sys.argv) > 1 and sys.argv[1] == "source-key":
    from . import db, sourcekeys
    ap = argparse.ArgumentParser(prog="python -m modellocker source-key",
                                 description="Tokens for model sources. The token is read from standard input, never "
                                             "from the command line, so it stays out of shell history.")
    ap.add_argument("action", choices=["set", "remove", "list"])
    ap.add_argument("source", nargs="?", choices=list(sourcekeys.SOURCES))
    a = ap.parse_args(sys.argv[2:])
    settings = Settings.from_env()
    conn = db.connect(settings.db_path)
    sourcekeys.apply(conn, settings)
    if a.action == "list":
        for s in sourcekeys.status(conn, settings):
            print(f"{s['name']:<12} {'set' if s['configured'] else 'not set':<8} {s['from'] or ''}")
    elif not a.source:
        sys.exit("which source? " + ", ".join(sourcekeys.SOURCES))
    else:
        token = "" if a.action == "remove" else sys.stdin.readline().strip()
        if a.action == "set" and not token:
            sys.exit("no token on standard input, e.g.: printf %s \"$HF_TOKEN\" | ... source-key set huggingface")
        sourcekeys.save(conn, settings, a.source, token)
        print(f"{a.source} token {'removed' if a.action == 'remove' else 'saved'}")
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "status":
    import json
    from fastapi.testclient import TestClient
    print(json.dumps(TestClient(create_app(Settings.from_env(), start_worker=False)).get("/api/status").json(), indent=1))
    sys.exit(0)

try:
    app = create_app(Settings.from_env())
except PermissionError as exc:
    sys.exit(f"ModelLocker can't write to {exc.filename}. Mount a folder there that user {os.getuid() if hasattr(os, 'getuid') else '?'} "
             f"can write to (compose sets the user from PUID/PGID; chown the folder to match). See docs/install.md.")
uvicorn.run(app, host=os.environ.get("MODELLOCKER_LISTEN_HOST", "0.0.0.0"),
            port=int(os.environ.get("MODELLOCKER_LISTEN_PORT", "8080")),
            proxy_headers=True,
            # X-Forwarded-For is believed only from these: a proxy on this host or in Docker by default.
            # Trusting everyone would let anyone reaching the port fake their IP and dodge the sign-in limit.
            forwarded_allow_ips=os.environ.get("MODELLOCKER_TRUSTED_PROXIES", "127.0.0.1,::1,172.16.0.0/12"))
