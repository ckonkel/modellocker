"""Push a GGUF from the archive into an Ollama server over its HTTP API.

Ollama stores blobs by SHA-256. The archive already knows every file's SHA-256, so we ask Ollama
whether it has the blob (HEAD) and only upload what is missing, then create the model from the blobs.
Nothing is converted: Ollama reads the chat template from the GGUF itself.

Ollama bound to localhost but reached through a port forward (Tailscale serve, SSH, WSL relay)
answers 403 with an empty body to any Host header it doesn't consider local (its DNS-rebinding
guard). This server is not a browser, so in that case it retries once as Host: localhost.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Iterator

from .fetch import FetchError

NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}(/[a-zA-Z0-9._-]{1,80})?(:[a-zA-Z0-9._-]{1,80})?$")
CHUNK = 8 * 1024 * 1024


def parse_targets(raw: str) -> dict[str, str]:
    """"pc=http://192.168.1.20:11434, gpu-box=http://10.0.0.5:11434" -> {name: url}. A bare URL is named by its host."""
    out: dict[str, str] = {}
    for item in (raw or "").split(","):
        item = item.strip()
        if not item:
            continue
        name, _, url = item.partition("=") if "=" in item.split("://")[0] else ("", "", item)
        url = url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"Ollama target needs an http(s) URL: {item!r}")
        out[(name.strip() or url.split("://", 1)[1].split(":")[0].split("/")[0])] = url
    return out


def valid_name(name: str) -> bool:
    return bool(NAME.match(name or ""))


def _chunks(path: Path, progress: Callable[[int], None] | None) -> Iterator[bytes]:
    sent = 0
    with path.open("rb") as fh:
        while block := fh.read(CHUNK):
            sent += len(block)
            if progress:
                progress(sent)
            yield block


class _Client:
    def __init__(self, http: Any):
        self.http = http
        self.headers: dict[str, str] = {}

    def request(self, method: str, url: str, **kw) -> Any:
        extra = kw.pop("headers", {})
        r = self.http.request(method, url, headers={**self.headers, **extra}, **kw)
        if r.status_code == 403 and not r.content and not self.headers and "content" not in kw:
            self.headers = {"Host": "localhost"}   # a body stream can't be replayed, so only retry bodiless calls
            r = self.http.request(method, url, headers={**self.headers, **extra}, **kw)
        return r


def check(http: Any, base_url: str) -> str:
    """Ollama version, or raise FetchError."""
    try:
        r = _Client(http).request("GET", f"{base_url}/api/version", timeout=10)
    except Exception as exc:
        raise FetchError(f"Ollama unreachable: {exc}") from exc
    if r.status_code != 200:
        raise FetchError(f"Ollama answered HTTP {r.status_code}")
    return (r.json() or {}).get("version", "?")


def push(http: Any, base_url: str, model_name: str, files: list[tuple[str, Path, str]],
         progress: Callable[[str], None] | None = None) -> str:
    """files: [(name inside the model, path on disk, sha256 hex)], main GGUF first, projector after.
    Returns a short summary. Raises FetchError on any Ollama error."""
    if not valid_name(model_name):
        raise FetchError(f"not a valid Ollama model name: {model_name!r}")
    client = _Client(http)
    uploaded, reused = 0, 0
    digests: dict[str, str] = {}
    for name, path, sha in files:
        digest = f"sha256:{sha}"
        digests[name] = digest
        r = client.request("HEAD", f"{base_url}/api/blobs/{digest}", timeout=30)
        if r.status_code == 200:
            reused += 1
            continue
        if r.status_code != 404:
            raise FetchError(f"Ollama blob check failed: HTTP {r.status_code}")
        size = path.stat().st_size
        report = (lambda n, nm=name, total=size: progress(f"uploading {nm}: {n * 100 // max(total, 1)}%")) if progress else None
        r = client.request("POST", f"{base_url}/api/blobs/{digest}", content=_chunks(path, report),
                      headers={"Content-Length": str(size)}, timeout=None)
        if r.status_code not in (200, 201):
            raise FetchError(f"Ollama blob upload failed: HTTP {r.status_code} {r.text[:200]}")
        uploaded += 1
    if progress:
        progress("creating model")
    r = client.request("POST", f"{base_url}/api/create", json={"model": model_name, "files": digests, "stream": False}, timeout=None)
    if r.status_code != 200:
        raise FetchError(f"Ollama create failed: HTTP {r.status_code} {r.text[:300]}")
    status = (r.json() or {}).get("status", "")
    if status != "success":
        raise FetchError(f"Ollama create did not succeed: {status or r.text[:200]}")
    return f"pushed {model_name} to {base_url} ({uploaded} uploaded, {reused} already there)"
