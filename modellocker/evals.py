"""Which scores a model shows, decided by its eval mode.

published  scores imported from leaderboards and model cards (see benchmarks.py)
local      our own runs on the runner PC; published scores stay visible as reference until a run exists,
           and models too big for the runner fall back to published
off        no scores at all
"""
from __future__ import annotations

from .config import EVAL_MODES

LABEL = {"published": "Published scores", "local": "Local evals", "off": "Evals off"}


def effective(model_mode: str, default: str) -> str:
    return model_mode if model_mode in EVAL_MODES else default


def resolve(model_mode: str, default: str, fit_level: str, published: list | None,
            local: list | None = None) -> dict:
    """Return {mode, inherited, rows, note} for one model. rows are what the UI shows."""
    mode = effective(model_mode, default)
    out = {"mode": mode, "inherited": model_mode not in EVAL_MODES, "rows": [], "note": "", "local": False}
    if mode == "off":
        out["note"] = "evals off for this model"
        return out
    if mode == "local":
        if local:
            out.update(rows=local, local=True)
            return out
        if fit_level == "no":
            out["note"] = "too big to evaluate on the runner; showing published scores"
        elif fit_level == "unknown":
            out["note"] = "local eval waits for a download; showing published scores"
        else:
            out["note"] = "local eval not run yet; showing published scores"
    out["rows"] = published or []
    return out
