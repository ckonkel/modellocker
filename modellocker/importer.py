"""Bring models you already have into the archive: a Hugging Face cache, an Ollama models folder, another
ModelLocker archive, or plain folders of GGUF/safetensors files.

Scanning only reads directory listings. Importing hashes every file, checks it against whatever the source
recorded (HF cache and Ollama blobs are named by their SHA-256; an modellocker manifest lists them), and copies
(or hard-links) it into the archive. The originals are never modified or deleted.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import db
from .config import CATEGORIES, Settings
from .fetch import (FetchError, PICKLE_EXT, commit_snapshot, git_blob_sha1, is_weight, library_used, safe_relpath,
                    sha256_file, slug)

SKIP_DIRS = {".git", ".cache", "__pycache__", "node_modules", ".locks", "staging", "quarantine"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
OLLAMA_MEDIA = {"application/vnd.ollama.image.model": "model.gguf", "application/vnd.ollama.image.projector": "mmproj.gguf",
                "application/vnd.ollama.image.template": "template", "application/vnd.ollama.image.params": "params",
                "application/vnd.ollama.image.system": "system", "application/vnd.ollama.image.license": "LICENSE"}
MAX_DEPTH = 7


@dataclass
class Candidate:
    id: str
    path: str                     # what the user sees; for Ollama the manifest file
    name: str
    source: str                   # hf | ollama | archive | local
    repo_id: str
    revision: str
    category: str
    size: int = 0
    files: list[dict] = field(default_factory=list)   # {rel, abs, size, expect, check}
    in_library: int | None = None
    note: str = ""

    def public(self) -> dict:
        d = asdict(self)
        d["file_count"] = len(self.files)
        d.pop("files")
        return d


def _cid(path: str) -> str:
    return hashlib.sha1(path.encode()).hexdigest()[:16]


def guess_category(files: list[str], config: dict | None) -> str:
    names = [PurePosixPath(f).name.lower() for f in files]
    if any(n == "model_index.json" for n in names):
        return "image/checkpoints"
    arch = " ".join((config or {}).get("architectures") or []).lower()
    if any(k in arch for k in ("causallm", "forconditionalgeneration", "lmhead")):
        return "llm/general"
    if "whisper" in arch:
        return "audio/speech-to-text"
    if any(n.endswith(".gguf") for n in names):
        joined = " ".join(names)
        return "llm/coding" if re.search(r"coder|code", joined) else "llm/general"
    if any(n.endswith((".safetensors", ".ckpt")) for n in names):
        joined = " ".join(names)
        return "image/loras" if "lora" in joined else "image/checkpoints"
    return "other"


def _walk_files(root: Path) -> list[Path]:
    out = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        out += [Path(dirpath) / f for f in files if not f.startswith(".")]
    return sorted(out)


def _config(files: list[Path]) -> dict | None:
    for f in files:
        if f.name == "config.json" and f.stat().st_size < 2_000_000:
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    return None


# ---------- recognisers ----------

def _hf_cache(repo_dir: Path) -> list[Candidate]:
    """models--org--name/snapshots/<sha>/... (files are symlinks to blobs/<sha256 or git sha1>)."""
    parts = repo_dir.name.split("--")
    if len(parts) < 3:
        return []
    repo = f"{parts[1]}/{'--'.join(parts[2:])}"
    out = []
    snaps = repo_dir / "snapshots"
    for snap in sorted(snaps.iterdir()) if snaps.is_dir() else []:
        files = []
        for f in _walk_files(snap):
            real = f.resolve()
            if not real.is_file():
                continue                                     # dangling: blob never finished
            blob = real.name
            check = "lfs-sha256" if HEX64.match(blob) else "git-blob" if HEX40.match(blob) else "none"
            files.append({"rel": f.relative_to(snap).as_posix(), "abs": str(real), "size": real.stat().st_size,
                          "expect": blob if check != "none" else "", "check": check})
        if not any(is_weight(x["rel"]) for x in files):
            continue
        path = str(snap)
        out.append(Candidate(_cid(path), path, repo.split("/")[1], "hf", repo, snap.name,
                             guess_category([x["rel"] for x in files], _config([Path(x["abs"]) for x in files if x["rel"] == "config.json"])),
                             sum(x["size"] for x in files), files))
    return out


def _ollama_store(root: Path) -> list[Candidate]:
    """An Ollama models folder: manifests/<host>/<namespace>/<model>/<tag> + blobs/sha256-<hex>."""
    out = []
    for mf in _walk_files(root / "manifests"):
        try:
            man = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rel = mf.relative_to(root / "manifests").parts
        if len(rel) < 4 or not isinstance(man, dict):
            continue
        host, ns, model, tag = rel[0], rel[1], rel[2], rel[3]
        files, seen = [], set()
        for layer in man.get("layers") or []:
            name = OLLAMA_MEDIA.get(layer.get("mediaType", ""))
            digest = str(layer.get("digest", ""))
            blob = root / "blobs" / digest.replace(":", "-")
            if not name or name in seen or not blob.is_file():
                continue
            seen.add(name)
            files.append({"rel": name, "abs": str(blob), "size": blob.stat().st_size,
                          "expect": digest.removeprefix("sha256:"), "check": "ollama-sha256"})
        if not any(f["rel"] == "model.gguf" for f in files):
            continue
        repo = f"{ns}/{model}:{tag}" if host == "registry.ollama.ai" else f"{host}/{ns}/{model}:{tag}"
        files.append({"rel": "ollama-manifest.json", "abs": str(mf), "size": mf.stat().st_size, "expect": "", "check": "none"})
        cat = "llm/coding" if re.search(r"coder|code", model) else "llm/general"
        digest = hashlib.sha256(mf.read_bytes()).hexdigest()
        out.append(Candidate(_cid(str(mf)), str(mf), f"{model}:{tag}", "ollama", repo, f"sha256-{digest[:12]}", cat,
                             sum(f["size"] for f in files), files))
    return out


MANIFEST_NAMES = ("modellocker-manifest.json", "ai-library-manifest.json")


def _archive_dir(d: Path) -> Candidate | None:
    """A revision directory from another ModelLocker (has modellocker-manifest.json, or the pre-rename
    ai-library-manifest.json)."""
    mf = next((d / n for n in MANIFEST_NAMES if (d / n).is_file()), d / MANIFEST_NAMES[0])
    try:
        man = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    files = []
    for f in man.get("files") or []:
        p = d / f["relpath"]
        if p.is_file():
            files.append({"rel": f["relpath"], "abs": str(p), "size": p.stat().st_size, "expect": f.get("sha256", ""),
                          "check": f.get("upstream_check") or "none"})
    if not files:
        return None
    source = man.get("source", "local")
    repo = str(man.get("repo_id", d.name))
    cat = next((c for c in CATEGORIES if f"/{c}/" in d.as_posix() + "/"), guess_category([f["rel"] for f in files], None))
    return Candidate(_cid(str(d)), str(d), repo.split("/")[-1], source, repo, str(man.get("revision", d.name)), cat,
                     sum(f["size"] for f in files), files, note="ModelLocker archive")


def _plain(paths: list[Path], base: Path, name: str, single: bool = False) -> Candidate:
    files = [{"rel": p.name if single else p.relative_to(base).as_posix(), "abs": str(p), "size": p.stat().st_size,
              "expect": "", "check": "none"} for p in paths]
    key = str(paths[0]) if single else str(base)
    return Candidate(_cid(key), key, name, "local", slug(name), "", guess_category([f["rel"] for f in files], _config(paths)),
                     sum(f["size"] for f in files), files)


def scan_dir(root: Path, depth: int = 0) -> list[Candidate]:
    if depth > MAX_DEPTH or not root.is_dir():
        return []
    if root.name.startswith("models--"):
        return _hf_cache(root)
    if (root / "manifests").is_dir() and (root / "blobs").is_dir():
        return _ollama_store(root)
    if any((root / n).is_file() for n in MANIFEST_NAMES):
        c = _archive_dir(root)
        return [c] if c else []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    subdirs = [e for e in entries if e.is_dir() and e.name not in SKIP_DIRS and not e.name.startswith(".")]
    loose = [e for e in entries if e.is_file() and is_weight(e.name)]
    out: list[Candidate] = []
    marker = depth > 0 and any(e.name in ("model_index.json", "config.json") for e in entries if e.is_file())
    if marker and any(is_weight(f.name) for f in _walk_files(root)):
        return [_plain(_walk_files(root), root, root.name)]     # a model folder with its own layout (diffusers etc.)
    if loose and depth == 0:
        for f in loose:                       # loose weights in an import root: one model each
            out.append(_plain([f], root, f.stem, single=True))
    elif loose:
        files = _walk_files(root)             # a model folder: everything under it is one model
        return [_plain(files, root, root.name)]
    for d in subdirs:
        out += scan_dir(d, depth + 1)
    return out


def scan(conn, dirs: list[Path]) -> list[Candidate]:
    out: list[Candidate] = []
    for d in dirs:
        out += scan_dir(Path(d))
    for c in out:
        key = f"{c.source}:{c.repo_id}"
        row = conn.execute("SELECT m.id FROM models m JOIN revisions r ON r.model_id=m.id WHERE m.key=? AND r.revision=? "
                           "AND r.status='present'", (key, c.revision)).fetchone() if c.revision else None
        if row is None and c.source == "local":
            row = _same_hashes_known(conn, c)
        c.in_library = row[0] if row else None
    return out


def _same_hashes_known(conn, c: Candidate):
    """A plain file we archived before under the same size; checked properly (by hash) at import time."""
    weights = [f for f in c.files if is_weight(f["rel"])]
    if not weights:
        return None
    return conn.execute("SELECT r.model_id FROM files f JOIN revisions r ON r.id=f.revision_id WHERE r.status='present' "
                        "AND f.size=? AND f.relpath LIKE ? LIMIT 1",
                        (weights[0]["size"], "%" + PurePosixPath(weights[0]["rel"]).name)).fetchone()


def find(settings: Settings, conn, cid: str) -> Candidate:
    for c in scan(conn, settings.import_dirs):
        if c.id == cid:
            return c
    raise FetchError("that folder is no longer there (scan again)")


# ---------- import job ----------

def _place(src: Path, dest: Path, mode: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if mode == "hardlink":
        try:
            os.link(src, dest)
            return
        except OSError:
            pass                               # different filesystem: copy
    shutil.copyfile(src, dest)


def run_import(settings: Settings, conn, job, http: Any = None) -> str:
    p = json.loads(job["params"] or "{}")
    c = find(settings, conn, p["candidate"])
    category = p.get("category") or c.category
    if category not in CATEGORIES:
        raise FetchError(f"unknown category {category!r}")
    if library_used(conn) + c.size > settings.cap_bytes:
        raise FetchError(f"would exceed the {settings.cap_bytes / 1e9:.0f} GB cap")
    staging = settings.loc_root(settings.default_location if settings.default_location in settings.all_locations()
                                else "main") / "staging" / f"job{job['id']}-import"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    conn.execute("UPDATE jobs SET staging=?, total=?, updated_at=? WHERE id=?", (str(staging), c.size, db.now(), job["id"]))
    files, mismatched = [], []
    for f in c.files:
        rel = safe_relpath(f["rel"])
        dest = staging / rel
        _place(Path(f["abs"]), dest, p.get("mode", "copy"))
        digest = sha256_file(dest)
        expect = f["expect"]
        if HEX64.match(expect) and digest != expect:
            mismatched.append(rel)
        elif HEX40.match(expect) and git_blob_sha1(dest) != expect:
            mismatched.append(rel)
        files.append({"relpath": rel, "size": dest.stat().st_size, "sha256": digest,
                      "upstream_check": f["check"] if expect else "none"})
    if mismatched:
        shutil.rmtree(staging, ignore_errors=True)
        raise FetchError(f"these files do not match the hash their source recorded, so they are damaged: "
                         f"{', '.join(mismatched[:5])}")
    revision = c.revision or "local-" + hashlib.sha256("".join(sorted(f["sha256"] for f in files)).encode()).hexdigest()[:12]
    key = f"{c.source}:{c.repo_id}"
    m = conn.execute("SELECT * FROM models WHERE key=?", (key,)).fetchone()
    if m is None:
        name = p.get("name") or c.name
        mid = conn.execute(
            "INSERT INTO models(key, source, repo_id, name, category, publisher, status, track, notes, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (key, c.source, c.repo_id, name, category, c.repo_id.split("/")[0] if c.source == "hf" else "",
             "approved", 1 if c.source in ("hf", "ollama") else 0, p.get("notes", ""), db.now())).lastrowid
        db.event(conn, "added", f"{key} (imported from {c.path})", mid)
        m = conn.execute("SELECT * FROM models WHERE id=?", (mid,)).fetchone()
    if conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND revision=? AND status='present'", (m["id"], revision)).fetchone():
        shutil.rmtree(staging, ignore_errors=True)
        return f"already archived at {revision[:12]}"
    quarantine = any(PurePosixPath(f["relpath"]).suffix.lower() in PICKLE_EXT for f in files)
    commit_snapshot(settings, conn, m, revision, staging, files, m["license"] or "", quarantine,
                    {"imported_from": c.path, "import_mode": p.get("mode", "copy")})
    verified = sum(1 for f in files if f["upstream_check"] != "none")
    return (f"imported {len(files)} files ({c.size / 1e9:.2f} GB), {verified} checked against the source's hashes"
            + (" (quarantined: pickle files)" if quarantine else ""))
