"""Is there a newer ModelLocker? A daily look at the GitHub releases, nothing else.

ModelLocker never updates itself: replacing a running container needs the Docker socket, which it doesn't have
and shouldn't. It tells you, and the upgrade is one command (docs/upgrading.md), or Watchtower if you use it.
Turn the check off with MODELLOCKER_UPDATE_CHECK=0.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from . import __version__, db

log = logging.getLogger(__name__)

RELEASES = "https://api.github.com/repos/spoisseroux/modellocker/releases/latest"
UPGRADE = "cd ~/modellocker && docker compose pull && docker compose up -d"


def parse(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (v or "").split("-")[0].split("+")[0])
    return tuple(int(n) for n in nums[:3]) or (0,)


def newer(latest: str, current: str = __version__) -> bool:
    return bool(latest) and parse(latest) > parse(current)


def due(conn, hours: int = 24) -> bool:
    last = db.kv_get(conn, "update_checked_at")
    if not last:
        return True
    return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= timedelta(hours=hours)


def check(conn, http, url: str = RELEASES) -> dict:
    """Fetch the latest release and remember it. Failures are remembered too, and tried again tomorrow."""
    db.kv_set(conn, "update_checked_at", db.now())
    try:
        r = http.get(url, headers={"Accept": "application/vnd.github+json"}, timeout=15)
        if r.status_code == 404:          # no release yet, or the repository is private
            info = {"latest": "", "error": ""}
        else:
            r.raise_for_status()
            d = r.json()
            info = {"latest": (d.get("tag_name") or "").lstrip("v"), "url": d.get("html_url", ""),
                    "published": d.get("published_at", ""), "notes": (d.get("body") or "")[:4000], "error": ""}
    except Exception as exc:  # noqa: BLE001 - a failed check is reported, never fatal
        log.info("update check failed: %s", exc)
        old = json.loads(db.kv_get(conn, "update_latest") or "{}")
        info = {**old, "error": str(exc)[:200]}
    prev = json.loads(db.kv_get(conn, "update_latest") or "{}").get("latest", "")
    db.kv_set(conn, "update_latest", json.dumps(info))
    if newer(info.get("latest", "")) and info.get("latest") != prev:
        db.event(conn, "modellocker-update", f"ModelLocker {info['latest']} is out (you have {__version__})")
    return status(conn)


def status(conn, enabled: bool = True) -> dict:
    info = json.loads(db.kv_get(conn, "update_latest") or "{}")
    latest = info.get("latest", "")
    return {"current": __version__, "latest": latest or None, "update_available": newer(latest),
            "release_url": info.get("url") or None, "notes": info.get("notes") or None,
            "checked_at": db.kv_get(conn, "update_checked_at"), "check_enabled": enabled,
            "error": info.get("error") or None, "upgrade_command": UPGRADE,
            "upgrade_docs": "https://github.com/spoisseroux/modellocker/blob/main/docs/upgrading.md"}
