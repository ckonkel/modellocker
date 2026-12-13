"""Queue the verified seed list: add each entry at its pinned revision and queue its download.

python -m modellocker.seed_import seed/starter-list.verified.json            # dry run, prints the plan
python -m modellocker.seed_import seed/starter-list.verified.json --apply    # writes to the registry

Entries already downloaded at the same revision, or already queued, are skipped. Gated repos are skipped
unless --include-gated (accept their terms on huggingface.co with the token's account first).
The worker picks queued jobs up in id order, so the queue order below is the download order.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db
from .config import Settings

TIER_ORDER = ["llm-gpu", "llm-offload", "image", "other", "video", "llm-archive"]   # small, useful things first
FIRST: list[str] = []   # sources to download before everything else


def order(entries: list[dict]) -> list[dict]:
    def key(e):
        first = FIRST.index(e["source"]) if e["source"] in FIRST else len(FIRST)
        tier = TIER_ORDER.index(e["tier"]) if e["tier"] in TIER_ORDER else len(TIER_ORDER)
        return (first, tier)
    return sorted(entries, key=key)   # stable: list order within a tier


def split_source(e: dict) -> tuple[str, str, str, str]:
    """-> (source, repo_id, key, requested_revision)"""
    s = e["source"]
    if s.startswith("civitai:"):
        _, model_id, version = s.split(":")
        return "civitai", model_id, f"civitai:{model_id}", version
    return "hf", s, f"hf:{s}", e["revision"]


def plan(conn, entries: list[dict], include_gated: bool = False) -> list[tuple[dict, str]]:
    out = []
    for e in order(entries):
        source, repo_id, key, rev = split_source(e)
        stored_rev = f"v{rev}" if source == "civitai" else rev
        m = conn.execute("SELECT id FROM models WHERE key=?", (key,)).fetchone()
        if e.get("gated") and not include_gated:
            out.append((e, f"skip: gated ({e['gated']})"))
        elif m and conn.execute("SELECT 1 FROM revisions WHERE model_id=? AND revision=? AND status!='deleted'",
                                (m["id"], stored_rev)).fetchone():
            out.append((e, "skip: already downloaded"))
        elif m and conn.execute("SELECT 1 FROM jobs WHERE model_id=? AND kind='download' AND status IN "
                                "('queued','running')", (m["id"],)).fetchone():
            out.append((e, "skip: already queued"))
        else:
            out.append((e, "queue"))
    return out


def apply(conn, root: Path, planned: list[tuple[dict, str]], auto_update: bool = False) -> int:
    n = 0
    for e, action in planned:
        if action != "queue":
            continue
        source, repo_id, key, rev = split_source(e)
        patterns = ", ".join(e.get("patterns") or [])
        est = f"{e.get('size', 0) / 1e9:.1f}"   # until downloaded: the Runs-here column estimates from this
        m = conn.execute("SELECT id FROM models WHERE key=?", (key,)).fetchone()
        if m:
            conn.execute("UPDATE models SET category=?, include_patterns=?, track=1, "
                         "est_memory=CASE WHEN est_memory='' THEN ? ELSE est_memory END, "
                         "status=CASE WHEN status='discovered' THEN 'approved' ELSE status END WHERE id=?",
                         (e["category"], patterns, est, m["id"]))
            model_id = m["id"]
        else:
            name = repo_id.split("/")[-1] if source == "hf" else f"civitai-{repo_id}"
            cur = conn.execute(
                "INSERT INTO models(key, source, repo_id, name, category, publisher, license, notes, include_patterns, "
                "civitai_version, est_memory, status, auto_update, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (key, source, repo_id, name, e["category"], repo_id.split("/")[0] if source == "hf" else "",
                 e.get("license") or "", e.get("why", ""), patterns, rev if source == "civitai" else "",
                 est, "approved", int(auto_update), db.now()))
            model_id = cur.lastrowid
            db.event(conn, "added", f"{key} (seed list)", model_id)
        conn.execute("INSERT INTO jobs(kind, model_id, revision_id, requested_revision, created_at, updated_at) "
                     "VALUES ('download',?,NULL,?,?,?)", (model_id, rev, db.now(), db.now()))
        n += 1
    db.write_manifest(conn, root)
    return n


def apply_descriptions(conn, root: Path, descriptions: dict[str, str], seed_whys: set[str] = frozenset()) -> int:
    """Set each model's notes to its description, unless someone wrote their own notes."""
    n = 0
    for key, text in descriptions.items():
        m = conn.execute("SELECT id, notes FROM models WHERE key=?", (key,)).fetchone()
        if m and (not m["notes"] or m["notes"] in seed_whys or m["notes"] == text):
            conn.execute("UPDATE models SET notes=? WHERE id=?", (text, m["id"]))
            n += 1
    db.write_manifest(conn, root)
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("verified_list")
    ap.add_argument("--apply", action="store_true", help="write to the registry (default: dry run)")
    ap.add_argument("--include-gated", action="store_true")
    ap.add_argument("--only-tier", action="append", default=[], help="limit to these tiers (repeatable)")
    ap.add_argument("--descriptions", help="JSON {model key: description}; written to notes with --apply")
    a = ap.parse_args(argv)
    entries = json.loads(Path(a.verified_list).read_text(encoding="utf-8"))
    if a.only_tier:
        entries = [e for e in entries if e["tier"] in a.only_tier]
    settings = Settings.from_env()
    conn = db.connect(settings.db_path)
    planned = plan(conn, entries, a.include_gated)
    total = 0
    for e, action in planned:
        gb = e.get("size", 0) / 1e9
        if action == "queue":
            total += gb
        print(f"{action:28} {e['tier']:15} {gb:6.1f} GB  {e['source']}")
    print(f"\n{sum(1 for _, x in planned if x == 'queue')} to queue, {total:.1f} GB")
    if a.apply:
        print(f"queued {apply(conn, settings.root, planned)} download jobs")
        if a.descriptions:
            desc = json.loads(Path(a.descriptions).read_text(encoding="utf-8"))
            whys = {e.get("why", "") for e in entries}
            print(f"descriptions set on {apply_descriptions(conn, settings.root, desc, whys)} models")
    else:
        print("dry run: nothing written (add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
