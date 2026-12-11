"""Will a model run on the runner PC (default: 12 GB GPU, 64 GB RAM)? Rough, size-based estimate.

gpu      whole model in VRAM: full speed
offload  part of it in system RAM: runs, slower (fine for MoE LLMs; ComfyUI does this for big image models)
no       too big for this PC: archive copy for future hardware
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .fetch import is_weight

OS_RESERVE_GB = 12.0          # leave room for the OS, browser, ComfyUI/Ollama themselves


@dataclass(frozen=True)
class Runner:
    name: str = "your PC"
    vram_gb: float = 12.8     # a "12 GB" card = 12.8e9 bytes; file sizes below are in 1e9 bytes too
    ram_gb: float = 64.0

    @property
    def ram_usable_gb(self) -> float:
        return max(0.0, self.ram_gb - OS_RESERVE_GB)


DEFAULT = Runner()
LLM_OVERHEAD_GB = 1.0         # KV cache at modest context (8-16k)
SHARD = re.compile(r"-\d{5}-of-\d{5}(?=\.)")
LLM_HELPERS = re.compile(r"(?i)mmproj|imatrix|dspark|engram")
MEDIA_HELPERS = re.compile(r"(?i)mmproj|(^|/)(vae|text_encoder|tokenizer)|_vae|vae_|(^|/)ae\.|clip_l|t5xxl|umt5|qwen_?\d[\w.]*_?\d+b")


def variants(files: Iterable[tuple[str, int]], category: str = "") -> dict[str, int]:
    """Main weight variants (shards summed), helper files such as mmproj/VAE/text encoders left out."""
    out: dict[str, int] = {}
    for path, size in files:
        helpers = LLM_HELPERS if category.startswith("llm") else MEDIA_HELPERS
        if not is_weight(path) or helpers.search(path):
            continue
        key = SHARD.sub("", path)
        out[key] = out.get(key, 0) + int(size or 0)
    return out


def level_for(category: str, gb: float, runner: Runner = DEFAULT) -> str:
    need = gb * 1.05 + (LLM_OVERHEAD_GB if category.startswith("llm") else 0.5)
    if need <= runner.vram_gb:
        return "gpu"
    if need <= runner.vram_gb + runner.ram_usable_gb:
        return "offload"
    return "no"


RANK = {"gpu": 2, "offload": 1, "no": 0}
TEXT = {"gpu": "fits in the GPU (full speed)", "offload": "runs with part in system RAM (slower)",
        "no": "too big for this PC (archive copy)"}


def assess(category: str, files: Iterable[tuple[str, int]] = (), est_gb: float | None = None,
           runner: Runner = DEFAULT) -> dict:
    vs = variants(files, category)
    if not vs and est_gb:
        vs = {"estimate from the verified list": int(est_gb * 1e9)}
    if not vs:
        return {"level": "unknown", "mark": "?", "tip": f"{runner.name}: not downloaded yet, size unknown"}
    rows = sorted(((p, s, level_for(category, s / 1e9, runner)) for p, s in vs.items()), key=lambda r: (-RANK[r[2]], -r[1]))
    best = rows[0][2]
    head = (f"{runner.name} ({runner.vram_gb:g} GB VRAM, {runner.ram_gb:g} GB RAM): "
            + {"gpu": "yes, fast", "offload": "yes, slower", "no": "no"}[best])
    lines = [f"{p.rsplit('/', 1)[-1]}: {s / 1e9:.1f} GB, {TEXT[lv]}" for p, s, lv in rows[:6]]
    return {"level": best, "mark": "✗" if best == "no" else "✓", "tip": "\n".join([head, *lines])}
