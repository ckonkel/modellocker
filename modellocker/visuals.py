"""Publisher logos, fetched once in the background and kept in the archive (<library>/assets/), so pages look
the same offline and browsers never contact Hugging Face or Civitai. Hugging Face org or user avatars and
Civitai creator images; a publisher without one gets a lettered tile. Also the category look and spec chips.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from . import db

log = logging.getLogger(__name__)
HF = "https://huggingface.co"
CIVITAI_API = "https://civitai.com/api/v1"
MAX_IMAGE = 4 * 1024 * 1024
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif", "image/avif": "avif"}
RETRY_DAYS = 7

# Category look: (colour, icon) by top-level category. Colours are tuned for both light and dark themes.
KINDS = {
    "llm": ("#3b6fe0", "chat"), "image": ("#d9468f", "image"), "video": ("#e0702b", "film"),
    "audio": ("#16a37a", "wave"), "3d": ("#8a5be8", "cube"), "embeddings": ("#0f9bb5", "vector"),
    "rerankers": ("#5b7d2e", "rank"), "translation": ("#c0892a", "globe"), "computer-vision": ("#7a6af0", "eye"),
    "other": ("#7d8288", "box"),
}
KIND_LABEL = {"llm": "Language", "image": "Image", "video": "Video", "audio": "Audio", "3d": "3D",
              "embeddings": "Embeddings", "rerankers": "Reranker", "translation": "Translation",
              "computer-vision": "Vision", "other": "Other"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS visuals (
  key TEXT PRIMARY KEY,            -- logo:hf:Qwen
  file TEXT DEFAULT '',            -- relative to the library root; '' = none found
  status TEXT NOT NULL,            -- ok | none | error
  source_url TEXT DEFAULT '',
  fetched_at TEXT NOT NULL
);
"""


def ensure(conn) -> None:
    conn.executescript(SCHEMA)


def kind(category: str) -> dict:
    top = (category or "other").split("/")[0]
    top = top if top in KINDS else "other"
    color, icon = KINDS[top]
    sub = category.split("/", 1)[1].replace("-", " ") if "/" in (category or "") else ""
    return {"key": top, "color": color, "icon": icon, "label": KIND_LABEL[top], "sub": sub}


