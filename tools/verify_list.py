"""Check a candidate download list against Hugging Face / Civitai without downloading anything.

    python tools/verify_list.py seed/initial-list.json [-o seed/initial-list.verified.json]

Each entry: {"source": "org/name" | "civitai:<model_id>:<version_id>", "category": "...",
             "patterns": ["*Q4_K_M*"], "tier": "...", "why": "..."}
For every entry it resolves the current commit (or Civitai version), applies the same file
selection the app uses, and reports size, license, gating and warnings.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
from huggingface_hub import HfApi  # noqa: E402
from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError  # noqa: E402

from modellocker.fetch import CIVITAI_API, PICKLE_EXT, _card_license, is_weight, select_files  # noqa: E402


def check_hf(api: HfApi, e: dict) -> dict:
    out = {"kind": "hf", "warnings": []}
    try:
        info = api.model_info(e["source"], files_metadata=True)
    except RepositoryNotFoundError:
        return {**out, "error": "repo not found"}
    except GatedRepoError:
        return {**out, "error": "gated (needs token + accepted terms)"}
    except Exception as exc:  # noqa: BLE001
        return {**out, "error": f"{type(exc).__name__}: {exc}"[:200]}
    chosen = select_files(info.siblings or [], e.get("patterns") or [])
    weights = [s for s in chosen if is_weight(s.rfilename)]
    out.update(
        revision=info.sha,
        last_modified=str(info.last_modified or "")[:10],
        license=_card_license(info.card_data) or "?",
        gated=bool(info.gated),
        size=sum(s.size or 0 for s in chosen),
        files=len(chosen),
        weight_files=[s.rfilename for s in weights][:12],
    )
    if not weights:
        out["warnings"].append("no weight files matched")
    if any(PurePosixPath(s.rfilename).suffix.lower() in PICKLE_EXT for s in weights):
        out["warnings"].append("pickle weights -> quarantine")
    if info.gated:
        out["warnings"].append(f"gated={info.gated}")
    return out


def check_civitai(http: httpx.Client, e: dict) -> dict:
    out = {"kind": "civitai", "warnings": []}
    _, mid, vid = e["source"].split(":")
    try:
        meta = http.get(f"{CIVITAI_API}/models/{mid}").raise_for_status().json()
        ver = http.get(f"{CIVITAI_API}/model-versions/{vid}").raise_for_status().json()
    except Exception as exc:  # noqa: BLE001
        return {**out, "error": f"{type(exc).__name__}: {exc}"[:200]}
    files = ver.get("files") or []
    pats = e.get("patterns") or []
    if pats:
        import fnmatch
        files = [f for f in files if any(fnmatch.fnmatch(f["name"], p) for p in pats)]
    out.update(
        revision=f"v{vid}",
        name=f"{meta.get('name')} / {ver.get('name')}",
        base_model=ver.get("baseModel"),
        last_modified=str(ver.get("publishedAt") or ver.get("createdAt") or "")[:10],
        license=", ".join(f"{k}={meta.get(k)}" for k in ("allowCommercialUse", "allowDerivatives") if k in meta),
        size=int(sum(f.get("sizeKB", 0) * 1024 for f in files)),
        files=len(files),
        weight_files=[f["name"] for f in files],
        has_sha256=all((f.get("hashes") or {}).get("SHA256") for f in files),
    )
    if meta.get("poi") or meta.get("minor"):
        out["error"] = "REFUSED: Civitai flags poi/minor"
    if any((f.get("metadata") or {}).get("format") == "PickleTensor" for f in files):
        out["warnings"].append("pickle weights -> quarantine")
    if not files:
        out["warnings"].append("no files matched")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("list")
    ap.add_argument("-o", "--out")
    args = ap.parse_args()
    entries = json.loads(Path(args.list).read_text(encoding="utf-8"))
    api = HfApi(token=os.environ.get("HF_TOKEN") or False)
    http = httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "modellocker-verify"})
    results, by_cat, total = [], defaultdict(int), 0
    for e in entries:
        r = check_civitai(http, e) if e["source"].startswith("civitai:") else check_hf(api, e)
        row = {**e, **r}
        results.append(row)
        size = r.get("size") or 0
        if not r.get("error"):
            by_cat[e.get("tier") or e["category"]] += size
            total += size
        flag = r.get("error") or "; ".join(r["warnings"])
        print(f"{e['source'][:60]:60} {size / 1e9:7.1f} GB  {str(r.get('license', ''))[:22]:22} {flag}")
    print("\nBy tier:")
    for k, v in sorted(by_cat.items()):
        print(f"  {k:28} {v / 1e9:7.1f} GB")
    print(f"  {'TOTAL':28} {total / 1e9:7.1f} GB")
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
