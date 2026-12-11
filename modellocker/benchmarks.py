"""Published benchmark scores (leaderboards, model cards), shown next to each model with a link to the source.

python -m modellocker.benchmarks seed/benchmarks.json            # dry run
python -m modellocker.benchmarks seed/benchmarks.json --apply    # replace the scores of every model in the file

File shape: {"hf:org/repo": [{"name", "value", "source", "url", "self_reported", "basis"}, ...], ...}
These describe the upstream model at full precision, not the quantized file in the library.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from . import db
from .config import Settings

MAX_PER_MODEL = 3


def clean(entries: list[dict]) -> list[dict]:
    out = []
    for e in entries[:MAX_PER_MODEL]:
        name, value, url = str(e.get("name", "")).strip(), str(e.get("value", "")).strip(), str(e.get("url", "")).strip()
        if not name or not value:
            continue
        if url and urlparse(url).scheme not in ("http", "https"):
            raise ValueError(f"bad url {url!r}")
        out.append({"name": name, "value": value, "source": str(e.get("source", "")).strip(), "url": url,
                    "self_reported": 1 if e.get("self_reported") else 0, "basis": str(e.get("basis", "")).strip()})
    return out


def apply(conn, root: Path, data: dict[str, list[dict]]) -> int:
    """Replace the stored scores of each model key in data (an empty list clears them). Returns rows written."""
    n = 0
    for key, entries in data.items():
        rows = clean(entries)
        conn.execute("DELETE FROM benchmarks WHERE model_key=?", (key,))
        for r in rows:
            conn.execute("INSERT INTO benchmarks(model_key, name, value, source, url, self_reported, basis, imported_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (key, r["name"], r["value"], r["source"], r["url"],
                                                      r["self_reported"], r["basis"], db.now()))
            n += 1
    db.write_manifest(conn, root)
    return n


def by_key(conn) -> dict[str, list]:
    out: dict[str, list] = {}
    for b in conn.execute("SELECT * FROM benchmarks ORDER BY id"):
        out.setdefault(b["model_key"], []).append(b)
    return out


def summary(rows) -> str:
    """'Arena 1320 · SWE-bench 62%' for the table cell."""
    return " · ".join(f"{r['name']} {r['value']}" for r in rows[:2])


def tip(rows) -> str:
    lines = []
    for r in rows:
        extra = [x for x in (r["source"], "self-reported" if r["self_reported"] else "", r["basis"]) if x]
        lines.append(f"{r['name']}: {r['value']}" + (f" ({', '.join(extra)})" if extra else ""))
    return "\n".join(lines + ["Published scores for the upstream model, not the exact file stored here."])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    for key, entries in data.items():
        rows = clean(entries)
        print(f"{len(rows)}  {key}  {summary(rows)}")
    if a.apply:
        settings = Settings.from_env()
        print(f"wrote {apply(db.connect(settings.db_path), settings.root, data)} scores")
    else:
        print("dry run: nothing written (add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
