"""Background worker: runs queued jobs one at a time, and the weekly upstream check."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import db, fetch, ollama, watch
from .config import Settings

log = logging.getLogger("ai_library.worker")


# Jobs that move files around the LAN run in their own lane, so they never wait behind a long download.
PUSH_KINDS = ("ollama-push",)


def claim_next(conn, push_lane: bool | None = None) -> Any:
    """Oldest queued job. push_lane=True: only push jobs; False: everything else; None: any."""
    where = "" if push_lane is None else (" AND kind IN (%s)" if push_lane else " AND kind NOT IN (%s)") %         ",".join("?" * len(PUSH_KINDS))
    args = () if push_lane is None else PUSH_KINDS
    row = conn.execute(f"SELECT * FROM jobs WHERE status='queued'{where} ORDER BY id LIMIT 1", args).fetchone()
    if row is None:
        return None
    cur = conn.execute("UPDATE jobs SET status='running', updated_at=? WHERE id=? AND status='queued'",
                       (db.now(), row["id"]))
    if cur.rowcount != 1:
        return None
    return conn.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()


def run_job(settings: Settings, conn, job, api: Any, download: Callable, http: Any) -> None:
    model = conn.execute("SELECT * FROM models WHERE id=?", (job["model_id"],)).fetchone() if job["model_id"] else None
    try:
        if job["kind"] == "download":
            conn.execute("UPDATE models SET status='downloading' WHERE id=? AND status IN ('approved','discovered')",
                         (model["id"],))
            model = conn.execute("SELECT * FROM models WHERE id=?", (model["id"],)).fetchone()
            if model["source"] == "hf":
                msg = fetch.run_hf(settings, conn, job, model, api, download)
            else:
                msg = fetch.run_civitai(settings, conn, job, model, http)
        elif job["kind"] == "verify":
            msg = fetch.verify_revision(settings, conn, job["revision_id"])
        elif job["kind"] == "ollama-push":
            msg = run_ollama_push(settings, conn, job, http)
        else:
            raise fetch.FetchError(f"unknown job kind {job['kind']}")
        conn.execute("UPDATE jobs SET status='done', message=?, updated_at=? WHERE id=?", (msg, db.now(), job["id"]))
    except Exception as exc:  # keep staging so a retry resumes
        log.exception("job %s failed", job["id"])
        conn.execute("UPDATE jobs SET status='failed', message=?, updated_at=? WHERE id=?",
                     (f"{exc.__class__.__name__}: {exc}"[:2000], db.now(), job["id"]))
        if model is not None:
            conn.execute("UPDATE models SET status='approved' WHERE id=? AND status='downloading' "
                         "AND NOT EXISTS (SELECT 1 FROM revisions WHERE model_id=? AND status!='deleted')",
                         (model["id"], model["id"]))
            conn.execute("UPDATE models SET status='active' WHERE id=? AND status='downloading'", (model["id"],))
    db.write_manifest(conn, settings.root)


def run_ollama_push(settings: Settings, conn, job, http: Any) -> str:
    p = json.loads(job["params"] or "{}")
    url = settings.ollama_targets.get(p.get("target", ""))
    if not url:
        raise fetch.FetchError(f"Ollama target {p.get('target')!r} is not configured (AI_LIBRARY_OLLAMA)")
    rev = conn.execute("SELECT * FROM revisions WHERE id=? AND status='present'", (job["revision_id"],)).fetchone()
    if rev is None:
        raise fetch.FetchError("revision is not present")
    base = settings.root / rev["path"]
    files = []
    for rel in p.get("files", []):
        f = conn.execute("SELECT * FROM files WHERE revision_id=? AND relpath=?", (rev["id"], rel)).fetchone()
        if f is None:
            raise fetch.FetchError(f"{rel} is not part of this revision")
        files.append((rel.rsplit("/", 1)[-1], base / rel, f["sha256"]))
    last = [-1]

    def progress(text: str) -> None:
        pct = text.rsplit(" ", 1)[-1]
        if pct != last[0] and (not pct.endswith("%") or int(pct[:-1]) % 5 == 0):
            last[0] = pct
            conn.execute("UPDATE jobs SET message=?, updated_at=? WHERE id=?", (text, db.now(), job["id"]))
    msg = ollama.push(http, url, p["name"], files, progress)
    try:   # remember what this Ollama chose (renderer, parser, stop tokens) so registry pulls can match it
        from . import registry
        client = ollama._Client(http)
        client.request("GET", f"{url}/api/version", timeout=10)
        main = files[0]
        arch = registry.learn(conn, client, url, p["name"], main[1], main[2])
        if arch:
            msg += f"; learned the {arch} recipe"
    except Exception:
        log.exception("could not learn the Ollama recipe")
    db.event(conn, "ollama", f"{p['name']} -> {p['target']}", rev["model_id"])
    return msg


def watch_due(conn, hours: int) -> bool:
    last = db.kv_get(conn, "last_watch")
    if not last:
        return True
    return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= timedelta(hours=hours)


class Worker(threading.Thread):
    def __init__(self, settings: Settings, api_factory: Callable, download: Callable, http_factory: Callable,
                 notify: Callable[[str], None] | None = None, push_lane: bool = False):
        super().__init__(daemon=True, name="ai-library-push" if push_lane else "ai-library-worker")
        self.push_lane = push_lane
        self.settings = settings
        self.api_factory = api_factory
        self.download = download
        self.http_factory = http_factory
        self.notify = notify
        self.stop_event = threading.Event()
        self.watch_now = threading.Event()

    def run(self) -> None:
        conn = db.connect(self.settings.db_path)
        kinds = ",".join("?" * len(PUSH_KINDS))
        conn.execute(f"UPDATE jobs SET status='queued', updated_at=? WHERE status='running' AND kind "
                     f"{'IN' if self.push_lane else 'NOT IN'} ({kinds})", (db.now(), *PUSH_KINDS))
        api = None if self.push_lane else self.api_factory()
        http = self.http_factory()
        while not self.stop_event.is_set():
            try:
                job = claim_next(conn, self.push_lane)
                if job is not None:
                    run_job(self.settings, conn, job, api, self.download, http)
                    continue
                if self.push_lane:
                    pass
                elif self.watch_now.is_set() or watch_due(conn, self.settings.watch_interval_hours):
                    self.watch_now.clear()
                    report = watch.run_all(self.settings, conn, api, http)
                    db.write_manifest(conn, self.settings.root)
                    text = watch.notify_text(report["summary"])
                    if text and self.notify:
                        self.notify(text)
            except Exception:
                log.exception("worker loop error")
                time.sleep(30)
            self.stop_event.wait(3)
