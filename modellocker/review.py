"""What an upstream update would change, file by file, before anything is downloaded."""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from .config import Settings
from .fetch import CIVITAI_API, FetchError, git_blob_sha1, is_weight, parse_patterns, select_files

SMALL = 50 * 10**6


def _local(settings: Settings, conn, m) -> tuple[Any, dict[str, dict]]:
    rev = conn.execute("SELECT * FROM revisions WHERE model_id=? AND status='present' ORDER BY downloaded_at DESC, id DESC "
                       "LIMIT 1", (m["id"],)).fetchone()
    if rev is None:
        return None, {}
    files = {f["relpath"]: dict(f) for f in conn.execute("SELECT * FROM files WHERE revision_id=?", (rev["id"],))}
    return rev, files


def _row(path: str, state: str, old: int | None, new: int | None) -> dict:
    return {"path": path, "state": state, "old_size": old, "new_size": new, "weight": is_weight(path)}


def diff_hf(settings: Settings, conn, m, api: Any, revision: str = "") -> dict:
    rev, local = _local(settings, conn, m)
    info = api.model_info(m["repo_id"], revision=revision or None, files_metadata=True, token=settings.hf_token)
    patterns = parse_patterns(m["include_patterns"])
    siblings = list(info.siblings or [])
    chosen = {s.rfilename: s for s in select_files(siblings, patterns)}
    rows = []
    for name, s in sorted(chosen.items()):
        have = local.get(name)
        if have is None:
            rows.append(_row(name, "added", None, s.size))
            continue
        if s.lfs:
            same = have["sha256"] == s.lfs.sha256
        elif s.blob_id and (have["size"] or 0) <= SMALL and rev is not None:
            path = settings.rev_dir(rev) / name
            same = path.exists() and git_blob_sha1(path) == s.blob_id
        else:
            same = have["size"] == s.size
        rows.append(_row(name, "same" if same else "changed", have["size"], s.size))
    for name, have in sorted(local.items()):
        if name not in chosen and name != "modellocker-manifest.json":
            rows.append(_row(name, "removed", have["size"], None))
    others = sorted({fit_key(s.rfilename) for s in siblings if is_weight(s.rfilename) and s.rfilename not in chosen
                     and s.rfilename not in local})
    out = _summarise(rows, rev, info.sha, others, f"https://huggingface.co/{m['repo_id']}/commit/{info.sha}")
    have = {f["sha256"] for f in local.values()}
    out["reused"] = sum(s.size or 0 for s in chosen.values() if s.lfs and s.lfs.sha256 in have)
    out["download"] -= out["reused"]
    return out


def fit_key(path: str) -> str:
    from .fit import SHARD
    return SHARD.sub("", path)


def diff_civitai(settings: Settings, conn, m, http: Any, version: str = "") -> dict:
    rev, local = _local(settings, conn, m)
    meta = http.get(f"{CIVITAI_API}/models/{m['repo_id']}", timeout=30).raise_for_status().json()
    vid = version.lstrip("v") or str((meta.get("modelVersions") or [{}])[0].get("id", ""))
    if not vid:
        raise FetchError("no versions upstream")
    ver = http.get(f"{CIVITAI_API}/model-versions/{vid}", timeout=30).raise_for_status().json()
    rows = []
    names = set()
    for f in ver.get("files") or []:
        name = PurePosixPath(f["name"]).name
        names.add(name)
        size = int(f.get("sizeKB", 0) * 1024)
        have = local.get(name)
        digest = ((f.get("hashes") or {}).get("SHA256") or "").lower()
        if have is None:
            rows.append(_row(name, "added", None, size))
        else:
            rows.append(_row(name, "same" if digest and have["sha256"] == digest else "changed", have["size"], size))
    for name, have in sorted(local.items()):
        if name not in names and is_weight(name):
            rows.append(_row(name, "removed", have["size"], None))
    return _summarise(rows, rev, f"v{vid}", [], f"https://civitai.com/models/{m['repo_id']}?modelVersionId={vid}")


def _summarise(rows: list[dict], rev, upstream: str, others: list[str], url: str) -> dict:
    count = {k: sum(1 for r in rows if r["state"] == k) for k in ("added", "changed", "removed", "same")}
    weights_changed = any(r["weight"] and r["state"] != "same" for r in rows)
    download = sum(r["new_size"] or 0 for r in rows if r["new_size"] is not None)
    if rev is not None and rev["revision"] == upstream:
        verdict = "You already have this revision."
    elif not any(count[k] for k in ("added", "changed", "removed")):
        verdict = "Nothing in your selection changed upstream (only files you don't keep, or metadata)."
    elif weights_changed:
        verdict = "The weights changed: this is a different model file. Test it before moving aliases."
    else:
        verdict = "Only small files changed (card, config, tokenizer or chat template). The weights are identical."
    return {"local": rev["revision"] if rev is not None else None, "upstream": upstream, "url": url,
            "rows": [r for r in rows if r["state"] != "same"] + [r for r in rows if r["state"] == "same"],
            "count": count, "reused": 0, "weights_changed": weights_changed, "download": download, "verdict": verdict,
            "new_upstream_files": others[:30]}


def diff(settings: Settings, conn, m, api: Any, http: Any, revision: str = "") -> dict:
    if m["source"] == "hf":
        return diff_hf(settings, conn, m, api, revision)
    if m["source"] == "civitai":
        return diff_civitai(settings, conn, m, http, revision)
    raise FetchError(f"no update review for {m['source']} models")
