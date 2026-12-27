"""Retention. Only suggests; deleting needs an explicit confirmation from the UI."""
from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3

from . import db, serve
from .config import Settings
from .fetch import (FetchError, is_weight, link_or_copy, make_readonly, make_writable, move_tree,
                    parse_patterns, staging_dir)

PROTECTED_UPSTREAM = ("removed", "gated", "disabled")


def candidates(conn: sqlite3.Connection, keep: int) -> list[dict]:
    """Revisions older than the newest `keep` of each model that are not pinned, not aliased,
    and whose model still exists upstream (a vanished model's copies are never suggested)."""
    out = []
    aliased = {r[0] for r in conn.execute("SELECT revision_id FROM aliases")}
    for m in conn.execute("SELECT * FROM models"):
        if m["upstream_state"] in PROTECTED_UPSTREAM or m["priority"] == "critical":
            continue
        revs = conn.execute("SELECT * FROM revisions WHERE model_id=? AND status!='deleted' "
                            "ORDER BY downloaded_at DESC, id DESC", (m["id"],)).fetchall()
        for r in revs[keep:]:
            if r["pinned"] or r["id"] in aliased:
                continue
            out.append({"revision_id": r["id"], "model": m["key"], "revision": r["revision"],
                        "size": r["size"], "downloaded_at": r["downloaded_at"]})
    return out


def usage(conn: sqlite3.Connection, settings: Settings) -> dict:
    used = conn.execute("SELECT COALESCE(SUM(size),0) FROM revisions WHERE status!='deleted'").fetchone()[0]
    by_cat = conn.execute(
        "SELECT m.category, COALESCE(SUM(r.size),0) AS size FROM revisions r JOIN models m ON m.id=r.model_id "
        "WHERE r.status!='deleted' GROUP BY m.category ORDER BY size DESC").fetchall()
    return {"used": used, "cap": settings.cap_bytes, "by_category": [dict(r) for r in by_cat]}


def delete_revision(settings: Settings, conn: sqlite3.Connection, revision_id: int, confirm: str) -> str:
    rev = conn.execute("SELECT r.*, m.key, m.upstream_state FROM revisions r JOIN models m ON m.id=r.model_id "
                       "WHERE r.id=?", (revision_id,)).fetchone()
    if rev is None or rev["status"] == "deleted":
        raise FetchError("revision not found")
    if confirm != rev["revision"]:
        raise FetchError("confirmation text does not match the revision id")
    if rev["upstream_state"] in PROTECTED_UPSTREAM:
        raise FetchError("this model is gone upstream; its local copies are not deletable here")
    if rev["pinned"] or conn.execute("SELECT 1 FROM aliases WHERE revision_id=?", (revision_id,)).fetchone():
        raise FetchError("revision is pinned or used by an alias")
    path = settings.rev_dir(rev).resolve()
    if settings.loc_root(rev["location"]).resolve() not in path.parents:
        raise FetchError("revision path escapes the library root")
    if path.exists():
        make_writable(path)
        shutil.rmtree(path)
    conn.execute("UPDATE revisions SET status='deleted' WHERE id=?", (revision_id,))
    db.event(conn, "deleted", f"{rev['key']}@{rev['revision']} ({rev['size'] / 1e9:.2f} GB freed)", rev["model_id"])
    return "deleted"


