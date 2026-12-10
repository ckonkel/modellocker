# ai-library

**Your own mirror of open-weight AI models.** Pin exact versions, verify every byte against the
publisher's hashes, see what runs on your GPU and how each model scores, and keep copies that
survive deletions, gating and license changes upstream. Runs as one small container next to your
NAS.

![The library: coding models with fit and published scores](docs/library.png)

- **Archive, don't just cache.** Each download is pinned to a commit, checked with SHA-256 against
  Hugging Face's LFS hashes (or Civitai's), then moved into a read-only folder. Old revisions are
  kept until you prune them.
- **Watches upstream.** A weekly check flags new revisions, removed or gated repos, and license
  changes. New releases from authors you follow show up for review; nothing downloads by itself.
- **"Runs here" column.** Set your GPU and RAM, and every model is marked *fits in VRAM*, *runs
  with offload* or *too big*, based on the actual files.
- **Scores next to every model.** Published benchmark results with source links (leaderboards and
  model cards, self-reported ones marked), or switch a model to local evals or none.
- **Any harness pulls from it.** A Hugging Face-compatible endpoint means `HF_ENDPOINT=http://nas:8770/hf`
  makes huggingface_hub, transformers, vLLM and llama.cpp (`-hf`) download from your archive. Aliases are
  virtual repos (`library/best-coding`), stable URLs work for everything else, and one click pushes a
  GGUF into any Ollama server.
- **Plain files on disk.** `models/<category>/<org>__<name>/<commit>/` plus a JSON manifest, so
  llama.cpp, Ollama, LM Studio or ComfyUI can read the share directly and the library stays usable
  without the app.
- **Hardened container.** Read-only root, no capabilities, no Docker socket, never runs anything it
  downloads, refuses pickle weights when a safe copy exists.

## Quick start

```sh
git clone https://github.com/<you>/ai-library && cd ai-library
cp .env.example .env                       # where models go, port, your GPU/RAM
cp ai-library.env.example ai-library.env   # optional tokens (HF, Civitai), size cap, followed authors
docker compose up -d --build
```

Open http://localhost:8770 and paste a Hugging Face link (`org/name` works too) on **Add**. For GGUF
repos set a pattern such as `*Q4_K_M*`, or you get every quant.

Load a ready-made starter set (21 models, ~147 GB: chat, coding, image, video, speech, embeddings,
vision), with revisions, descriptions and published scores:

```sh
docker compose exec ai-library python -m ai_library.seed_import seed/starter-list.verified.json \
    --apply --descriptions seed/descriptions.json
docker compose exec ai-library python -m ai_library.benchmarks seed/benchmarks.json --apply
```

`python tools/verify_list.py seed/starter-list.json -o my-list.verified.json` re-pins a list (yours
or the starter one) to today's upstream commits and reports sizes, licenses and gating first.

## On a NAS

Point `AI_LIBRARY_MODELS_DIR` at the share (an NFS or SMB mount on the Docker host, or a dataset
on TrueNAS / Unraid / Synology with Docker). Keep `AI_LIBRARY_DATA_DIR` on local disk: SQLite on a
network share corrupts. Set `PUID`/`PGID` to the user that owns the share. Then mount the same
share read-only on the machines that run models and point your tools at `models/`.

## Loading models on other machines

**Mount the share.** Every revision is a plain read-only folder. Point llama.cpp, LM Studio,
ComfyUI (`extra_model_paths.yaml`) or anything else at `models/` over NFS/SMB.

**Hugging Face-compatible endpoint (recommended).** The archive speaks enough of the Hub API that
HF-aware tools download from it unmodified, from your verified copies, never from the internet:

```sh
export HF_ENDPOINT=http://nas:8770/hf
hf download Qwen/Qwen3-Embedding-0.6B                     # huggingface_hub / transformers / vLLM / SGLang
vllm serve Qwen/Qwen3-Embedding-0.6B
MODEL_ENDPOINT=http://nas:8770/hf/ llama-server -hf unsloth/Qwen3.5-9B-GGUF:Q4_K_M   # llama.cpp, with its vision projector
hf download library/best-coding                         # aliases are virtual repos; --revision <profile>
```

