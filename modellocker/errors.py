"""Turn raw job errors into a sentence that says what happened and what to do."""
from __future__ import annotations

import re

RULES: list[tuple[str, str]] = [
    (r"would exceed the .* cap",
     "The archive's size cap would be exceeded. Free space on the Storage page or raise MODELLOCKER_CAP_GB."),
    (r"No space left on device|ENOSPC|Errno 28",
     "The disk holding the archive is full. Free space, then Retry: finished files are kept."),
    (r"Read-only file system|Errno 30",
     "The archive folder is mounted read-only. Check the volume in compose.yaml."),
    (r"Permission denied|Errno 13|PermissionError",
     "The app can't write to the archive folder. The container's user (PUID/PGID) must own it."),
    (r"GatedRepo|\bgated\b|401 Client Error|Unauthorized|Access to model .* is restricted",
     "This repo is gated. Accept its license on Hugging Face with your account, and set HF_TOKEN to a token of that account."),
    (r"RepositoryNotFound|Repository Not Found|404 Client Error|http 404",
     "Hugging Face doesn't know this repo (renamed, deleted, or private). Check the name, or set HF_TOKEN for private repos."),
    (r"RevisionNotFound|Invalid rev id",
     "That commit or branch doesn't exist upstream. Leave the revision empty to get the latest."),
    (r"Civitai requires an API token",
     "Civitai wants an API key for this file. Create one in your Civitai account settings and set CIVITAI_TOKEN."),
    (r"refused: Civitai marks this model as depicting a real person",
     "Models of real people are not archived."),
    (r"sha256 mismatch|git blob mismatch|size \d+ != \d+|damaged",
     "A file arrived different from what the publisher recorded, so nothing was kept. Retry; if it repeats, the "
     "upstream file may have been replaced mid-commit."),
    (r"transfer restarted \d+ times",
     "The connection kept dropping in the middle of a large file. Retry later, or lower Downloads at once."),
    (r"Timeout|timed out|ReadTimeout|ConnectTimeout",
     "The network timed out. Retry; finished files are kept."),
    (r"ConnectError|Name or service not known|Temporary failure in name resolution|getaddrinfo|Connection refused",
     "Couldn't reach the server. Check the container's internet access (DNS, proxy, firewall)."),
    (r"\b429\b|Too Many Requests|rate limit",
     "The source is rate-limiting this IP. Wait a while, or set HF_TOKEN (authenticated requests get higher limits)."),
    (r"no weight files match",
     "None of the repo's weight files match the chosen files. Open the model, edit 'Files to keep', or pick a quant in Explore."),
    (r"Ollama target .* is not configured",
     "That Ollama server isn't configured. Add it to MODELLOCKER_OLLAMA (name=http://host:11434)."),
    (r"model requires more system memory|out of memory|CUDA error: out of memory|\bOOM\b|\bKilled\b|signal 9|MemoryError",
     "Out of memory. Pick a smaller quant (Explore shows which ones fit), or close other GPU programs."),
    (r"Ollama needs a single-file GGUF",
     "Ollama can't load split GGUFs. Use llama.cpp (-hf), or pick a single-file quant."),
    (r"no longer there \(scan again\)",
     "The folder moved or was removed since the scan. Scan again on the Import page."),
    (r"have no upstream to download from",
     "This model was imported from files, so there is nowhere to download a new revision from."),
]
COMPILED = [(re.compile(p, re.I), text) for p, text in RULES]


def explain(message: str | None) -> str:
    if not message:
        return ""
    for rx, text in COMPILED:
        if rx.search(message):
            return text
    return ""
