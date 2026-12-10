"""Settings, read once from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

CATEGORIES = [
    "llm/general", "llm/coding", "llm/reasoning", "llm/base", "llm/vision",
    "image/checkpoints", "image/loras", "image/controlnets", "image/vae", "image/text-encoders",
    "image/upscalers", "video", "audio/speech-to-text", "audio/text-to-speech", "audio/music",
    "3d", "embeddings", "rerankers", "translation", "computer-vision", "other",
]

STATUSES = [
    "discovered", "approved", "downloading", "quarantined", "testing",
    "active", "retained", "archived", "prune-candidate",
]

VARIANTS = ["", "base", "instruct", "reasoning", "distilled", "low-refusal", "finetune", "quantized"]

# How a model gets scores: "published" = imported from leaderboards / model cards,
# "local" = run our own evals on the runner PC (falls back to published if it won't fit), "off" = none.
EVAL_MODES = ["published", "local", "off"]

TOP_DIRS = ["models", "staging", "quarantine", "manifests", "reports", "evaluations", "workflows", "runtimes"]


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _ollama(raw: str) -> dict[str, str]:
    from .ollama import parse_targets
    return parse_targets(raw)


def _scopes(raw: str) -> list[str]:
    out = [s.strip().lower() for s in raw.split(",") if s.strip()]
    bad = [s for s in out if s not in ("read", "queue", "mutate")]
    if bad:
        raise ValueError(f"AI_LIBRARY_ANON_SCOPES: unknown scope(s) {bad}; use read, queue, mutate")
    return out


def _choice(name: str, allowed: list[str], default: str) -> str:
    raw = os.environ.get(name, "").strip().lower() or default
    if raw not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)} (got {raw!r})")
    return raw


@dataclass
class Settings:
    root: Path
    db_path: Path
    cap_bytes: int = 1000 * 10**9
    keep_revisions: int = 2
    hf_token: str | None = None
    civitai_token: str | None = None
    notify_url: str | None = None
    watch_authors: list[str] = field(default_factory=list)
    watch_interval_hours: int = 24 * 7
    public_host: str | None = None
    evals: str = "published"              # default eval mode; a model can override it
    runner_name: str = "your PC"          # the machine models are meant to run on
    runner_vram_gb: float = 12.8
    runner_ram_gb: float = 64.0
    ollama_targets: dict[str, str] = field(default_factory=dict)   # name -> Ollama base URL
    public_url: str | None = None          # base URL other machines use to reach this app
    anon_scopes: list[str] = field(default_factory=lambda: ["read"])   # agent scopes without an API key

    @classmethod
    def from_env(cls) -> "Settings":
        authors = [a.strip() for a in os.environ.get("AI_LIBRARY_WATCH_AUTHORS", "").split(",") if a.strip()]
        return cls(
            root=Path(os.environ.get("AI_LIBRARY_ROOT", "/library")),
            db_path=Path(os.environ.get("AI_LIBRARY_DB", "/data/registry.sqlite3")),
            cap_bytes=_int("AI_LIBRARY_CAP_GB", 1000) * 10**9,
            keep_revisions=_int("AI_LIBRARY_KEEP_REVISIONS", 2),
            hf_token=os.environ.get("HF_TOKEN") or None,
            civitai_token=os.environ.get("CIVITAI_TOKEN") or None,
            notify_url=os.environ.get("AI_LIBRARY_NOTIFY_URL") or None,
            watch_authors=authors,
            watch_interval_hours=_int("AI_LIBRARY_WATCH_HOURS", 24 * 7),
            public_host=os.environ.get("AI_LIBRARY_PUBLIC_HOST") or None,
            evals=_choice("AI_LIBRARY_EVALS", EVAL_MODES, "published"),
            runner_name=os.environ.get("AI_LIBRARY_RUNNER_NAME", "").strip() or "your PC",
            runner_vram_gb=_float("AI_LIBRARY_RUNNER_VRAM_GB", 12.8),
            runner_ram_gb=_float("AI_LIBRARY_RUNNER_RAM_GB", 64.0),
            ollama_targets=_ollama(os.environ.get("AI_LIBRARY_OLLAMA", "")),
            public_url=(os.environ.get("AI_LIBRARY_PUBLIC_URL") or "").rstrip("/") or None,
            anon_scopes=_scopes(os.environ.get("AI_LIBRARY_ANON_SCOPES", "read")),
        )

    def ensure_dirs(self) -> None:
        for d in TOP_DIRS:
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
