"""Getting the registry back if the data folder is lost.

The registry (SQLite, on local disk) is the one thing that is not next to the models. Two safety nets:

* snapshot(): a consistent copy of the registry, written to <library>/registry-backups/ every day and before an
  upgrade migrates the database, and sent to S3 when that is configured. The session secret is left out of the
  copy, so a stolen snapshot can't sign anyone in. Restoring one = stop the app, copy it over the registry file.
* rebuild(): when there is no snapshot. Every revision folder carries modellocker-manifest.json, so the registry
  can be re-made from the models themselves, in place (nothing is copied). Aliases, collections, alias policies,
  benchmarks and model details come back from manifests/library.json when it is there.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__, db
from .config import CATEGORIES, Settings
from .fetch import sha256_file

log = logging.getLogger("modellocker.recovery")

SNAPSHOT_DIR = "registry-backups"
KEEP_BEFORE_UPGRADE = 5


# ---------- snapshots ----------

def snapshot_dir(settings: Settings) -> Path:
    return settings.root / SNAPSHOT_DIR


def _copy_db(src_path: Path, dest: Path) -> None:
    """SQLite's online backup (consistent while the app writes), done on local disk, then copied to dest."""
    local = src_path.with_name(f".snapshot.{os.getpid()}.tmp")
    try:
        src = sqlite3.connect(str(src_path), timeout=30)
        out = sqlite3.connect(str(local))
        try:
            src.backup(out)
            # no secrets in a copy that lands on a share or in a bucket: sign-in, source tokens, the webhook URL
            for sql in ("DELETE FROM kv WHERE k IN ('session_secret', 'setting:MODELLOCKER_NOTIFY_URL')",
                        "DELETE FROM source_keys"):
                try:
                    out.execute(sql)
                except sqlite3.OperationalError:     # a registry from before that table existed
                    pass
            out.commit()
        finally:
            out.close()
            src.close()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.tmp")
        shutil.copyfile(local, tmp)
        os.chmod(tmp, 0o600)
        tmp.replace(dest)
    finally:
        local.unlink(missing_ok=True)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _trim(folder: Path, prefix: str, keep: int) -> None:
    old = sorted(folder.glob(f"{prefix}*.sqlite3"))
    for p in old[:-keep] if keep > 0 else old:
        p.unlink(missing_ok=True)


def _offsite(settings: Settings, path: Path, rel: str) -> None:
    if not settings.s3_url:
        return
    from . import storage
    storage.store_factory(settings).upload(path, rel, sha256_file(path))


def snapshot(settings: Settings, conn, reason: str = "daily") -> Path:
    """Copy the registry next to the models (and to S3). Also refreshes manifests/library.json."""
    dest = snapshot_dir(settings) / f"registry-{_stamp()}.sqlite3"
    _copy_db(settings.db_path, dest)
    _trim(dest.parent, "registry-2", settings.registry_snapshots)
    db.write_manifest(conn, settings.root)
    db.kv_set(conn, "last_registry_snapshot", db.now())
    try:   # S3 keeps one per weekday, so it rotates by itself
        _offsite(settings, dest, f"{SNAPSHOT_DIR}/registry-{datetime.now(timezone.utc):%a}.sqlite3".lower())
    except Exception as exc:  # noqa: BLE001 - the local copy still counts
        db.event(conn, "snapshot-failed", f"registry snapshot not sent to S3: {exc}")
    log.info("registry snapshot (%s) -> %s", reason, dest)
    return dest


def snapshot_due(conn, settings: Settings, now: datetime | None = None) -> bool:
    if settings.registry_snapshots <= 0:
        return False
    last = db.kv_get(conn, "last_registry_snapshot")
    if not last:
        return True
    return (now or datetime.now(timezone.utc)) - datetime.fromisoformat(last) >= timedelta(hours=24)


def before_upgrade(settings: Settings) -> Path | None:
    """Before this version touches an existing registry for the first time, keep a copy of it as it was."""
    path = settings.db_path
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        raw = sqlite3.connect(str(path), timeout=30)
        try:
            row = raw.execute("SELECT v FROM kv WHERE k='app_version'").fetchone()
        except sqlite3.OperationalError:     # no kv table yet: nothing worth keeping
            return None
        finally:
            raw.close()
        if row and row[0] == __version__:
            return None
        dest = snapshot_dir(settings) / f"before-{__version__}-{_stamp()}.sqlite3"
        _copy_db(path, dest)
        _trim(dest.parent, "before-", KEEP_BEFORE_UPGRADE)
        log.info("registry from %s kept before upgrading to %s: %s", row[0] if row else "an older version",
                 __version__, dest)
        return dest
    except (OSError, sqlite3.Error):
        log.exception("could not keep a copy of the registry before upgrading")
        return None