def delete_model(settings: Settings, conn: sqlite3.Connection, model_id: int) -> dict:
    """Remove a model and every copy of it: its folders, revisions and registry rows. Refuses while an alias points at
    it (tools pulling the alias would break) or a job for it is queued or running. Returns what was freed."""
    m = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
    if m is None:
        raise FetchError("model not found")
    names = [r[0] for r in conn.execute(
        "SELECT a.name || CASE WHEN a.profile='default' THEN '' ELSE '@' || a.profile END FROM aliases a "
        "JOIN revisions r ON r.id=a.revision_id WHERE r.model_id=? ORDER BY a.name", (model_id,))]
    if names:
        raise FetchError(f"aliases still point at it ({', '.join(names)}): remove or move them on Aliases first")
    if m["upstream_state"] in PROTECTED_UPSTREAM:
        raise FetchError("it is gone upstream, so this may be the last copy anywhere: it can't be deleted here")
    if conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND pinned=1 AND status!='deleted'", (model_id,)).fetchone():
        raise FetchError("a revision of it is pinned: unpin it first")
    if conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status IN ('queued','running')", (model_id,)).fetchone():
        raise FetchError("a job for it is queued or running: cancel it on Activity first")
    revs = conn.execute("SELECT * FROM revisions WHERE model_id=?", (model_id,)).fetchall()
    freed = 0
    for rev in revs:
        if rev["status"] == "deleted":
            continue
        path = settings.rev_dir(rev).resolve()
        if settings.loc_root(rev["location"]).resolve() not in path.parents:
            raise FetchError("revision path escapes the library root")
        if path.exists():
            make_writable(path)
            shutil.rmtree(path)
        try:
            path.parent.rmdir()                                  # the model's own folder, once it holds nothing
        except OSError:
            pass
        freed += rev["size"] or 0
    ids = [r["id"] for r in revs]
    marks = ",".join("?" * len(ids))
    if ids:
        for table in ("files", "prune_plan", "backups"):
            conn.execute(f"DELETE FROM {table} WHERE revision_id IN ({marks})", ids)
        conn.execute(f"DELETE FROM revisions WHERE id IN ({marks})", ids)
    root = settings.root.resolve()
    for j in conn.execute("SELECT staging FROM jobs WHERE model_id=? AND staging!=''", (model_id,)).fetchall():
        staging = Path(j["staging"]).resolve()                  # a paused or failed download's partial files
        if root in staging.parents and staging.is_dir():
            make_writable(staging)
            shutil.rmtree(staging, ignore_errors=True)
    conn.execute("DELETE FROM jobs WHERE model_id=?", (model_id,))
    conn.execute("UPDATE events SET model_id=NULL WHERE model_id=?", (model_id,))
    conn.execute("DELETE FROM models WHERE id=?", (model_id,))
    db.kv_set(conn, f"dismissed:{m['key']}", db.now())          # a watched publisher doesn't bring it back
    db.event(conn, "deleted", f"{m['key']} removed ({freed / 1e9:.2f} GB freed)")
    return {"name": m["name"], "freed": freed}


