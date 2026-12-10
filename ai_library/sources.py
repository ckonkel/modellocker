"""Parse what the user pastes into "Add model"."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

HF_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass
class Source:
    source: str          # hf | civitai
    repo_id: str         # org/name, or civitai model id
    revision: str = ""   # commit/branch, or civitai version id
    name: str = ""

    @property
    def key(self) -> str:
        return f"{self.source}:{self.repo_id}"


def parse(text: str) -> Source:
    text = text.strip()
    if not text:
        raise ValueError("enter a Hugging Face repo or a Civitai link")
    if HF_ID.match(text):
        return Source("hf", text, name=text.split("/")[1])
    u = urlparse(text if "://" in text else "https://" + text)
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    if host in ("huggingface.co", "www.huggingface.co", "hf.co"):
        if len(parts) < 2 or parts[0] in ("datasets", "spaces"):
            raise ValueError("only Hugging Face model repos are supported")
        repo = f"{parts[0]}/{parts[1]}"
        if not HF_ID.match(repo):
            raise ValueError("not a valid repo id")
        rev = parts[3] if len(parts) >= 4 and parts[2] in ("tree", "blob", "resolve") else ""
        return Source("hf", repo, rev, parts[1])
    if host in ("civitai.com", "www.civitai.com", "civitai.green", "civitai.red"):
        if len(parts) >= 2 and parts[0] == "models" and parts[1].isdigit():
            version = (parse_qs(u.query).get("modelVersionId") or [""])[0]
            name = parts[2] if len(parts) > 2 else f"civitai-{parts[1]}"
            return Source("civitai", parts[1], version if version.isdigit() else "", name)
        raise ValueError("Civitai links must look like civitai.com/models/<id>")
    raise ValueError("unrecognised source: paste a Hugging Face repo (org/name) or a Civitai model link")