def snapshots(settings: Settings) -> list[dict]:
    d = snapshot_dir(settings)
    out = [{"name": p.name, "size": p.stat().st_size,
            "at": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).replace(microsecond=0).isoformat()}
           for p in d.glob("*.sqlite3")] if d.is_dir() else []
    return sorted(out, key=lambda s: s["at"], reverse=True)


# ---------- rebuild from the models ----------

def _cols(conn, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _insert(conn, table: str, row: dict) -> int:
    cols = [k for k in row if k in _cols(conn, table) and k != "id"]
    cur = conn.execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       [row[k] for k in cols])
    return cur.lastrowid


def _found(settings: Settings):
    """(location, rel path, manifest) for every revision folder on disk."""
    for loc, root in settings.all_locations().items():
        for base in ("models", "quarantine"):
            top = root / base
            if not top.is_dir():
                continue
            found = sorted(top.rglob("modellocker-manifest.json"))
            have = {m.parent for m in found}
            # Libraries written before the rename carry ai-library-manifest.json.
            found += sorted(m for m in top.rglob("ai-library-manifest.json") if m.parent not in have)
            for mf in found:
                try:
                    man = json.loads(mf.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    yield loc, mf.parent.relative_to(root).as_posix(), None
                    continue
                yield loc, mf.parent.relative_to(root).as_posix(), man


def rebuild(settings: Settings, conn, verify: bool = False, dry_run: bool = False, say=print) -> dict:
    """Register every revision folder that the registry doesn't know. Safe to run on a working library."""
    saved: dict = {}
    lib_json = settings.root / "manifests" / "library.json"
    if lib_json.is_file():
        try:
            saved = json.loads(lib_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            say(f"ignoring unreadable {lib_json}")
    saved_models = {m["key"]: m for m in saved.get("models", [])}
    report = {"found": 0, "known": 0, "added_revisions": 0, "added_models": 0, "problems": [], "aliases": 0,
              "collections": 0, "policies": 0}
    new_model_keys: set[str] = set()

    for loc, rel, man in _found(settings):
        report["found"] += 1
        if not man or not man.get("model") or not man.get("revision"):
            report["problems"].append(f"{rel}: unreadable modellocker-manifest.json")
            continue
        key, revision = man["model"], str(man["revision"])
        model = conn.execute("SELECT * FROM models WHERE key=?", (key,)).fetchone()
        if model and conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND revision=?",
                                  (model["id"], revision)).fetchone():
            report["known"] += 1
            continue
        if conn.execute("SELECT 1 FROM revisions WHERE path=? AND location=?",
                        (rel, "" if loc == "main" else loc)).fetchone():
            report["known"] += 1
            continue
        # check the files against the manifest
        d = settings.loc_root(loc) / rel
        bad = []
        for f in man.get("files") or []:
            p = d / f["relpath"]
            if not p.is_file() or p.stat().st_size != f["size"]:
                bad.append(f"{f['relpath']} missing or wrong size")
            elif verify and f.get("sha256") and sha256_file(p) != f["sha256"]:
                bad.append(f"{f['relpath']} SHA-256 differs")
        quarantined = rel.startswith("quarantine/")
        say(f"{'would add' if dry_run else 'adding'} {key}@{revision[:12]} ({rel}"
            f"{'' if loc == 'main' else ' on ' + loc}){': ' + '; '.join(bad) if bad else ''}")
        if bad:
            report["problems"].append(f"{rel}: {'; '.join(bad)}")
        report["added_revisions"] += 1
        if dry_run:
            if not model and key not in new_model_keys:
                new_model_keys.add(key)
                report["added_models"] += 1
            continue
        if not model:
            sm = dict(saved_models.get(key) or {})
            sm.pop("revisions", None)
            sm.pop("benchmarks", None)
            # models/<category>/<model folder>/<revision>, and a category can have a slash in it (llm/general)
            category = "/".join(rel.split("/")[1:-2])
            row = {"category": category if category in CATEGORIES else "other", "name": str(man.get("repo_id", key)).split("/")[-1],
                   "status": "quarantined" if quarantined else "active", "license": man.get("license") or "",
                   "created_at": db.now(), **sm,
                   "key": key, "source": man.get("source") or key.split(":")[0], "repo_id": man.get("repo_id") or key}
            _insert(conn, "models", row)
            model = conn.execute("SELECT * FROM models WHERE key=?", (key,)).fetchone()
            new_model_keys.add(key)
            report["added_models"] += 1
        saved_rev = next((r for r in (saved_models.get(key) or {}).get("revisions", []) if r.get("revision") == revision), {})
        files = man.get("files") or []
        rev_id = _insert(conn, "revisions", {
            "pinned": saved_rev.get("pinned", 0),
            "model_id": model["id"], "revision": revision, "path": rel, "size": sum(f["size"] for f in files),
            "license": man.get("license") or "", "quarantined": int(quarantined),
            "status": "corrupt" if bad else "present", "downloaded_at": man.get("downloaded_at") or db.now(),
            "last_verified": db.now() if verify and not bad else "", "location": "" if loc == "main" else loc})
        conn.executemany("INSERT INTO files(revision_id, relpath, size, sha256, upstream_check) VALUES (?,?,?,?,?)",
                         [(rev_id, f["relpath"], f["size"], f.get("sha256", ""), f.get("upstream_check", "none"))
                          for f in files])
        db.event(conn, "rebuilt", f"{key}@{revision} re-registered from {rel}", model["id"])

    if not dry_run and saved:
        _restore_extras(conn, saved, saved_models, new_model_keys, report)
    if not dry_run and report["added_revisions"]:
        db.write_manifest(conn, settings.root)
    return report


def _restore_extras(conn, saved: dict, saved_models: dict, new_keys: set[str], report: dict) -> None:
    ids = {r["key"]: r["id"] for r in conn.execute("SELECT id, key FROM models")}
    for key in new_keys:
        if conn.execute("SELECT 1 FROM benchmarks WHERE model_key=?", (key,)).fetchone():
            continue
        for b in (saved_models.get(key) or {}).get("benchmarks", []):
            _insert(conn, "benchmarks", {**b, "model_key": key, "imported_at": db.now()})
    had_machines = conn.execute("SELECT 1 FROM machines").fetchone() is not None
    for mc in saved.get("machines", []):
        if not conn.execute("SELECT 1 FROM machines WHERE name=?", (mc["name"],)).fetchone():
            _insert(conn, "machines", {**mc, "is_default": 0 if had_machines else mc.get("is_default", 0),
                                       "updated_at": db.now()})
    for a in saved.get("aliases", []):
        if conn.execute("SELECT 1 FROM aliases WHERE name=? AND profile=?", (a["name"], a["profile"])).fetchone():
            continue
        rev = conn.execute("SELECT r.id FROM revisions r JOIN models m ON m.id=r.model_id WHERE m.key=? AND r.revision=?",
                           (a["model"], a["revision"])).fetchone()
        if rev:
            conn.execute("INSERT INTO aliases(name, profile, revision_id, quant, updated_at) VALUES (?,?,?,?,?)",
                         (a["name"], a["profile"], rev["id"], a.get("quant") or "", db.now()))
            report["aliases"] += 1
    for p in saved.get("alias_policies", []):
        if not conn.execute("SELECT 1 FROM alias_policies WHERE name=? AND profile=?", (p["name"], p["profile"])).fetchone():
            _insert(conn, "alias_policies", {**p, "updated_at": db.now()})
            report["policies"] += 1
    for c in saved.get("collections", []):
        row = conn.execute("SELECT id FROM collections WHERE slug=?", (c["slug"],)).fetchone()
        if row:
            continue
        cid = _insert(conn, "collections", {"slug": c["slug"], "name": c["name"], "notes": c.get("notes", ""),
                                            "created_at": db.now()})
        conn.executemany("INSERT OR IGNORE INTO collection_models(collection_id, model_id, added_at) VALUES (?,?,?)",
                         [(cid, ids[k], db.now()) for k in c.get("models", []) if k in ids])
        report["collections"] += 1


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m modellocker", description="Registry snapshots and rebuild")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rebuild", help="re-register revision folders the registry doesn't know (in place)")
    r.add_argument("--verify", action="store_true", help="re-hash every file (slow) instead of checking sizes")
    r.add_argument("--dry-run", action="store_true", help="only print what would be added")
    sub.add_parser("snapshot", help="copy the registry to <library>/registry-backups now")
    a = ap.parse_args(argv)
    settings = Settings.from_env()
    settings.ensure_dirs()
    conn = db.connect(settings.db_path)
    if a.cmd == "snapshot":
        print(snapshot(settings, conn, "manual"))
        return 0
    rep = rebuild(settings, conn, verify=a.verify, dry_run=a.dry_run)
    print(f"{rep['found']} revision folders: {rep['known']} already known, {rep['added_revisions']} "
          f"{'to add' if a.dry_run else 'added'} ({rep['added_models']} new models); restored {rep['aliases']} aliases, "
          f"{rep['collections']} collections, {rep['policies']} alias policies")
    for p in rep["problems"]:
        print(f"  problem: {p}")
    return 1 if rep["problems"] else 0