def remove_quant(settings: Settings, conn: sqlite3.Connection, revision_id: int, quant_key: str) -> dict:
    """Remove one archived GGUF quant (and any shards of it) from a multi-quant revision."""
    rev = conn.execute(
        "SELECT r.*, m.id AS mid, m.key, m.name, m.category, m.upstream_state, m.include_patterns "
        "FROM revisions r JOIN models m ON m.id=r.model_id WHERE r.id=?", (revision_id,)).fetchone()
    if rev is None or rev["status"] != "present":
        raise FetchError("revision not found")
    if rev["upstream_state"] in PROTECTED_UPSTREAM:
        raise FetchError("this model is gone upstream; its local copies are not deletable here")
    if rev["pinned"]:
        raise FetchError("this revision is pinned: unpin it first")
    if conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND status IN ('queued','running','paused')",
                    (rev["mid"],)).fetchone():
        raise FetchError("a job for this model is active: cancel or finish it on Activity first")
    rows = conn.execute("SELECT * FROM files WHERE revision_id=? ORDER BY relpath", (revision_id,)).fetchall()
    file_pairs = [(f["relpath"], f["size"]) for f in rows]
    variants = serve.gguf_variants(rev["category"], file_pairs)
    want = (quant_key or "").strip().lower()
    target = next((v for v in variants if want in (v["key"].lower(), v["label"].lower(), v["tag"].lower())), None)
    if target is None:
        raise FetchError("quant not found in this revision")
    if len(variants) <= 1:
        raise FetchError("only one quant is archived: delete the model or revision instead")
    for a in conn.execute("SELECT name, profile, quant FROM aliases WHERE revision_id=?", (revision_id,)):
        aq = (a["quant"] or "").strip()
        if aq and serve.primary_file(rev["category"], file_pairs, aq) == target["main"]:
            aname = a["name"] if a["profile"] == "default" else f"{a['name']}@{a['profile']}"
            raise FetchError(f"alias {aname} points at {target['label']}: move or remove it on Aliases first")
    loc = rev["location"] or "main"
    old_dir = settings.rev_dir(rev).resolve()
    if settings.loc_root(loc).resolve() not in old_dir.parents:
        raise FetchError("revision path escapes the library root")
    drop = set(target["files"])
    kept = [dict(f) for f in rows if f["relpath"] not in drop]
    freed = sum(int(f["size"] or 0) for f in rows if f["relpath"] in drop)

    old_pats = parse_patterns(rev["include_patterns"])
    kept_weights = [f["relpath"] for f in kept if is_weight(f["relpath"])]

    def _matches_any(pat: str, paths: list[str]) -> bool:
        return any(fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(PurePosixPath(p).name, pat) for p in paths)

    if old_pats:
        new_pats = [p for p in old_pats if not (_matches_any(p, list(drop)) and not _matches_any(p, kept_weights))]
    else:
        new_pats = list(kept_weights)
    new_include = ", ".join(dict.fromkeys(new_pats))

    model_row = conn.execute("SELECT * FROM models WHERE id=?", (rev["mid"],)).fetchone()
    staging = staging_dir(settings, model_row, f"rmquant-{revision_id}-{os.getpid()}", location=loc)
    if staging.exists():
        make_writable(staging)
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    for f in kept:
        src = old_dir / f["relpath"]
        dst = staging / f["relpath"]
        if not src.is_file() or not link_or_copy(src, dst):
            shutil.rmtree(staging, ignore_errors=True)
            raise FetchError(f"could not preserve {f['relpath']}")
    man_src = old_dir / "modellocker-manifest.json"
    man = json.loads(man_src.read_text(encoding="utf-8")) if man_src.is_file() else {
        "model": rev["key"], "revision": rev["revision"]}
    man["files"] = [{"relpath": f["relpath"], "size": f["size"], "sha256": f["sha256"],
                     "upstream_check": f["upstream_check"]} for f in kept]
    man["include_patterns"] = new_pats
    (staging / "modellocker-manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")

    backup_dir = old_dir.with_name(f".{old_dir.name}.rm-{os.getpid()}")
    if backup_dir.exists():
        make_writable(backup_dir)
        shutil.rmtree(backup_dir, ignore_errors=True)
    os.rename(old_dir, backup_dir)
    try:
        move_tree(staging, old_dir)
        make_readonly(old_dir)
        marks = ",".join("?" * len(drop))
        conn.execute(f"DELETE FROM files WHERE revision_id=? AND relpath IN ({marks})", [revision_id, *drop])
        conn.execute("DELETE FROM backups WHERE revision_id=?", (revision_id,))
        conn.execute("UPDATE revisions SET size=? WHERE id=?", (sum(f["size"] for f in kept), revision_id))
        conn.execute("UPDATE models SET include_patterns=? WHERE id=?", (new_include, rev["mid"]))
        db.event(conn, "deleted", f"{rev['key']}: removed {target['label']} ({freed / 1e9:.2f} GB freed)", rev["mid"])
    except Exception:
        if backup_dir.exists() and not old_dir.exists():
            try:
                os.rename(backup_dir, old_dir)
            except OSError:
                pass
        raise
    finally:
        if backup_dir.exists():
            make_writable(backup_dir)
            shutil.rmtree(backup_dir, ignore_errors=True)
    return {"label": target["label"], "freed": freed}