Only archived models are served; anything else is a clean "not found". Agents can ask
`GET /api/use?model=best-coding` and get the exact command for each harness.

**Stable URLs.** Give a revision an alias on its page (say `best-coding`), then:

```sh
llama-server -mu http://nas:8770/dl/best-coding           # main GGUF (shard 1 if split)
curl -LO http://nas:8770/dl/best-coding/README.md         # any other file of that revision
curl http://nas:8770/api/aliases                          # every alias: file, size, sha256, URLs
```

Downloads support HTTP ranges, so interrupted transfers resume. Move the alias to a newer
revision and every machine that uses the URL gets the upgrade. Aliases are per profile
(`?profile=laptop`), so a small and a large machine can follow different picks.

**Push to Ollama.** List your Ollama servers in `AI_LIBRARY_OLLAMA` (`desktop=http://192.168.1.20:11434`;
Ollama must listen on the network, `OLLAMA_HOST=0.0.0.0`). A model's page then offers
*Send to Ollama*: the library asks Ollama which blobs it already has (by SHA-256, which the
archive already knows), uploads the rest, and creates the model, with its vision projector if it
has one. No re-download from the internet, no conversion. Ollama that only listens on localhost but is reached through
a port forward (Tailscale `serve`, SSH, a WSL relay) works too: it rejects unknown Host headers, so
the library retries as `localhost`. Split GGUFs aren't supported by Ollama;
use llama.cpp with the URL instead.

## Settings

| Where | Setting | Meaning |
|---|---|---|
| `.env` | `AI_LIBRARY_MODELS_DIR`, `AI_LIBRARY_DATA_DIR` | archive folder, registry folder |
| `.env` | `AI_LIBRARY_BIND`, `AI_LIBRARY_PORT` | listen address (default `127.0.0.1:8770`) |
| `.env` | `AI_LIBRARY_RUNNER_NAME`, `_VRAM_GB`, `_RAM_GB` | the machine models run on, for "Runs here" |
| `.env` | `AI_LIBRARY_EVALS` | `published`, `local` or `off` (per-model override in the UI) |
| `.env` | `AI_LIBRARY_OLLAMA` | Ollama servers you can push to, `name=url,...` |
| `.env` | `AI_LIBRARY_PUBLIC_URL` | base URL other machines use, for copyable links |
| `ai-library.env` | `AI_LIBRARY_CAP_GB`, `AI_LIBRARY_KEEP_REVISIONS` | disk cap, revisions kept before pruning is suggested |
| `ai-library.env` | `AI_LIBRARY_WATCH_AUTHORS`, `AI_LIBRARY_WATCH_HOURS` | authors to follow, check interval |
| `ai-library.env` | `HF_TOKEN`, `CIVITAI_TOKEN` | for gated repos / some Civitai files |
| `ai-library.env` | `AI_LIBRARY_NOTIFY_URL` | webhook for the weekly summary |

The app has no login. Keep it on localhost or a private network (Tailscale works well), or put a
reverse proxy with authentication in front.

## How a download works

1. Resolve the requested revision to an exact commit (Civitai: version id).
2. Refuse if it would exceed the size cap.
3. Download into `staging/` (resumable; retries are capped and stray partial files are cleaned up).
4. Verify every file: size, plus SHA-256 against the LFS hash, the git blob hash for small files,
   or Civitai's SHA-256.
5. Rename into `models/<category>/<org>__<name>/<commit>/` (atomic), make it read-only, record files
   and hashes. An existing revision is never overwritten.

## Safety

- Never imports or runs downloaded code; `trust_remote_code` is not used anywhere.
- Pickle weights (`.bin .pt .pth .ckpt .pkl`) are skipped when a safetensors/GGUF copy exists; pickle-only
  repos go to `quarantine/`.
- Civitai models flagged as depicting a real person or involving minors are refused.
- Model cards are shown as escaped text. POSTs must come from the app's own origin.
- Models that vanish or become gated upstream are never suggested for pruning.

## Development

```sh
pip install -e ".[test]" && pytest -q
```

## License

MIT
