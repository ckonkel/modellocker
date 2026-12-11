"""ComfyUI: the archive laid out the way ComfyUI expects, two ways.

Mount: <library>/views/comfyui/<folder>/<file> is kept up to date with hard links (no extra space; the archived
files stay read-only), so ComfyUI on the same box or over NFS/SMB needs one base_path in extra_model_paths.yaml.

Copy: sync.py, run on the GPU machine, copies the same files into ComfyUI's own models/ folders over HTTP, checks
each against its SHA-256, resumes, and skips what is already there. Nothing on the machine is ever deleted.

Only weight files of the newest downloaded revision of each image/video model are included; quarantined
revisions (pickle files that can run code when loaded) never are.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from . import db

FOLDERS = {
    "image/checkpoints": "checkpoints",
    "image/loras": "loras",
    "image/controlnets": "controlnet",
    "image/vae": "vae",
    "image/text-encoders": "text_encoders",
    "image/upscalers": "upscale_models",
    "video": "diffusion_models",
}
WEIGHTS = {".safetensors", ".sft", ".gguf", ".ckpt", ".pt", ".pth"}
VIEW = PurePosixPath("views/comfyui")


ENCODERS = ("t5xxl", "umt5", "clip_l", "clip_g", "clip_vision", "text_encoder", "llava", "qwen_2.5_vl")


def folder_for(category: str, filename: str) -> str | None:
    """Folder by category, corrected by file name: model repos often ship their VAE and text encoder alongside."""
    f = FOLDERS.get(category)
    if f in ("checkpoints", "diffusion_models"):
        low = filename.lower()
        if "vae" in low:
            return "vae"
        if any(k in low for k in ENCODERS):
            return "clip_vision" if "clip_vision" in low else "text_encoders"
        if low.endswith(".gguf"):
            return "diffusion_models"      # GGUF image models load as diffusion models (ComfyUI-GGUF)
    return f


def entries(conn, collection: str = "") -> list[dict]:
    """[{folder, name, rev_id, relpath, size, sha256, rev}] for the newest present revision of each mapped model."""
    sql = ("SELECT m.id AS model_id, m.name AS model_name, m.category, r.id AS rev_id, r.path, r.location "
           "FROM models m JOIN revisions r ON r.id = (SELECT id FROM revisions WHERE model_id=m.id AND status='present' AND NOT quarantined "
           "ORDER BY downloaded_at DESC, id DESC LIMIT 1) WHERE m.category IN (%s)" % ",".join("?" * len(FOLDERS)))
    args: list = list(FOLDERS)
    if collection:
        sql += (" AND m.id IN (SELECT cm.model_id FROM collection_models cm JOIN collections c ON c.id=cm.collection_id "
                "WHERE c.slug=? OR lower(c.name)=lower(?))")
        args += [collection, collection]
    out, taken = [], set()
    for r in conn.execute(sql + " ORDER BY m.name", args).fetchall():
        for f in conn.execute("SELECT relpath, size, sha256 FROM files WHERE revision_id=? ORDER BY relpath", (r["rev_id"],)):
            name = PurePosixPath(f["relpath"]).name
            folder = folder_for(r["category"], name)
            if not folder or PurePosixPath(name).suffix.lower() not in WEIGHTS:
                continue
            if (folder, name) in taken:                      # two models ship the same file name
                name = f"{r['model_name']}__{name}"
            taken.add((folder, name))
            out.append({"folder": folder, "name": name, "rev_id": r["rev_id"], "relpath": f["relpath"],
                        "size": f["size"], "sha256": f["sha256"], "path": r["path"], "location": r["location"] or ""})
    return out


def files_json(conn, base: str, collection: str = "") -> dict:
    return {"files": [{"folder": e["folder"], "name": e["name"], "size": e["size"], "sha256": e["sha256"],
                       "url": f"{base}/files/{e['rev_id']}/{quote(e['relpath'])}"} for e in entries(conn, collection)]}


def refresh_view(settings, conn, force: bool = False) -> bool:
    """Rebuild <library>/views/comfyui if what it should contain changed. -> True when rebuilt."""
    want = entries(conn)
    sig = hashlib.sha256(json.dumps([(e["folder"], e["name"], e["sha256"]) for e in want]).encode()).hexdigest()
    view = settings.root / VIEW
    if not force and db.kv_get(conn, "comfy_view") == sig and (view.exists() or not want):
        return False
    tmp = view.with_name(".comfyui.new")
    shutil.rmtree(tmp, ignore_errors=True)
    for e in want:
        src = settings.loc_root(e["location"]) / e["path"] / e["relpath"]
        dest = tmp / e["folder"] / e["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not src.is_file():
            continue
        try:
            os.link(src, dest)                               # same disk: a second name for the same file
        except OSError:                                      # another disk (a second location): a relative link
            dest.symlink_to(os.path.relpath(src, dest.parent))
    old = view.with_name(".comfyui.old")
    shutil.rmtree(old, ignore_errors=True)
    if view.exists():
        view.rename(old)
    if want:
        tmp.rename(view)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    db.kv_set(conn, "comfy_view", sig)
    return True


SYNC_PY = r'''"""Copy ModelLocker's image and video models into ComfyUI's models folders. Safe to run again: files already
there are skipped, interrupted downloads resume, every file is checked against its SHA-256, nothing is deleted.

  python sync.py --models ~/ComfyUI/models [--collection image-video] [--dry-run]
  MODELLOCKER_KEY=<key>  if the archive asks for one
