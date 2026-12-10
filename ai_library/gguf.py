"""Read a GGUF header (metadata and tensor shapes) without loading weights."""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, BinaryIO

FIXED = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
FMT = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
FILE_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S",
              12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K",
              19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S", 22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL",
              26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16",
              36: "TQ1_0", 37: "TQ2_0", 38: "MXFP4"}
WANT_ARRAYS = set()          # arrays are skipped; nothing we need is an array


class GGUFError(ValueError):
    pass


def _u32(f: BinaryIO) -> int:
    return struct.unpack("<I", _read(f, 4))[0]


def _u64(f: BinaryIO) -> int:
    return struct.unpack("<Q", _read(f, 8))[0]


def _read(f: BinaryIO, n: int) -> bytes:
    b = f.read(n)
    if len(b) != n:
        raise GGUFError("truncated GGUF header")
    return b


def _str(f: BinaryIO, keep: bool = True) -> str:
    n = _u64(f)
    if n > 64 * 1024 * 1024:
        raise GGUFError("implausible string length")
    if not keep:
        f.seek(n, 1)
        return ""
    return _read(f, n).decode("utf-8", "replace")


def _value(f: BinaryIO, t: int, keep: bool) -> Any:
    if t in FIXED:
        return struct.unpack(FMT[t], _read(f, FIXED[t]))[0]
    if t == 8:
        return _str(f, keep)
    if t == 9:
        et, count = _u32(f), _u64(f)
        if et in FIXED:
            f.seek(FIXED[et] * count, 1)
        else:
            for _ in range(count):
                _value(f, et, False)
        return None
    raise GGUFError(f"unknown GGUF value type {t}")


def read_header(path: Path) -> dict:
    """{'metadata': {key: scalar}, 'parameters': int}. Arrays (vocabularies) are skipped."""
    with open(path, "rb", buffering=1024 * 1024) as f:
        return read_header_from(f)


def read_header_from(f: BinaryIO) -> dict:
    """Same, from any file-like object with read() and seek(n, 1) (e.g. ranged HTTP reads)."""
    if f.read(4) != b"GGUF":
        raise GGUFError("not a GGUF file")
    version = _u32(f)
    if version < 2:
        raise GGUFError(f"GGUF v{version} is too old")
    n_tensors, n_kv = _u64(f), _u64(f)
    meta: dict[str, Any] = {}
    for _ in range(n_kv):
        key = _str(f)
        meta[key] = _value(f, _u32(f), True)
    params = 0
    for _ in range(n_tensors):
        _str(f, False)
        dims = [_u64(f) for _ in range(_u32(f))]
        f.seek(12, 1)                      # tensor type (u32) + offset (u64)
        n = 1
        for d in dims:
            n *= d
        params += n
    return {"metadata": meta, "parameters": params}


def human_params(n: int) -> str:
    if n >= 10**9:
        v = n / 10**9
        return f"{v:.1f}B".replace(".0B", "B") if v < 100 else f"{v:.0f}B"
    if n >= 10**6:
        return f"{n / 10**6:.0f}M"
    return str(n)


def summary(path: Path) -> dict:
    """architecture, file_type (Q5_K_M...), parameter_size (7.5B), chat_template; {} if unreadable."""
    try:
        h = read_header(path)
    except (OSError, GGUFError, struct.error):
        return {}
    return summarize(h)


def summarize(h: dict) -> dict:
    m = h["metadata"]
    ft = m.get("general.file_type")
    return {"architecture": m.get("general.architecture") or "",
            "file_type": FILE_TYPES.get(ft, str(ft) if ft is not None else ""),
            "parameter_size": human_params(h["parameters"]) if h["parameters"] else "",
            "chat_template": m.get("tokenizer.chat_template") or "",
            "context_length": m.get(f"{m.get('general.architecture')}.context_length") or 0,
            "name": m.get("general.name") or ""}
