"""Tokens for model sources (Hugging Face, Civitai), set without editing files.

An environment variable always wins. Otherwise a token saved here (UI, API, MCP or CLI) is used. Saved tokens live
in the registry database next to everything else in the data folder; they are never shown again, only whether one
is set and its last four characters.
"""
from __future__ import annotations

import os

from . import db

SOURCES = {
    "huggingface": {"attr": "hf_token", "env": "HF_TOKEN", "label": "Hugging Face",
                    "why": "Gated models (Llama, Gemma...) and higher rate limits. A read-only token is enough.",
                    "get": "https://huggingface.co/settings/tokens"},
    "civitai": {"attr": "civitai_token", "env": "CIVITAI_TOKEN", "label": "Civitai",
                "why": "Models that need you to be signed in to download.",
                "get": "https://civitai.com/user/account"},
}


def apply(conn, settings) -> None:
    """Put saved tokens into settings, unless the environment sets them."""
    saved = {r["name"]: r["value"] for r in conn.execute("SELECT name, value FROM source_keys")}
    for name, s in SOURCES.items():
        if os.environ.get(s["env"]):
            continue
        setattr(settings, s["attr"], saved.get(name) or None)


def save(conn, settings, name: str, value: str) -> None:
    if name not in SOURCES:
        raise ValueError(f"unknown source {name!r}; one of {', '.join(SOURCES)}")
    value = (value or "").strip()
    if any(c.isspace() for c in value) or len(value) > 500:
        raise ValueError("that doesn't look like a token")
    if value:
        conn.execute("INSERT INTO source_keys(name, value, set_at) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET "
                     "value=excluded.value, set_at=excluded.set_at", (name, value, db.now()))
        db.event(conn, "source-key", f"{SOURCES[name]['label']} token saved")
    else:
        conn.execute("DELETE FROM source_keys WHERE name=?", (name,))
        db.event(conn, "source-key", f"{SOURCES[name]['label']} token removed")
    apply(conn, settings)


def status(conn, settings) -> list[dict]:
    saved = {r["name"]: r for r in conn.execute("SELECT * FROM source_keys")}
    out = []
    for name, s in SOURCES.items():
        val = getattr(settings, s["attr"]) or ""
        origin = "environment" if os.environ.get(s["env"]) else ("saved" if name in saved else None)
        out.append({"name": name, "label": s["label"], "configured": bool(val), "from": origin,
                    "ends_with": val[-4:] if len(val) >= 12 else None, "set_at": saved[name]["set_at"] if name in saved else None,
                    "why": s["why"], "get_one_at": s["get"], "env": s["env"]})
    return out


def test(settings, http, name: str) -> dict:
    """Ask the source whether the token works. Only Hugging Face has an endpoint for that."""
    s = SOURCES.get(name)
    if s is None:
        raise ValueError(f"unknown source {name!r}")
    token = getattr(settings, s["attr"])
    if not token:
        return {"ok": False, "detail": "no token set"}
    if name != "huggingface":
        return {"ok": None, "detail": "Civitai has no way to check a token; it's used on the next download that needs it"}
    r = http.get("https://huggingface.co/api/whoami-v2", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    if r.status_code == 401:
        return {"ok": False, "detail": "Hugging Face rejected the token"}
    r.raise_for_status()
    d = r.json()
    return {"ok": True, "detail": f"signed in as {d.get('name', '?')}",
            "role": ((d.get("auth") or {}).get("accessToken") or {}).get("role")}
