"""Hand models to other machines: stable URLs per alias, and which file of a revision is "the model"."""
from __future__ import annotations

from pathlib import PurePosixPath
import re
from typing import Iterable

from . import fit
from .fetch import is_weight

FIRST_SHARD = re.compile(r"-0*1-of-\d{5}(?=\.)")
ANY_SHARD = re.compile(r"-\d{5}-of-\d{5}(?=\.)")
PROJECTOR = re.compile(r"(?i)mmproj")
QUANT = re.compile(r"(?i)(?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32|MXFP4(?:_MOE)?|TQ\d_\d)(?=[-.])")
GGUF_EXTRA = re.compile(r"(?i)mmproj|imatrix|(^|[/_-])mtp[-_.]|draft|dspark|engram")


def quant_of(path: str) -> str:
    m = QUANT.search(PurePosixPath(path).name)
    return m.group(0) if m else ""


def is_helper(category: str, path: str) -> bool:
    helpers = fit.LLM_HELPERS if category.startswith("llm") else fit.MEDIA_HELPERS
    return bool(helpers.search(path))


def gguf_variants(category: str, files: Iterable[tuple[str, int]]) -> list[dict]:
    """Archived GGUF quants in a revision (shards summed, helper/projector files excluded), smallest first."""
    groups: dict[str, list[tuple[str, int]]] = {}
    for p, s in files:
        if p.lower().endswith(".gguf") and not GGUF_EXTRA.search(p) and not is_helper(category, p):
            groups.setdefault(fit.SHARD.sub("", p), []).append((p, int(s or 0)))
    raw = []
    for key, members in groups.items():
        paths = sorted(p for p, _ in members)
        shard1 = [p for p in paths if FIRST_SHARD.search(p)]
        main = (shard1 or paths)[0]
        q = quant_of(key)
        folder = key.rsplit("/", 1)[0] if "/" in key else ""
        size = sum(s for _, s in members)
        sharded = is_sharded(main)
        raw.append({"key": key, "q": q, "folder": folder, "main": main, "files": paths,
                    "size": size, "shards": len(paths), "sharded": sharded, "ollama_ok": not sharded})
    q_counts: dict[str, int] = {}
    for r in raw:
        if r["q"]:
            q_counts[r["q"].lower()] = q_counts.get(r["q"].lower(), 0) + 1
    out = []
    for r in sorted(raw, key=lambda x: (x["size"], x["key"])):
        stem = PurePosixPath(r["key"]).stem
        if r["q"] and q_counts.get(r["q"].lower(), 0) == 1:
            label = r["q"]
            tag = r["q"]
        elif r["q"] and r["folder"]:
            label = f"{r['q']} ({r['folder']}/)"
            tag = f"{r['folder'].replace('/', '-')}-{r['q']}"
        else:
            label = r["q"] or stem
            tag = stem
        out.append({"key": r["key"], "label": label, "tag": tag, "main": r["main"], "files": r["files"],
                    "size": r["size"], "shards": r["shards"], "sharded": r["sharded"], "ollama_ok": r["ollama_ok"]})
    return out


def primary_file(category: str, files: Iterable[tuple[str, int]], quant: str = "") -> str | None:
    """The file a runtime should load: a requested quant when given, else the largest main weight variant
    (GGUF first). For a sharded GGUF that is shard 1; llama.cpp finds the others next to it."""
    files = list(files)
    want = (quant or "").strip()
    if want:
        low = want.lower()
        gvs = gguf_variants(category, files)
        for v in gvs:
            names = {v["label"].lower(), v["tag"].lower(), v["key"].lower(), v["main"].lower(),
                     PurePosixPath(v["main"]).name.lower(), PurePosixPath(v["key"]).name.lower()}
            if low in names:
                return v["main"]
        partial = [v for v in gvs if low in v["key"].lower() or low in PurePosixPath(v["main"]).name.lower()
                   or low in v["label"].lower()]
        if partial:
            return max(partial, key=lambda v: v["size"])["main"]
        return None
    vs = fit.variants(files, category)
    if not vs:
        return None
    best = max(vs, key=lambda k: (k.lower().endswith(".gguf"), vs[k]))
    candidates = [p for p, _ in files if is_weight(p) and not is_helper(category, p)
                  and fit.SHARD.sub("", p) == best]
    shard1 = [p for p in candidates if FIRST_SHARD.search(p)]
    return (shard1 or sorted(candidates))[0] if candidates else None


def projector_file(files: Iterable[tuple[str, int]]) -> str | None:
    """The vision projector (mmproj) GGUF that goes with a multimodal LLM, if the revision has one."""
    found = sorted(p for p, _ in files if p.lower().endswith(".gguf") and PROJECTOR.search(p))
    return found[0] if found else None


def is_sharded(path: str) -> bool:
    return bool(ANY_SHARD.search(path))


def resolve_alias(conn, name: str, profile: str = "default"):
    return conn.execute(
        "SELECT r.*, a.quant AS alias_quant, m.category, m.name AS model_name, m.key AS model_key FROM aliases a "
        "JOIN revisions r ON r.id=a.revision_id JOIN models m ON m.id=r.model_id "
        "WHERE a.name=? AND a.profile=? AND r.status='present'", (name.lower(), profile.lower() or "default")).fetchone()


def revision_files(conn, rev_id: int) -> list[tuple[str, int]]:
    return [(f["relpath"], f["size"]) for f in
            conn.execute("SELECT relpath, size FROM files WHERE revision_id=? ORDER BY relpath", (rev_id,))]
