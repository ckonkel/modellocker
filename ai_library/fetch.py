"""Download a model revision into staging, verify it, then commit it as an immutable snapshot.

Nothing downloaded is ever imported or executed. Pickle-format weights are committed to
quarantine/ instead of models/.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable

from . import db
from .config import Settings

WEIGHT_EXT = {
    ".safetensors", ".gguf", ".bin", ".pt", ".pth", ".ckpt", ".onnx", ".pkl", ".pickle",
    ".msgpack", ".h5", ".npz", ".npy", ".tflite", ".mlmodel", ".nemo", ".ot", ".sft",
}
PICKLE_EXT = {".bin", ".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".nemo"}
SAFE_EXT = {".safetensors", ".gguf", ".sft"}
DUPLICATE_EXT = PICKLE_EXT | {".h5", ".msgpack", ".onnx", ".tflite", ".ot", ".mlmodel", ".npz"}
SMALL_FILE_LIMIT = 50 * 10**6
CIVITAI_API = "https://civitai.com/api/v1"


class FetchError(Exception):
    pass


class IntegrityError(FetchError):
    pass


# ---------- helpers ----------

def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", text.replace("/", "__")).strip("._")
    return s or "model"


def safe_relpath(name: str) -> str:
    raw = name.replace("\\", "/")
    parts = raw.split("/")
    if raw.startswith("/") or ":" in parts[0] or any(part in ("..", ".", "") for part in parts):
        raise FetchError(f"unsafe file path from upstream: {name!r}")
    return raw


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha1(path: Path) -> str:
    size = path.stat().st_size
    h = hashlib.sha1()
    h.update(f"blob {size}\0".encode())
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def library_used(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(SUM(size),0) FROM revisions WHERE status!='deleted'").fetchone()[0]


def is_weight(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() in WEIGHT_EXT


def parse_patterns(text: str) -> list[str]:
    return [p.strip() for p in (text or "").replace("\n", ",").split(",") if p.strip()]


def select_files(siblings: Iterable[Any], patterns: list[str]) -> list[Any]:
    """Weights only when they match a pattern. With no patterns: all weights, except that when a safe
    format (safetensors/GGUF) exists, duplicate pickle/TF/Flax/ONNX copies are skipped.
    Small non-weight files (cards, licenses, configs, tokenizers, chat templates) always."""
    siblings = list(siblings)
    has_safe = any(PurePosixPath(s.rfilename).suffix.lower() in SAFE_EXT for s in siblings)
    chosen = []
    for s in siblings:
        name = s.rfilename
        if name == ".gitattributes":
            continue
        if is_weight(name):
            if not patterns and has_safe and PurePosixPath(name).suffix.lower() in DUPLICATE_EXT:
                continue
            if not patterns or any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(PurePosixPath(name).name, p) for p in patterns):
                chosen.append(s)
        elif (s.size or 0) <= SMALL_FILE_LIMIT:
            chosen.append(s)
        elif name in patterns:
            # Large non-weight files (e.g. "*.gguf_file" duplicates, archives) only when named exactly,
            # so a quant pattern like "*Q4_K_M*" can't pull in renamed copies.
            chosen.append(s)
    return chosen


def make_readonly(path: Path) -> None:
    for dirpath, dirs, files in os.walk(path):
        for name in files:
            p = os.path.join(dirpath, name)
            os.chmod(p, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    for dirpath, dirs, files in os.walk(path, topdown=False):
        os.chmod(dirpath, 0o555)


def make_writable(path: Path) -> None:
    for dirpath, dirs, files in os.walk(path):
        os.chmod(dirpath, 0o755)
        for name in files:
            os.chmod(os.path.join(dirpath, name), 0o644)


def _card_license(card: Any) -> str:
    if card is None:
        return ""
    value = card.get("license") if hasattr(card, "get") else getattr(card, "license", None)
    if isinstance(value, list):
        value = ", ".join(map(str, value))
    return str(value or "")


# ---------- commit ----------

def commit_snapshot(settings: Settings, conn: sqlite3.Connection, model: sqlite3.Row, revision: str,
                    staging: Path, files: list[dict], license_text: str, quarantine: bool,
                    manifest_extra: dict) -> int:
    base = "quarantine" if quarantine else "models"
    rel = f"{base}/{model['category']}/{slug(model['repo_id'] if model['source'] == 'hf' else model['name'] + '-' + model['repo_id'])}/{slug(revision)}"
    dest = settings.root / rel
    if dest.exists():
        raise FetchError(f"refusing to overwrite existing revision directory {rel}")
    manifest = {
        "model": model["key"], "source": model["source"], "repo_id": model["repo_id"],
        "revision": revision, "license": license_text, "quarantined": quarantine,
        "downloaded_at": db.now(), "files": files, **manifest_extra,
    }
    (staging / "ai-library-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.rename(staging, dest)  # same filesystem: atomic
    make_readonly(dest)
    size = sum(f["size"] for f in files)
    cur = conn.execute(
        "INSERT INTO revisions(model_id, revision, path, size, license, quarantined, downloaded_at, last_verified) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (model["id"], revision, rel, size, license_text, int(quarantine), db.now(), db.now()))
    rev_id = cur.lastrowid
    conn.executemany(
        "INSERT INTO files(revision_id, relpath, size, sha256, upstream_check) VALUES (?,?,?,?,?)",
        [(rev_id, f["relpath"], f["size"], f["sha256"], f["upstream_check"]) for f in files])
    new_status = "quarantined" if quarantine else ("active" if model["status"] in ("discovered", "approved", "downloading", "quarantined") else model["status"])
    conn.execute("UPDATE models SET status=?, license=CASE WHEN license='' THEN ? ELSE license END, "
                 "upstream_sha=?, upstream_state='ok', upstream_license=? WHERE id=?",
                 (new_status, license_text, revision, license_text, model["id"]))
    db.event(conn, "archived" if not quarantine else "quarantined",
             f"{model['key']}@{revision} ({size / 1e9:.2f} GB, {len(files)} files) -> {rel}", model["id"])
    return rev_id


# ---------- guarded downloads ----------
# huggingface_hub/hf-xet retry interrupted transfers on their own, and a retry can start a fresh
# "*.incomplete" temp file instead of resuming. On 2026-12-08 one 27 GB shard kept dropping near 2 GB
# and left 727 partial files (1.4 TB) in staging overnight. Every download now goes through
# guarded_download: a few attempts at most, stale partials removed, and a watchdog that keeps only the
# newest partial and fails the job when a file restarts too often.

MAX_ATTEMPTS = 3              # our own retries per file, on top of the library's
MAX_RESTARTS = 20             # distinct partial files seen for one file before we give up
WATCH_SECONDS = 30.0


def partials(staging: Path) -> list[Path]:
    cache = staging / ".cache"
    return sorted(cache.rglob("*.incomplete"), key=lambda p: p.stat().st_mtime) if cache.exists() else []


def prune_partials(staging: Path, keep_newest: bool = False) -> int:
    ps = partials(staging)
    if keep_newest:
        ps = ps[:-1]
    for p in ps:
        p.unlink(missing_ok=True)
    return len(ps)


def guarded_download(download: Callable[..., str], staging: Path, repo_id: str, filename: str, *,
                     revision: str, token: str | None, attempts: int = MAX_ATTEMPTS,
                     max_restarts: int = MAX_RESTARTS, interval: float = WATCH_SECONDS) -> str:
    import threading

    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        prune_partials(staging)
        seen: set[str] = set()
        done = threading.Event()

        def watch() -> None:
            while not done.wait(interval):
                seen.update(p.name for p in partials(staging))
                prune_partials(staging, keep_newest=True)   # disk stays bounded whatever the library does

        t = threading.Thread(target=watch, daemon=True, name="download-watchdog")
        t.start()
        try:
            return download(repo_id, filename, revision=revision, local_dir=str(staging), token=token)
        except FetchError:
            raise
        except Exception as exc:  # network errors etc.: retry a bounded number of times
            last = exc
        finally:
            done.set()
            t.join()
            seen.update(p.name for p in partials(staging))
            prune_partials(staging)
        if len(seen) > max_restarts:
            raise FetchError(f"{filename}: transfer restarted {len(seen)} times; giving up") from last
    raise FetchError(f"{filename}: failed after {attempts} attempts: {last.__class__.__name__}: {last}") from last


# ---------- Hugging Face ----------

def run_hf(settings: Settings, conn: sqlite3.Connection, job: sqlite3.Row, model: sqlite3.Row,
           api: Any, download: Callable[..., str]) -> str:
    info = api.model_info(model["repo_id"], revision=job["requested_revision"] or None,
                          files_metadata=True, token=settings.hf_token)
    sha = info.sha
    if conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND revision=? AND status='present'",
                    (model["id"], sha)).fetchone():
        return f"already archived at {sha[:12]}"
    patterns = parse_patterns(model["include_patterns"])
    chosen = select_files(info.siblings or [], patterns)
    if patterns and not any(is_weight(s.rfilename) for s in chosen):
        raise FetchError(f"no weight files match {patterns}")
    total = sum(s.size or 0 for s in chosen)
    if library_used(conn) + total > settings.cap_bytes:
        raise FetchError(f"would exceed the {settings.cap_bytes / 1e9:.0f} GB cap "
                         f"({library_used(conn) / 1e9:.1f} GB used + {total / 1e9:.1f} GB)")
    staging = settings.root / "staging" / f"job{job['id']}-{sha[:12]}"
    staging.mkdir(parents=True, exist_ok=True)
    conn.execute("UPDATE jobs SET staging=?, total=?, updated_at=? WHERE id=?",
                 (str(staging), total, db.now(), job["id"]))

    files = []
    for s in chosen:
        rel = safe_relpath(s.rfilename)
        guarded_download(download, staging, model["repo_id"], s.rfilename, revision=sha, token=settings.hf_token)
        path = staging / rel
        if s.size is not None and path.stat().st_size != s.size:
            path.unlink(missing_ok=True)
            raise IntegrityError(f"{rel}: size {path.stat().st_size if path.exists() else 0} != {s.size}")
        digest = sha256_file(path)
        if s.lfs:
            if digest != s.lfs.sha256:
                path.unlink(missing_ok=True)
                raise IntegrityError(f"{rel}: sha256 mismatch")
            check = "lfs-sha256"
        elif s.blob_id:
            if git_blob_sha1(path) != s.blob_id:
                path.unlink(missing_ok=True)
                raise IntegrityError(f"{rel}: git blob mismatch")
            check = "git-blob"
        else:
            check = "none"
        files.append({"relpath": rel, "size": path.stat().st_size, "sha256": digest, "upstream_check": check})

    shutil.rmtree(staging / ".cache", ignore_errors=True)
    quarantine = any(PurePosixPath(f["relpath"]).suffix.lower() in PICKLE_EXT for f in files)
    license_text = _card_license(getattr(info, "card_data", None))
    commit_snapshot(settings, conn, model, sha, staging, files, license_text, quarantine,
                    {"source_url": f"https://huggingface.co/{model['repo_id']}/tree/{sha}",
                     "gated": bool(getattr(info, "gated", False)),
                     "include_patterns": patterns})
    return f"archived {sha[:12]}" + (" (quarantined: pickle files)" if quarantine else "")


# ---------- Civitai ----------

def civitai_license(meta: dict) -> str:
    keys = ["allowCommercialUse", "allowDerivatives", "allowDifferentLicense", "allowNoCredit"]
    parts = [f"{k}={meta.get(k)}" for k in keys if k in meta]
    return "civitai: " + ", ".join(parts) if parts else "civitai"


def check_civitai_allowed(meta: dict) -> None:
    """Hard exclusions: real-person likeness and anything flagged as involving minors."""
    if meta.get("poi"):
        raise FetchError("refused: Civitai marks this model as depicting a real person (POI)")
    if meta.get("minor"):
        raise FetchError("refused: Civitai flags this model as involving minors")


def _download_url(http: Any, url: str, dest: Path, token: str | None) -> None:
    part = dest.with_name(dest.name + ".part")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    offset = part.stat().st_size if part.exists() else 0
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with http.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as r:
        if r.status_code == 416:
            pass  # already complete
        elif r.status_code in (401, 403):
            raise FetchError("Civitai requires an API token for this file (set CIVITAI_TOKEN)")
        else:
            r.raise_for_status()
            mode = "ab" if offset and r.status_code == 206 else "wb"
            with open(part, mode) as f:
                for chunk in r.iter_bytes(8 * 1024 * 1024):
                    f.write(chunk)
    part.replace(dest)


def run_civitai(settings: Settings, conn: sqlite3.Connection, job: sqlite3.Row, model: sqlite3.Row, http: Any) -> str:
    meta = http.get(f"{CIVITAI_API}/models/{model['repo_id']}", timeout=30).raise_for_status().json()
    check_civitai_allowed(meta)
    vid = job["requested_revision"] or model["civitai_version"]
    if not vid:
        versions = meta.get("modelVersions") or []
        if not versions:
            raise FetchError("model has no versions")
        vid = str(versions[0]["id"])
    vid = str(vid).lstrip("v")
    revision = f"v{vid}"
    if conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND revision=? AND status='present'",
                    (model["id"], revision)).fetchone():
        return f"already archived at {revision}"
    ver = http.get(f"{CIVITAI_API}/model-versions/{vid}", timeout=30).raise_for_status().json()
    patterns = parse_patterns(model["include_patterns"])
    entries = [f for f in ver.get("files", []) if not patterns or any(fnmatch.fnmatch(f["name"], p) for p in patterns)]
    if not entries:
        raise FetchError("no files selected in this version")
    total = int(sum(f.get("sizeKB", 0) * 1024 for f in entries))
    if library_used(conn) + total > settings.cap_bytes:
        raise FetchError(f"would exceed the {settings.cap_bytes / 1e9:.0f} GB cap")
    staging = settings.root / "staging" / f"job{job['id']}-civitai-{vid}"
    staging.mkdir(parents=True, exist_ok=True)
    conn.execute("UPDATE jobs SET staging=?, total=?, updated_at=? WHERE id=?", (str(staging), total, db.now(), job["id"]))

    files = []
    for entry in entries:
        name = safe_relpath(PurePosixPath(entry["name"]).name)
        path = staging / name
        if not path.exists():
            _download_url(http, entry["downloadUrl"], path, settings.civitai_token)
        expected = ((entry.get("hashes") or {}).get("SHA256") or "").lower()
        digest = sha256_file(path)
        if expected and digest != expected:
            path.unlink(missing_ok=True)
            raise IntegrityError(f"{name}: sha256 mismatch")
        files.append({"relpath": name, "size": path.stat().st_size, "sha256": digest,
                      "upstream_check": "civitai-sha256" if expected else "none"})
    for fname, payload in (("civitai-model.json", meta), ("civitai-version.json", ver)):
        p = staging / fname
        p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        files.append({"relpath": fname, "size": p.stat().st_size, "sha256": sha256_file(p), "upstream_check": "none"})

    quarantine = any(PurePosixPath(f["relpath"]).suffix.lower() in PICKLE_EXT for f in files) or any(
        (e.get("metadata") or {}).get("format") == "PickleTensor" for e in entries)
    commit_snapshot(settings, conn, model, revision, staging, files, civitai_license(meta), quarantine,
                    {"source_url": f"https://civitai.com/models/{model['repo_id']}?modelVersionId={vid}",
                     "base_model": ver.get("baseModel", "")})
    if not model["base_model"] and ver.get("baseModel"):
        conn.execute("UPDATE models SET base_model=? WHERE id=?", (ver["baseModel"], model["id"]))
    return f"archived {revision}" + (" (quarantined: pickle files)" if quarantine else "")


# ---------- verification ----------

def verify_revision(settings: Settings, conn: sqlite3.Connection, revision_id: int) -> str:
    rev = conn.execute("SELECT * FROM revisions WHERE id=?", (revision_id,)).fetchone()
    if rev is None or rev["status"] == "deleted":
        raise FetchError("revision not present")
    bad = []
    for f in conn.execute("SELECT * FROM files WHERE revision_id=?", (revision_id,)):
        path = settings.root / rev["path"] / f["relpath"]
        if not path.exists() or path.stat().st_size != f["size"] or sha256_file(path) != f["sha256"]:
            bad.append(f["relpath"])
    if bad:
        conn.execute("UPDATE revisions SET status='corrupt' WHERE id=?", (revision_id,))
        db.event(conn, "corrupt", f"{rev['path']}: {', '.join(bad)}", rev["model_id"])
        return f"CORRUPT: {', '.join(bad)}"
    conn.execute("UPDATE revisions SET status='present', last_verified=? WHERE id=?", (db.now(), revision_id))
    return "verified ok"
