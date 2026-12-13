"""Plain-language explanations shown as tooltips next to jargon (quants, fit, file types). Off with the
"Explain terms" setting."""
from __future__ import annotations

import re

from markupsafe import Markup, escape

TERMS = {
    "quant": "How much the model's numbers were compressed. Fewer bits = smaller and faster, with some loss of "
             "quality. Q4_K_M is the usual balance; Q8_0 is nearly lossless.",
    "gpu": "Fits entirely in the GPU's memory: the fastest way to run it.",
    "offload": "Too big for the GPU alone, so part of it runs from system RAM. It works, just several times slower.",
    "no": "Bigger than this machine's GPU memory and RAM together: it won't load here.",
    "best-fit": "The highest-quality version that still fits on the GPU of the machine you picked.",
    "gguf": "A single-file model format for llama.cpp, Ollama and LM Studio. Usually already quantized.",
    "safetensors": "The original weights as published, usually full precision. Used by vLLM, Transformers and "
                   "ComfyUI; large, and not quantized.",
    "mmproj": "The vision part of a model that can read images. Without it the model is text-only.",
    "shards": "A large model split into several files. They're always downloaded together.",
    "commit": "The exact upstream version these files came from. Your copy stays at it even if the publisher "
              "changes the repo later.",
    "sha256": "A fingerprint of each file. ModelLocker checks it on download and again regularly, so damage on "
              "disk is caught.",
    "gated": "The publisher wants you to accept a license on Hugging Face first, and downloads need your token.",
    "lock": "Keeps this exact version for good: never checked for updates, never offered a replacement. The other "
            "choices are Ask me (new versions wait for you) and Download automatically.",
    "alias": "A stable name like best-coding that tools load instead of a specific model, so you can swap the "
             "model behind it without reconfiguring anything.",
    "peek": "Reads the start of the file from Hugging Face (a few MB) to show its architecture, size and context "
            "length, without downloading it.",
    "context": "How much text the model can consider at once, in tokens (roughly ¾ of a word each).",
}


def quant_tip(label: str) -> str:
    """'IQ2_S' -> what that quant means, in a sentence."""
    s = (label or "").upper()
    if s in ("F32", "FP32"):
        return "Full 32-bit precision: the original numbers, very large."
    if s in ("F16", "FP16", "BF16"):
        return "16-bit, the precision most models are published at. Large; no quality lost."
    m = re.match(r"(I?)Q(\d)(?:_(K|\d))?(?:_(XXS|XS|S|M|L|NL))?", s)
    if not m:
        return TERMS["quant"]
    iq, bits, kind, size = m.groups()
    parts = [f"About {bits} bits per number (the original has 16)."]
    if iq:
        parts.append("An i-quant: tuned on sample text, so it keeps more quality at small sizes.")
    elif kind == "K":
        parts.append("A k-quant, the common modern kind.")
    if size:
        parts.append({"XXS": "Extra-extra-small variant.", "XS": "Extra-small variant.", "S": "Small variant.",
                      "M": "Medium variant, the usual pick.", "L": "Large variant: a bit bigger, a bit better.",
                      "NL": "Non-linear variant."}[size])
    n = int(bits)
    parts.append("Noticeably lower quality; only if nothing bigger fits." if n <= 2 else
                 "Usable, with some quality loss." if n == 3 else
                 "Good balance of size and quality." if n in (4, 5) else
                 "Close to the original.")
    return " ".join(parts)


def term(enabled, key: str, text: str | None = None) -> Markup:
    """Text with a tooltip for key (a TERMS key, or 'quant:<label>')."""
    shown = escape(text if text is not None else key)
    if not enabled():
        return Markup(shown)
    tip = quant_tip(key[6:]) if key.startswith("quant:") else TERMS.get(key)
    if not tip:
        return Markup(shown)
    return Markup(f'<span class="term" tabindex="0" data-tip="{escape(tip)}">{shown}</span>')