def publisher(m) -> tuple[str, str]:
    """(source, name) whose logo represents this model; name '' = none."""
    src, repo = m["source"], m["repo_id"]
    if src in ("hf", "modelscope") and "/" in repo:
        return src, repo.split("/")[0]
    if src == "civitai":
        return "civitai", (m["publisher"] or "").strip()
    if src == "ollama":
        return "ollama", "ollama"
    return src, (m["publisher"] or "").strip()


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", name) if p]
    if not parts:
        return "?"
    return (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper()


def tile_color(name: str) -> str:
    hue = int(hashlib.sha1(name.lower().encode()).hexdigest()[:4], 16) % 360
    return f"hsl({hue} 55% 46%)"


def logo(conn, m) -> dict:
    src, name = publisher(m)
    row = conn.execute("SELECT file FROM visuals WHERE key=? AND status='ok'", (f"logo:{src}:{name}",)).fetchone() if name else None
    label = name or src
    return {"url": f"/visual/logo:{quote(src)}:{quote(name)}" if row else "", "name": label,
            "initials": initials(label), "color": tile_color(label)}


def file_for(conn, root: Path, key: str) -> Path | None:
    row = conn.execute("SELECT file FROM visuals WHERE key=? AND status='ok'", (key,)).fetchone()
    if not row or not row["file"]:
        return None
    p = (root / row["file"]).resolve()
    return p if (root / "assets").resolve() in p.parents and p.is_file() else None


# --- fetching -----------------------------------------------------------------------------------------------

def _due(conn, key: str) -> bool:
    row = conn.execute("SELECT status, fetched_at FROM visuals WHERE key=?", (key,)).fetchone()
    if row is None:
        return True
    if row["status"] != "error":
        return False
    return datetime.fromisoformat(row["fetched_at"]) < datetime.now(timezone.utc) - timedelta(days=RETRY_DAYS)


def next_job(conn) -> tuple[str, dict] | None:
    """The next logo that has never been fetched (or failed a week ago)."""
    for m in conn.execute("SELECT * FROM models WHERE status NOT IN ('discovered') ORDER BY id"):
        src, name = publisher(m)
        if name and src in ("hf", "civitai") and _due(conn, f"logo:{src}:{name}"):
            return f"logo:{src}:{name}", dict(m)
    return None


def _json(http, url: str):
    r = http.get(url, timeout=15, follow_redirects=True)
    if getattr(r, "status_code", 200) == 404:
        return None
    r.raise_for_status()
    return r.json()


def _download(http, url: str) -> tuple[bytes, str] | None:
    r = http.get(url, timeout=30, follow_redirects=True)
    if getattr(r, "status_code", 200) == 404:
        return None
    r.raise_for_status()
    ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    ext = IMAGE_TYPES.get(ctype) or IMAGE_TYPES.get({"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                                                     "webp": "image/webp", "gif": "image/gif"}.get(
        PurePosixPath(url.split("?")[0]).suffix.lstrip(".").lower(), ""), "")
    body = r.content
    if not ext or len(body) > MAX_IMAGE or len(body) < 64:
        return None
    return body, ext


def find_logo(http, src: str, name: str) -> str | None:
    if src == "hf":
        for kind_ in ("organizations", "users"):
            data = _json(http, f"{HF}/api/{kind_}/{quote(name)}/avatar")
            url = (data or {}).get("avatarUrl") or ""
            if url and "gravatar.com" not in url:          # a generated placeholder, not a real logo
                return url
        return None
    return None


def run_one(settings, conn, http) -> str | None:
    """Fetch one logo. -> the key handled, or None when nothing is due."""
    ensure(conn)
    job = next_job(conn)
    if job is None:
        return None
    key, m = job
    status, file, url = "none", "", ""
    try:
        _, src, name = key.split(":", 2)
        url = find_logo(http, src, name) or ""
        if not url and src == "civitai":
            meta = _json(http, f"{CIVITAI_API}/models/{m['repo_id']}") or {}
            url = ((meta.get("creator") or {}).get("image")) or ""
        if url:
            got = _download(http, url)
            if got:
                body, ext = got
                rel = f"assets/logos/{hashlib.sha1(key.encode()).hexdigest()[:16]}.{ext}"
                dest = settings.root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(body)
                tmp.replace(dest)
                status, file = "ok", rel
    except Exception as exc:  # noqa: BLE001 - a missing picture must never stop the worker
        log.info("visual %s: %s", key, exc)
        status = "error"
    conn.execute("INSERT INTO visuals(key, file, status, source_url, fetched_at) VALUES (?,?,?,?,?) "
                 "ON CONFLICT(key) DO UPDATE SET file=excluded.file, status=excluded.status, "
                 "source_url=excluded.source_url, fetched_at=excluded.fetched_at",
                 (key, file, status, url, db.now()))
    return key


QUANT_RE = re.compile(r"(?<![A-Za-z0-9])(I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32|FP8|FP16|INT8|INT4|NF4)(?![A-Za-z0-9])", re.I)
PARAMS_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s?([BM])(?![A-Za-z0-9])", re.I)
ACTIVE_RE = re.compile(r"(?<![A-Za-z0-9])A(\d+(?:\.\d+)?)B(?![A-Za-z0-9])", re.I)
FORMATS = {".gguf": "GGUF", ".safetensors": "safetensors", ".sft": "safetensors", ".pth": "PyTorch", ".pt": "PyTorch",
           ".ckpt": "checkpoint", ".onnx": "ONNX", ".bin": "PyTorch"}


def specs(conn, m) -> list[str]:
    """Short spec chips: parameters, active parameters, quantization, context, file format."""
    names = [r["relpath"] for r in conn.execute(
        "SELECT f.relpath FROM files f JOIN revisions r ON r.id=f.revision_id WHERE r.model_id=? AND r.status='present' "
        "ORDER BY f.size DESC LIMIT 6", (m["id"],))]
    weights = [n for n in names if PurePosixPath(n).suffix.lower() in FORMATS]
    hay = " ".join([m["name"], m["repo_id"]] + [PurePosixPath(n).name for n in weights[:1]])
    out = []
    params = (m["params"] or "").strip()
    if not params and (p := PARAMS_RE.search(m["name"])):
        params = f"{p.group(1)}{p.group(2).upper()}"
    if params:
        out.append(params if params[-1:].isalpha() else f"{params}B")
    active = (m["active_params"] or "").strip()
    if not active and (a := ACTIVE_RE.search(hay)):
        active = f"{a.group(1)}B"
    if active:
        out.append(f"{active} active")
    quant = (m["quant"] or "").strip()
    if not quant and weights and (q := QUANT_RE.search(PurePosixPath(weights[0]).stem)):
        quant = q.group(1).upper()
    if quant:
        out.append(quant)
    ctx = (m["context_len"] or "").strip()
    if ctx:
        out.append(f"{ctx} context" if "context" not in ctx else ctx)
    if weights:
        fmt = FORMATS[PurePosixPath(weights[0]).suffix.lower()]
        if fmt not in out:
            out.append(fmt)
    return out[:4]