"""
import hashlib, json, os, sys, urllib.parse, urllib.request

BASE = "__BASE__"


def main(argv):
    args = {"--models": os.path.expanduser("~/ComfyUI/models"), "--collection": "", "--dry-run": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--dry-run":
            args[a] = True
        elif a in args and i + 1 < len(argv):
            args[a] = argv[i + 1]; i += 1
        elif a in ("-h", "--help"):
            print(__doc__); return 0
        i += 1
    models = os.path.abspath(os.path.expanduser(args["--models"]))
    if not os.path.isdir(models):
        print(f"No folder {models}. Pass ComfyUI's models folder with --models.", file=sys.stderr); return 1
    headers = {"Authorization": "Bearer " + os.environ["MODELLOCKER_KEY"]} if os.environ.get("MODELLOCKER_KEY") else {}
    url = BASE + "/comfyui/files.json" + ("?collection=" + urllib.parse.quote(args["--collection"]) if args["--collection"] else "")
    files = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers)))["files"]
    total = sum(f["size"] for f in files)
    print(f"{len(files)} files, {total / 1e9:.1f} GB, into {models}")
    got = skipped = 0
    for f in files:
        dest = os.path.join(models, f["folder"], f["name"])
        if os.path.exists(dest) and os.path.getsize(dest) == f["size"]:
            skipped += 1; continue
        print(f"  {f['folder']}/{f['name']} ({f['size'] / 1e9:.2f} GB)", flush=True)
        if args["--dry-run"]:
            got += 1; continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        part = dest + ".part"
        h, have = hashlib.sha256(), 0
        if os.path.exists(part):
            with open(part, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk); have += len(chunk)
        req = urllib.request.Request(f["url"], headers=dict(headers, **({"Range": f"bytes={have}-"} if have else {})))
        with urllib.request.urlopen(req) as r, open(part, "ab" if have and r.status == 206 else "wb") as out:
            if r.status != 206:
                h, have = hashlib.sha256(), 0
            for chunk in iter(lambda: r.read(1 << 20), b""):
                out.write(chunk); h.update(chunk); have += len(chunk)
                print(f"\r    {have / f['size'] * 100:5.1f}%", end="", flush=True)
        print()
        if h.hexdigest() != f["sha256"]:
            os.remove(part)
            print(f"    checksum mismatch, removed; run again to retry", file=sys.stderr); return 2
        os.replace(part, dest); got += 1
    print(f"{'Would copy' if args['--dry-run'] else 'Done:'} {got}{'' if args['--dry-run'] else ' copied'}, {skipped} already there.")
    return 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if a != "-c"]))
'''


def sync_script(base: str) -> str:
    return SYNC_PY.replace("__BASE__", base)
