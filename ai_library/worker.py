"""Background worker: runs queued jobs one at a time, and the weekly upstream check."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import db, fetch, watch
from .config import Settings

log = logging.getLogger("ai_library.worker")


def claim_next(conn) -> Any:
    row = conn.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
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


def watch_due(conn, hours: int) -> bool:
    last = db.kv_get(conn, "last_watch")
    if not last:
        return True
    return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= timedelta(hours=hours)


class Worker(threading.Thread):
    def __init__(self, settings: Settings, api_factory: Callable, download: Callable, http_factory: Callable,
                 notify: Callable[[str], None] | None = None):
        super().__init__(daemon=True, name="ai-library-worker")
        self.settings = settings
        self.api_factory = api_factory
        self.download = download
        self.http_factory = http_factory
        self.notify = notify
        self.stop_event = threading.Event()
        self.watch_now = threading.Event()

    def run(self) -> None:
        conn = db.connect(self.settings.db_path)
        conn.execute("UPDATE jobs SET status='queued', updated_at=? WHERE status='running'", (db.now(),))
        api = self.api_factory()
        http = self.http_factory()
        while not self.stop_event.is_set():
            try:
                job = claim_next(conn)
                if job is not None:
                    run_job(self.settings, conn, job, api, self.download, http)
                    continue
                if self.watch_now.is_set() or watch_due(conn, self.settings.watch_interval_hours):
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
