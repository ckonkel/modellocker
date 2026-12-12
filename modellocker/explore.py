"""Browse Hugging Face from the app: search, see every quant of a repo with its size and whether it fits
the runner, peek inside a GGUF (architecture, parameters, context) before downloading anything."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import db, fit as fitmod, gguf
from .config import CATEGORIES
from .fetch import is_weight

QUANT = re.compile(r"(?i)(?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32|MXFP4(?:_MOE)?|TQ\d_\d)(?=[-.])")
EXTRA = re.compile(r"(?i)mmproj|imatrix|(^|[/_-])mtp[-_.]|draft|dspark|engram")   # not a main model file
SORTS = {"trending": "trending_score", "downloads": "downloads", "likes": "likes", "recent": "last_modified"}
EXPAND = ["downloads", "likes", "pipeline_tag", "lastModified", "gated", "tags", "library_name"]


# ---------- category guess ----------

PIPELINE_CATEGORY = {
    "text-generation": "llm/general", "image-text-to-text": "llm/general", "text2text-generation": "llm/general",
    "any-to-any": "llm/general", "text-to-image": "image/checkpoints", "image-to-image": "image/checkpoints",
    "text-to-video": "video", "image-to-video": "video", "video-to-video": "video",
    "automatic-speech-recognition": "audio/speech-to-text", "text-to-speech": "audio/text-to-speech",
    "text-to-audio": "audio/music", "feature-extraction": "embeddings", "sentence-similarity": "embeddings",
    "text-ranking": "rerankers", "translation": "translation", "image-classification": "computer-vision",
    "object-detection": "computer-vision", "image-segmentation": "computer-vision",
    "depth-estimation": "computer-vision", "image-to-3d": "3d", "text-to-3d": "3d",
}


def guess_category(repo_id: str, pipeline: str | None, tags: list[str] | None) -> str:
    tags = [t.lower() for t in (tags or [])]
    name = repo_id.lower()
    cat = PIPELINE_CATEGORY.get(pipeline or "", "")
    if not cat and "gguf" in tags:
        cat = "llm/general"
    if cat == "llm/general":
        if re.search(r"coder|code|devstral|swe", name):
            cat = "llm/coding"
        elif re.search(r"reason|thinking|-r1\b|qwq", name):
            cat = "llm/reasoning"
    if cat.startswith("image") and ("lora" in tags or "lora" in name):
        cat = "image/loras"
    if cat.startswith("image") and "controlnet" in name:
        cat = "image/controlnets"
    return cat if cat in CATEGORIES else "other"


# ---------- variants (quants) ----------

def quant_of(path: str) -> str:
    m = QUANT.search(PurePosixPath(path).name)
    return m.group(0) if m else ""


def repo_variants(siblings: list[Any], category: str, runner: fitmod.Runner) -> dict:
    """Group a repo's weight files into choices. GGUF repos: one choice per quant (shards summed);
    other repos: one choice, the whole set of weights. Projectors are offered separately."""
    files = [(s.rfilename, int(s.size or 0)) for s in siblings]
    projectors = sorted(((p, s) for p, s in files if p.lower().endswith(".gguf") and "mmproj" in p.lower()),
                        key=lambda ps: ("f16" not in ps[0].lower(), ps[1]))
    ggufs = [(p, s) for p, s in files if p.lower().endswith(".gguf") and not EXTRA.search(p)]
    out = []
    if ggufs:
        groups: dict[str, list[tuple[str, int]]] = {}
        for p, s in ggufs:
            groups.setdefault(fitmod.SHARD.sub("", p), []).append((p, s))
        for key, members in groups.items():
            size = sum(s for _, s in members)
            level = fitmod.level_for(category, size / 1e9, runner)
            first = sorted(p for p, _ in members)[0]
            folder = key.rsplit("/", 1)[0] + "/" if "/" in key else ""
            out.append({"key": key, "label": (quant_of(key) or PurePosixPath(key).name) + (f" ({folder})" if folder else ""), "files": sorted(p for p, _ in members),
                        "first": first, "size": size, "level": level, "shards": len(members)})
        rank = {"gpu": 0, "offload": 1, "no": 2}
        out.sort(key=lambda v: v["size"])
        fitting = [v for v in out if v["level"] == "gpu"]
        best = max(fitting, key=lambda v: v["size"])["key"] if fitting else (
            min(out, key=lambda v: (rank[v["level"]], v["size"]))["key"] if out else "")
        for v in out:
            v["recommended"] = v["key"] == best
        kind = "gguf"
    else:
        weights = [(p, s) for p, s in files if is_weight(p)]
        vs = fitmod.variants(weights, category)
        size = sum(vs.values()) if vs else sum(s for _, s in weights)
        if weights:
            out.append({"key": "*", "label": "All weights", "files": [], "first": "", "size": size,
                        "level": fitmod.level_for(category, max(vs.values(), default=size) / 1e9, runner),
                        "shards": len(weights), "recommended": True})
        kind = "weights"
    return {"kind": kind, "variants": out, "projectors": [{"file": p, "size": s} for p, s in projectors],
            "total": sum(s for _, s in files)}


def include_patterns(variant_files: list[str], projector: str = "") -> str:
    """Exact names keep the selection pinned to what was previewed (no pattern can match a renamed copy)."""
    return ", ".join([*variant_files, *([projector] if projector else [])])


# ---------- GGUF peek over HTTP ranges ----------

class RangeReader:
    """File-like reader over HTTP range requests, enough for gguf.read_header_from: read() and seek(n, 1)."""

    def __init__(self, http: Any, url: str, headers: dict | None = None, chunk: int = 2 << 20, limit: int = 96 << 20):
        self.http, self.url, self.headers = http, url, dict(headers or {})
        self.chunk, self.limit, self.pos = chunk, limit, 0
        self.cache: dict[int, bytes] = {}
        self.fetched = 0

    def _chunk(self, i: int) -> bytes:
        if i not in self.cache:
            start = i * self.chunk
            if start >= self.limit:
                raise gguf.GGUFError("GGUF header is larger than the preview limit")
            r = self.http.get(self.url, headers={**self.headers, "Range": f"bytes={start}-{start + self.chunk - 1}"},
                              follow_redirects=True, timeout=60)
            if r.status_code not in (200, 206):
                raise gguf.GGUFError(f"HTTP {r.status_code} while reading the header")
            data = r.content
            if r.status_code == 200:           # server ignored Range: keep only what we asked for
                data = data[start:start + self.chunk]
            self.cache[i] = data
            self.fetched += len(data)
        return self.cache[i]

    def read(self, n: int) -> bytes:
        out = bytearray()
        while n > 0:
            i, off = divmod(self.pos, self.chunk)
            data = self._chunk(i)[off:off + n]
            if not data:
                break
            out += data
            self.pos += len(data)
            n -= len(data)
        return bytes(out)

    def seek(self, n: int, whence: int = 0) -> int:
        self.pos = self.pos + n if whence == 1 else n
        return self.pos


def peek(conn, http: Any, repo: str, sha: str, filename: str, token: str | None = None,
         endpoint: str = "https://huggingface.co") -> dict:
    key = f"peek:{repo}@{sha}/{filename}"
    cached = db.kv_get(conn, key)
    if cached:
        return json.loads(cached)
    url = f"{endpoint}/{repo}/resolve/{sha}/{quote(filename)}"
    reader = RangeReader(http, url, {"Authorization": f"Bearer {token}"} if token else {})
    try:
        out = gguf.summarize(gguf.read_header_from(reader))
        out["chat_template"] = bool(out.get("chat_template"))
        out["read_bytes"] = reader.fetched
    except Exception as exc:  # noqa: BLE001 - shown to the user
        return {"error": f"{exc.__class__.__name__}: {exc}"}
    db.kv_set(conn, key, json.dumps(out))
    return out


# ---------- search ----------

@dataclass
class Hit:
    id: str
    downloads: int
    likes: int
    pipeline: str
    modified: str
    gated: bool
    gguf: bool
    category: str
    in_library: int | None


def search(conn, api: Any, q: str = "", sort: str = "trending", gguf_only: bool = False, limit: int = 40,
           token: str | None = None) -> list[Hit]:
    kw: dict[str, Any] = {"sort": SORTS.get(sort, "trending_score"), "limit": limit, "token": token, "expand": EXPAND}
    if q:
        kw["search"] = q
    if gguf_only:
        kw["filter"] = "gguf"
    have = {r["repo_id"].lower(): r["id"] for r in conn.execute("SELECT id, repo_id FROM models WHERE source='hf'")}
    out = []
    for info in api.list_models(**kw):
        tags = list(getattr(info, "tags", None) or [])
        mod = getattr(info, "last_modified", None) or getattr(info, "lastModified", None)
        out.append(Hit(info.id, int(getattr(info, "downloads", 0) or 0), int(getattr(info, "likes", 0) or 0),
                       getattr(info, "pipeline_tag", "") or "", str(mod or "")[:10], bool(getattr(info, "gated", False)),
                       "gguf" in [t.lower() for t in tags], guess_category(info.id, getattr(info, "pipeline_tag", ""), tags),
                       have.get(info.id.lower())))
    return out


def repo_detail(conn, api: Any, repo: str, runner: fitmod.Runner, token: str | None = None,
                category: str = "") -> dict:
    info = api.model_info(repo, files_metadata=True, token=token)
    tags = list(getattr(info, "tags", None) or [])
    cat = category if category in CATEGORIES else guess_category(repo, getattr(info, "pipeline_tag", ""), tags)
    card = getattr(info, "card_data", None)
    lic = card.get("license") if hasattr(card, "get") else getattr(card, "license", "") if card else ""
    m = conn.execute("SELECT id FROM models WHERE source='hf' AND lower(repo_id)=lower(?)", (repo,)).fetchone()
    return {"repo": info.id if getattr(info, "id", None) else repo, "sha": info.sha, "category": cat,
            "pipeline": getattr(info, "pipeline_tag", "") or "", "license": lic or "", "gated": bool(getattr(info, "gated", False)),
            "downloads": int(getattr(info, "downloads", 0) or 0), "likes": int(getattr(info, "likes", 0) or 0),
            "tags": tags[:20], "in_library": m["id"] if m else None,
            **repo_variants(list(info.siblings or []), cat, runner)}


def router(conn, settings, render: Callable, runner: fitmod.Runner | Callable, api_factory: Callable,
           http_factory: Callable):
    """`runner` is a Runner, or a function of the request that returns the machine to show fit marks for."""
    r = APIRouter()
    runner_for = runner if callable(runner) else (lambda _request=None: runner)
    state: dict[str, Any] = {}

    def api():
        if "api" not in state:
            state["api"] = api_factory()
        return state["api"]

    def http():
        if "http" not in state:
            state["http"] = http_factory()
        return state["http"]

    @r.get("/explore", response_class=HTMLResponse)
    def explore(request: Request, q: str = "", sort: str = "trending", gguf_only: str = "1"):
        error, hits = "", []
        try:
            hits = search(conn, api(), q, sort, gguf_only == "1", token=settings.hf_token)
        except Exception as exc:  # noqa: BLE001
            error = f"Hugging Face search failed: {exc.__class__.__name__}: {exc}"
        return render(request, "explore.html", hits=hits, q=q, sort=sort, gguf_only=gguf_only == "1", error=error)

    @r.get("/explore/{org}/{name}", response_class=HTMLResponse)
    def explore_repo(request: Request, org: str, name: str, category: str = "", peek_file: str = ""):
        repo = f"{org}/{name}"
        try:
            d = repo_detail(conn, api(), repo, runner_for(request), settings.hf_token, category)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(404, f"{repo}: {exc.__class__.__name__}") from exc
        pk = None
        target = peek_file or next((v["first"] for v in d["variants"] if v.get("recommended") and v["first"]), "")
        if target and target.lower().endswith(".gguf"):
            pk = peek(conn, http(), d["repo"], d["sha"], target, settings.hf_token)
        return render(request, "explore_repo.html", d=d, peek=pk, peek_file=target, HF_TOKEN_SET=bool(settings.hf_token))

    @r.get("/api/explore")
    def api_explore(q: str = "", sort: str = "trending", gguf_only: bool = False):
        return [h.__dict__ for h in search(conn, api(), q, sort, gguf_only, token=settings.hf_token)]

    @r.get("/api/explore/{org}/{name}")
    def api_explore_repo(request: Request, org: str, name: str, peek_file: str = ""):
        d = repo_detail(conn, api(), f"{org}/{name}", runner_for(request), settings.hf_token)
        if peek_file:
            d["peek"] = peek(conn, http(), d["repo"], d["sha"], peek_file, settings.hf_token)
        return d

    return r
