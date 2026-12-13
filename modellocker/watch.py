"""Weekly upstream check: new revisions, removed or gated repos, license changes, new releases
from watched authors. It never deletes anything, and it downloads only for models set to update automatically."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from huggingface_hub import errors as hf_errors

from . import db
from .config import Settings
from datetime import datetime, timedelta, timezone

from .fetch import _card_license, CIVITAI_API
from . import providers


def check_hf_model(settings: Settings, conn: sqlite3.Connection, m: sqlite3.Row, api: Any) -> str:
    latest = conn.execute("SELECT revision FROM revisions WHERE model_id=? AND status!='deleted' "
                          "ORDER BY downloaded_at DESC LIMIT 1", (m["id"],)).fetchone()
    try:
        info = api.model_info(m["repo_id"], token=settings.hf_token)
    except hf_errors.GatedRepoError:
        state = "gated"
    except hf_errors.DisabledRepoError:
        state = "disabled"
    except hf_errors.RepositoryNotFoundError:
        state = "removed"
    except Exception as exc:  # network etc.
        conn.execute("UPDATE models SET upstream_state='check-failed', last_checked=? WHERE id=?", (db.now(), m["id"]))
        return f"check failed: {exc.__class__.__name__}"
    else:
        lic = _card_license(getattr(info, "card_data", None))
        if m["upstream_license"] and lic and lic != m["upstream_license"]:
            db.event(conn, "license-change", f"{m['key']}: {m['upstream_license']} -> {lic} "
                     "(archived revisions keep their saved license files)", m["id"])
        state = "ok" if latest and latest["revision"] == info.sha else ("update-available" if latest else "not-downloaded")
        if state == "update-available" and m["upstream_sha"] != info.sha:
            db.event(conn, "new-revision", f"{m['key']}: {latest['revision'][:12]} -> {info.sha[:12]}", m["id"])
        conn.execute("UPDATE models SET upstream_state=?, upstream_sha=?, upstream_license=?, last_checked=? WHERE id=?",
                     (state, info.sha, lic or m["upstream_license"], db.now(), m["id"]))
        return state
    if m["upstream_state"] != state:
        db.event(conn, f"upstream-{state}", f"{m['key']} is now {state} upstream; local copies are kept", m["id"])
    conn.execute("UPDATE models SET upstream_state=?, last_checked=? WHERE id=?", (state, db.now(), m["id"]))
    return state


def check_civitai_model(conn: sqlite3.Connection, m: sqlite3.Row, http: Any) -> str:
    try:
        r = http.get(f"{CIVITAI_API}/models/{m['repo_id']}", timeout=30)
        if r.status_code == 404:
            state = "removed"
        else:
            r.raise_for_status()
            meta = r.json()
            newest = str((meta.get("modelVersions") or [{}])[0].get("id", ""))
            have = {row["revision"] for row in conn.execute(
                "SELECT revision FROM revisions WHERE model_id=? AND status!='deleted'", (m["id"],))}
            state = "ok" if f"v{newest}" in have else "update-available"
            if state == "update-available" and m["upstream_sha"] != f"v{newest}":
                db.event(conn, "new-revision", f"{m['key']}: new version v{newest}", m["id"])
            conn.execute("UPDATE models SET upstream_sha=? WHERE id=?", (f"v{newest}", m["id"]))
    except Exception as exc:
        conn.execute("UPDATE models SET upstream_state='check-failed', last_checked=? WHERE id=?", (db.now(), m["id"]))
        return f"check failed: {exc.__class__.__name__}"
    if state == "removed" and m["upstream_state"] != "removed":
        db.event(conn, "upstream-removed", f"{m['key']} was removed from Civitai; local copies are kept", m["id"])
    conn.execute("UPDATE models SET upstream_state=?, last_checked=? WHERE id=?", (state, db.now(), m["id"]))
    return state


def check_other(conn: sqlite3.Connection, m: sqlite3.Row, http: Any) -> str:
    try:
        state = providers.CHECKERS[m["source"]](conn, m, http)
    except Exception as exc:  # noqa: BLE001 - network etc.
        conn.execute("UPDATE models SET upstream_state='check-failed', last_checked=? WHERE id=?", (db.now(), m["id"]))
        return f"check failed: {exc.__class__.__name__}"
    if state == "removed" and m["upstream_state"] != "removed":
        db.event(conn, "upstream-removed", f"{m['key']} is gone upstream; local copies are kept", m["id"])
    conn.execute("UPDATE models SET upstream_state=?, last_checked=? WHERE id=?", (state, db.now(), m["id"]))
    return state


def _guess(info) -> str:
    from .explore import guess_category
    tags = list(getattr(info, "tags", None) or [])
    if "gguf" in info.id.lower():
        tags.append("gguf")
    return guess_category(info.id, getattr(info, "pipeline_tag", None), tags)


def discover(settings: Settings, conn: sqlite3.Connection, api: Any, per_author: int = 15, max_age_days: int = 45) -> list[str]:
    """Recent repos from watched authors become 'discovered' entries. Nothing is downloaded."""
    found = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    for author in settings.watch_authors:
        try:
            listing = list(api.list_models(author=author, sort="created_at", limit=per_author, token=settings.hf_token))
        except Exception:
            continue
        for info in listing:
            key = f"hf:{info.id}"
            if conn.execute("SELECT 1 FROM models WHERE key=?", (key,)).fetchone():
                continue
            if db.kv_get(conn, f"dismissed:{key}"):
                continue
            created = getattr(info, "created_at", None)
            if created is not None and created < cutoff:
                continue
            conn.execute(
                "INSERT INTO models(key, source, repo_id, name, category, publisher, status, track, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (key, "hf", info.id, info.id.split("/")[-1], _guess(info), author, "discovered", 0, db.now()))
            db.event(conn, "discovered", f"{info.id} (new from {author})")
            found.append(info.id)
    return found


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{max(n, 0) / 1e6:.0f} MB"


AUTO_SOURCES = ("hf", "civitai", "modelscope")    # where a new upstream revision has a name to download exactly
MAX_AUTO_TRIES = 3


def hold_key(model_id: int) -> str:
    return f"auto-update-hold:{model_id}"


def auto_update(settings: Settings, conn: sqlite3.Connection, api: Any, http: Any,
                license_changed: dict[int, str] | None = None) -> dict[str, list[str]]:
    """Queue downloads for models set to download new versions automatically.

    * Only Hugging Face, Civitai and ModelScope, and only models with a copy already archived.
    * A license change upstream (seen on Hugging Face) holds the model until someone downloads an update by hand or
      saves its New versions choice again.
    * A download that would pass the size limit is held, and tried again at the next check.
    * A failed download is retried at the next check, up to MAX_AUTO_TRIES times per upstream revision.
    """
    from . import review
    from .fetch import library_used
    out: dict[str, list[str]] = {"auto-update-queued": [], "auto-update-held": [], "auto-update-skipped": []}
    for mid, change in (license_changed or {}).items():
        m = conn.execute("SELECT * FROM models WHERE id=? AND auto_update=1 AND track=1", (mid,)).fetchone()
        if m and not db.kv_get(conn, hold_key(mid)):
            db.kv_set(conn, hold_key(mid), change)
            db.event(conn, "auto-update-skipped", f"{m['key']}: license changed ({change}). Nothing downloads "
                     "automatically until you review it and download an update yourself.", mid)
            out["auto-update-skipped"].append(m["key"])
    marks = ",".join("?" * len(AUTO_SOURCES))
    for m in conn.execute(f"SELECT * FROM models m WHERE auto_update=1 AND track=1 AND status!='discovered' "
                          f"AND upstream_state='update-available' AND source IN ({marks}) AND EXISTS "
                          "(SELECT 1 FROM revisions r WHERE r.model_id=m.id AND r.status='present')",
                          AUTO_SOURCES).fetchall():
        if db.kv_get(conn, hold_key(m["id"])):
            continue
        upstream = m["upstream_sha"] or ""
        if not upstream or conn.execute(
                "SELECT 1 FROM jobs WHERE model_id=? AND kind='download' AND status IN ('queued','running','paused')",
                (m["id"],)).fetchone():
            continue
        tries_key = f"auto-update-tries:{m['id']}:{upstream}"
        tries = int(db.kv_get(conn, tries_key) or 0)
        if tries >= MAX_AUTO_TRIES:
            continue
        need = None
        if m["source"] in ("hf", "civitai"):
            try:
                need = review.diff(settings, conn, m, api, http, upstream)["download"]
            except Exception:  # noqa: BLE001 - the download itself checks the size limit again
                need = None
        if need is not None and library_used(conn) + need > settings.cap_bytes:
            held = f"auto-update-held:{m['id']}:{upstream}"
            if not db.kv_get(conn, held):                                # say it once per revision
                db.kv_set(conn, held, db.now())
                db.event(conn, "auto-update-held", f"{m['key']}: {_gb(need)} would pass the "
                         f"{settings.cap_bytes / 1e9:.0f} GB archive size limit. Nothing downloaded; it's tried "
                         "again at the next check.", m["id"])
                out["auto-update-held"].append(m["key"])
            continue
        have = conn.execute("SELECT id, revision FROM revisions WHERE model_id=? AND status='present' "
                            "ORDER BY downloaded_at DESC, id DESC LIMIT 1", (m["id"],)).fetchone()
        last = conn.execute("SELECT COALESCE(MAX(id), 0) FROM revisions").fetchone()[0]
        db.kv_set(conn, tries_key, str(tries + 1))
        conn.execute("INSERT INTO jobs(kind, model_id, requested_revision, params, created_at, updated_at) "
                     "VALUES ('download',?,?,?,?,?)",
                     (m["id"], upstream, json.dumps({"auto": True, "after_revision": last}), db.now(), db.now()))
        db.event(conn, "auto-update-queued", f"{m['key']}: {have['revision'][:12]} -> {upstream[:12]}"
                 + (f", {_gb(need)} to download" if need is not None else ""), m["id"])
        out["auto-update-queued"].append(m["key"])
    return out


def run_all(settings: Settings, conn: sqlite3.Connection, api: Any, http: Any) -> dict:
    summary: dict[str, list[str]] = {}
    before = {r["id"]: r["upstream_license"] for r in conn.execute("SELECT id, upstream_license FROM models")}
    for m in conn.execute("SELECT * FROM models WHERE track=1 AND status!='discovered'").fetchall():
        if m["source"] == "hf":
            state = check_hf_model(settings, conn, m, api)
        elif m["source"] == "civitai":
            state = check_civitai_model(conn, m, http)
        elif m["source"] in providers.CHECKERS:
            state = check_other(conn, m, http)
        else:
            continue                                   # imported files have no upstream to check
        summary.setdefault(state, []).append(m["key"])
    changed = {r["id"]: f"{before[r['id']]} -> {r['upstream_license']}" for r in conn.execute(
               "SELECT id, upstream_license FROM models")
               if before.get(r["id"]) and r["upstream_license"] and r["upstream_license"] != before[r["id"]]}
    summary.update({k: v for k, v in auto_update(settings, conn, api, http, changed).items() if v})
    summary["discovered"] = discover(settings, conn, api)
    report = {"at": db.now(), "summary": summary}
    out = settings.root / "reports" / f"watch-{report['at'][:10]}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    db.kv_set(conn, "last_watch", report["at"])
    db.kv_set(conn, "last_watch_summary", json.dumps(summary))
    return report


def notify_text(summary: dict) -> str | None:
    interesting = {k: v for k, v in summary.items() if k not in ("ok", "not-downloaded") and v}
    if not interesting:
        return None
    lines = ["ModelLocker weekly check:"]
    for state, keys in interesting.items():
        lines.append(f"- {state}: {', '.join(k.removeprefix('hf:') for k in keys[:12])}"
                     + (f" (+{len(keys) - 12} more)" if len(keys) > 12 else ""))
    return "\n".join(lines)
