"""Will a model run on a machine, and roughly how fast? A size-based estimate, not a benchmark.

gpu      the whole model sits in GPU memory: full speed
offload  part of it sits in system RAM: runs, slower (fine for MoE LLMs; ComfyUI does this for big image models)
no       too big for this machine: an archive copy for future hardware

Several GPUs: language models are split across all of them by memory (what Ollama, llama.cpp and vLLM do). Image,
video and audio models run on one GPU (ComfyUI and most pipelines), so only the largest card counts for them.

Speed: generating a token reads every active weight once, so tokens/s is about memory bandwidth / bytes read per
token. Each GPU reads its share at its own bandwidth and the RAM share at RAM bandwidth; a mixture-of-experts model
reads only its active experts. Real engines reach roughly two thirds of the theoretical figure.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from .fetch import is_weight

OS_RESERVE_GB = 12.0          # leave room for the OS, browser, ComfyUI/Ollama themselves
SELF_RESERVE_GB = 2.0     # ModelLocker on the same computer: ~0.2 GB idle, up to ~2 GB while downloading
PER_GPU_RESERVE_GB = 0.3      # each extra card in a split keeps its own context and buffers
EFFICIENCY = 0.65             # share of theoretical bandwidth real engines reach
RAM_BW_GUESS = 60.0           # GB/s, dual-channel DDR4/DDR5 desktop, when nothing better is known
TOKEN_OVERHEAD_S = 0.004      # per token: kernel launches, sampling; what caps small and MoE models
MOE_READ = 1.6                # MoE reads more than its active experts: attention, shared experts, routing

# Common cards: (name, memory GB, bandwidth GB/s). Matched by name; reported memory always wins.
KNOWN_GPUS: list[tuple[str, float, float]] = [
    ("RTX 5090", 32, 1792), ("RTX 5080", 16, 960), ("RTX 5070 Ti", 16, 896), ("RTX 5070", 12, 672),
    ("RTX 5060 Ti", 16, 448), ("RTX 5060", 8, 448),
    ("RTX 4090", 24, 1008), ("RTX 4080 SUPER", 16, 736), ("RTX 4080", 16, 717), ("RTX 4070 Ti SUPER", 16, 672),
    ("RTX 4070 Ti", 12, 504), ("RTX 4070 SUPER", 12, 504), ("RTX 4070", 12, 504), ("RTX 4060 Ti", 16, 288),
    ("RTX 4060", 8, 272),
    ("RTX 3090 Ti", 24, 1008), ("RTX 3090", 24, 936), ("RTX 3080 Ti", 12, 912), ("RTX 3080", 10, 760),
    ("RTX 3070 Ti", 8, 608), ("RTX 3070", 8, 448), ("RTX 3060 Ti", 8, 448), ("RTX 3060", 12, 360),
    ("RTX 2080 Ti", 11, 616), ("TITAN RTX", 24, 672),
    ("RTX PRO 6000", 96, 1792), ("RTX 6000 Ada", 48, 960), ("RTX A6000", 48, 768), ("RTX A5000", 24, 768),
    ("RTX A4000", 16, 448), ("L40S", 48, 864), ("L4", 24, 300), ("A100 80GB", 80, 2039), ("A100", 40, 1555),
    ("H100", 80, 3350), ("H200", 141, 4800), ("Tesla V100", 32, 900), ("Tesla P40", 24, 347), ("Tesla T4", 16, 320),
    ("RX 9070 XT", 16, 640), ("RX 9070", 16, 640), ("RX 7900 XTX", 24, 960), ("RX 7900 XT", 20, 800),
    ("RX 7900 GRE", 16, 576), ("RX 7800 XT", 16, 624), ("RX 7600 XT", 16, 288), ("RX 6900 XT", 16, 512),
    ("RX 6800 XT", 16, 512), ("Radeon Pro W7900", 48, 864), ("Instinct MI300X", 192, 5300),
    ("Arc B580", 12, 456), ("Arc A770", 16, 560), ("Arc A750", 8, 512),
    # unified memory: the memory figure is the usual GPU share; the real one comes from the machine's RAM
    ("M4 Max", 0, 546), ("M4 Pro", 0, 273), ("M4", 0, 120), ("M3 Ultra", 0, 819), ("M3 Max", 0, 400),
    ("M3 Pro", 0, 150), ("M3", 0, 100), ("M2 Ultra", 0, 800), ("M2 Max", 0, 400), ("M2 Pro", 0, 200),
    ("M2", 0, 100), ("M1 Ultra", 0, 800), ("M1 Max", 0, 400), ("M1 Pro", 0, 200), ("M1", 0, 68),
    ("DGX Spark", 0, 273), ("GB10", 0, 273), ("Ryzen AI Max", 0, 256),
]
RAM_KINDS = {"": ("Don't know", RAM_BW_GUESS), "ddr4": ("DDR4, two channels", 50.0),
             "ddr5": ("DDR5, two channels", 80.0), "ddr5-4": ("DDR5, four channels (workstation)", 160.0),
             "server": ("Server, eight or more channels", 300.0)}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def known_gpu(name: str) -> tuple[str, float, float] | None:
    """The table entry whose name appears in `name` (longest match wins: 'RTX 4070 Ti SUPER' before 'RTX 4070')."""
    n = f" {_norm(name)} "
    hits = [g for g in KNOWN_GPUS if f" {_norm(g[0])} " in n]
    return max(hits, key=lambda g: len(g[0])) if hits else None


@dataclass(frozen=True)
class Gpu:
    name: str = ""
    vram_gb: float = 0.0
    bw: float = 0.0           # GB/s; 0 = unknown

    @property
    def label(self) -> str:
        return self.name or "GPU"


@dataclass(frozen=True)
class Runner:
    name: str = "your PC"
    vram_gb: float = 12.8     # a "12 GB" card = 12.8e9 bytes; file sizes below are in 1e9 bytes too
    ram_gb: float = 64.0
    gpus: tuple[Gpu, ...] = field(default=())
    ram_bw: float = 0.0       # GB/s; 0 = unknown (a typical desktop is assumed)
    unified: bool = False     # the GPU shares system memory (Apple silicon, DGX Spark, Ryzen AI Max)
    reserve_gb: float = 0.0   # RAM held back on top of the OS: ModelLocker itself, when it runs on this computer

    def cards(self) -> tuple[Gpu, ...]:
        if self.gpus:
            return self.gpus
        return (Gpu("GPU", self.vram_gb, 0.0),) if self.vram_gb > 0 else ()

    @property
    def ram_usable_gb(self) -> float:
        return max(0.0, self.ram_gb - OS_RESERVE_GB - self.reserve_gb)

    @property
    def spill_gb(self) -> float:
        """RAM a model can spill into. Unified memory is one pool: the GPU share is already counted."""
        return max(0.0, self.ram_usable_gb - self.vram_gb) if self.unified else self.ram_usable_gb

    @property
    def ram_speed(self) -> float:
        return self.ram_bw or RAM_BW_GUESS


DEFAULT = Runner()
LLM_OVERHEAD_GB = 1.0         # KV cache at modest context (8-16k)
SHARD = re.compile(r"-\d{5}-of-\d{5}(?=\.)")
LLM_HELPERS = re.compile(r"(?i)mmproj|imatrix|dspark|engram")
MEDIA_HELPERS = re.compile(r"(?i)mmproj|(^|/)(vae|text_encoder|tokenizer)|_vae|vae_|(^|/)ae\.|clip_l|t5xxl|umt5|qwen_?\d[\w.]*_?\d+b")
_B = r"(\d+(?:\.\d+)?)\s?B"
TOTAL_RE = re.compile(r"(?<![A-Za-z0-9.])" + _B + r"(?![A-Za-z0-9])", re.I)
ACTIVE_RE = re.compile(r"(?<![A-Za-z0-9])A" + _B + r"(?![A-Za-z0-9])", re.I)


def active_ratio(params: str = "", active: str = "", name: str = "") -> float:
    """Share of weights read per token: active/total for mixture-of-experts models, else 1."""
    t = TOTAL_RE.search(params or "") or TOTAL_RE.search(name or "")
    a = TOTAL_RE.search(active or "") or ACTIVE_RE.search(name or "")
    if t and a:
        total, act = float(t.group(1)), float(a.group(1))
        if 0 < act < total:
            return act / total
    return 1.0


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


def splits(category: str) -> bool:
    """Does this kind of model spread over several GPUs?"""
    return category.startswith("llm") or category.startswith(("embeddings", "rerankers", "translation"))


def place(category: str, gb: float, runner: Runner = DEFAULT, ratio: float = 1.0) -> dict:
    """Where a model of `gb` would sit on `runner`, and a rough speed.

    -> {level, parts: [{label, gb, cap}] per GPU used, ram: GB in system RAM, spill: RAM it may use, gpus_used,
        tps (language models, or None), need, one_gpu (several cards but this kind of model uses one)}
    """
    need = gb * 1.05 + (LLM_OVERHEAD_GB if category.startswith("llm") else 0.5)
    cards = runner.cards()
    pool = list(cards) if splits(category) else ([max(cards, key=lambda g: g.vram_gb)] if cards else [])
    pool = [g for g in pool if g.vram_gb > 0]
    total = sum(g.vram_gb for g in pool)
    cap = max(0.0, total - PER_GPU_RESERVE_GB * max(0, len(pool) - 1))
    on_gpu = min(need, cap)
    ram = max(0.0, need - on_gpu)
    if ram <= 0.001:
        level = "gpu"
    elif ram <= runner.spill_gb:
        level = "offload"
    else:
        level = "no"
    # llama.cpp splits by each card's share of the memory; a single-GPU pipeline uses one card
    parts = [{"label": g.label, "gb": round(on_gpu * g.vram_gb / total, 2), "cap": g.vram_gb} for g in pool] if total else []
    used = len([p for p in parts if p["gb"] > 0.01])
    tps = None
    if category.startswith("llm") and level != "no" and all(g.bw for g in pool):
        read = gb * (1.0 if ratio >= 1 else min(1.0, ratio * MOE_READ + 0.02))     # GB read per token
        secs = sum(p["gb"] / need * read / g.bw for p, g in zip(parts, pool)) + ram / need * read / runner.ram_speed
        tps = 1 / (secs / EFFICIENCY + TOKEN_OVERHEAD_S) if secs > 0 else None
    return {"level": level, "parts": parts, "ram": round(ram, 2), "gpus_used": used, "tps": tps,
            "spill": round(runner.spill_gb, 1), "ram_bw_known": bool(runner.ram_bw),
            "need": round(need, 2), "pool": round(cap, 2), "one_gpu": not splits(category) and len(cards) > 1}


def level_for(category: str, gb: float, runner: Runner = DEFAULT) -> str:
    return place(category, gb, runner)["level"]


RANK = {"gpu": 2, "offload": 1, "no": 0}


def speed_text(tps: float | None) -> str:
    if tps is None:
        return ""
    if tps >= 100:
        return f"~{round(tps, -1):.0f} tok/s"
    if tps >= 10:
        return f"~{tps:.0f} tok/s"
    return f"~{tps:.1f} tok/s"


def describe(p: dict) -> str:
    gpus = "one GPU" if p["one_gpu"] else (f"{p['gpus_used']} GPUs" if p["gpus_used"] > 1 else "the GPU")
    if p["level"] == "gpu":
        text = f"fits in {gpus} (full speed)"
    elif p["level"] == "offload":
        text = (f"runs with {p['ram']:.1f} GB in system RAM (slower)" if p["gpus_used"]
                else "runs on the CPU from system RAM (slow)")
        if p["one_gpu"] and p["gpus_used"]:
            text = f"runs on one GPU with {p['ram']:.1f} GB in system RAM (slower)"
    else:
        text = "too big for this machine (archive copy)"
    s = speed_text(p["tps"])
    return f"{text}, {s}" if s else text


def assess(category: str, files: Iterable[tuple[str, int]] = (), est_gb: float | None = None,
           runner: Runner = DEFAULT, ratio: float = 1.0) -> dict:
    vs = variants(files, category)
    if not vs and est_gb:
        vs = {"estimate from the verified list": int(est_gb * 1e9)}
    if not vs:
        return {"level": "unknown", "mark": "?", "tip": f"{runner.name}: not downloaded yet, size unknown",
                "place": None, "speed": "", "file": "", "gb": 0.0}
    rows = sorted(((p, s, place(category, s / 1e9, runner, ratio)) for p, s in vs.items()),
                  key=lambda r: (-RANK[r[2]["level"]], -r[1]))
    path, size, best = rows[0]
    head = (f"{runner.name} ({machine_text(runner)}): "
            + {"gpu": "yes, fast", "offload": "yes, slower", "no": "no"}[best["level"]])
    lines = [f"{p.rsplit('/', 1)[-1]}: {s / 1e9:.1f} GB, {describe(pl)}" for p, s, pl in rows[:6]]
    return {"level": best["level"], "mark": "✗" if best["level"] == "no" else "✓", "tip": "\n".join([head, *lines]),
            "place": best, "speed": speed_text(best["tps"]), "file": path.rsplit("/", 1)[-1], "gb": size / 1e9}


def machine_text(r: Runner) -> str:
    cards = r.cards()
    if r.unified:
        gpu = f"{r.vram_gb:g} GB unified"
    elif len(cards) > 1:
        gpu = f"{len(cards)} GPUs, {sum(g.vram_gb for g in cards):g} GB VRAM"
    elif cards:
        gpu = f"{cards[0].vram_gb:g} GB VRAM"
    else:
        gpu = "no GPU"
    return f"{gpu}, {r.ram_gb:g} GB RAM"
