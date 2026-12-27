# Sources

Search all four sources from **Add**, or paste any of these there.

| Source | Example | Verified against |
|---|---|---|
| Hugging Face | `Qwen/Qwen3-8B`, `huggingface.co/org/name` | LFS SHA-256, git blob hash for small files |
| Civitai | `civitai.com/models/123?modelVersionId=456` | Civitai's SHA-256 |
| ModelScope | `modelscope.cn/models/Qwen/Qwen3-8B-GGUF` or `ms:Qwen/Qwen3-8B-GGUF` | ModelScope's SHA-256 per file |
| Ollama library | `ollama.com/library/qwen3:8b` or `ollama:qwen3:8b` | each blob's SHA-256 digest |
| Any file | `https://example.com/model-Q4_K_M.gguf#sha256=<64 hex>` | the hash you give (without one, it is recorded, not checked) |

GGUF repos: set a pattern such as `*Q4_K_M*`, or tick one or more quants in the picker (open the repo from a search, or click **Pick quants** on an archived model's page to add more later), or you get every quant.

## Searching

The box on **Discover** and **Add** searches Hugging Face, Ollama and ModelScope at once, or any one source. Civitai is searched only
when you pick it, since most of its matches are image add-ons; its results leave out adult content. Results whose
name contains every word you typed come first. Opening a Hugging Face repo lists every quantization with its size and whether it fits
your GPU machine, with the largest that fits preselected; already-archived quants are marked **in library** so you can tick additional quants at any time, and an Ollama model lists its tags the same way. Civitai and
ModelScope results open the Add form, filled in. Agents and scripts can use `GET /api/search?q=...&src=all`. **Peek** reads a GGUF's
header with a few range requests (architecture, parameters, quantization, context length) without downloading it.
Vision projectors are offered as a checkbox.

## Updates

Hugging Face and ModelScope are checked by commit, Civitai by version id; the Ollama library by manifest digest; URLs by
ETag/Last-Modified. A plain URL with no hash can still change silently upstream: prefer one with `#sha256=`.

## Civitai

Some downloads need `CIVITAI_TOKEN`. Models flagged as depicting a real person or involving minors are refused.
