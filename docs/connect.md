# Load models on other machines

Every model's page has a **Use it** panel with the exact command for each tool (and a **Quant** switcher when
more than one GGUF quant is archived for the same repo). All of them pull from your
archive, never from the internet. Below, `nas.your-tailnet.ts.net` stands for your `MODELLOCKER_PUBLIC_URL`.

## Ollama

```sh
ollama pull nas.your-tailnet.ts.net/library/best-coding                 # an alias (add :laptop for the machine called laptop)
ollama pull nas.your-tailnet.ts.net/unsloth/gemma-4-E4B-it-GGUF:Q5_K_M   # any archived GGUF repo; tag = quant
ollama pull nas.your-tailnet.ts.net/ollama/qwen3:8b                      # archived from the Ollama library, byte for byte
```

Served over HTTPS (Tailscale gives you a certificate with `tailscale serve`), Ollama needs nothing extra. On plain
HTTP inside your LAN, add `--insecure` after `pull`. Ollama stores only what the manifest lists, so the
archive includes what `ollama create` would have chosen: chat renderer or template, parser and stop tokens. These
come from a recipe per architecture. A few are built in, and the archive learns a new one each time it pushes a
model to an Ollama server (below). Without a recipe a model still runs with Ollama's default template.

**Push to Ollama.** List servers in `MODELLOCKER_OLLAMA` (`desktop=http://192.168.1.20:11434`; Ollama must listen on
the network). A model page then offers *Send to Ollama*: the archive checks which blobs the server already has,
uploads the rest and creates the model, vision projector included. Split GGUFs are not supported by Ollama.

## Hugging Face tools

```sh
export HF_ENDPOINT=https://nas.your-tailnet.ts.net/hf
hf download Qwen/Qwen3-Embedding-0.6B                     # huggingface_hub, transformers, vLLM, SGLang
vllm serve Qwen/Qwen3-Embedding-0.6B
MODEL_ENDPOINT=https://nas.your-tailnet.ts.net/hf/ llama-server -hf unsloth/Qwen3.5-9B-GGUF:Q4_K_M
hf download library/best-coding                           # aliases are virtual repos; --revision <machine>
```

Only archived models are served; anything else is a clean "not found". ModelScope models are served here too
(same `org/name`).

## llama.cpp, LM Studio, curl

```sh
llama-server -mu https://nas.your-tailnet.ts.net/dl/best-coding           # an alias' main GGUF (shard 1 if split)
curl -LO https://nas.your-tailnet.ts.net/dl/best-coding/README.md         # any other file of that revision
curl https://nas.your-tailnet.ts.net/api/aliases                          # every alias: file, size, sha256, URLs
```

Downloads support HTTP ranges, so they resume. Move an alias to a newer revision and every machine using its URL
gets the upgrade. LM Studio's command (on the model page) downloads into `~/.lmstudio/models/`.

## ComfyUI

ComfyUI loads model files from folders (checkpoints, loras, vae...), not through a server like Ollama. ModelLocker
sorts the newest copy of each image and video model into those folders by category, and gives you two ways to use
them. **Connect > ComfyUI** shows both with your server's address filled in.

**Copy to the PC that runs ComfyUI** (recommended: local disk speed, works offline). On that PC (`python3` on
Linux and macOS):

```sh
python -c "import urllib.request as u; exec(u.urlopen('https://nas.your-tailnet.ts.net/comfyui/sync.py').read())" --models ~/ComfyUI/models
```

Run it again whenever you add models: files already there are skipped, interrupted downloads resume, each file is
checked against its SHA-256, and nothing on the PC is deleted. `--collection <slug>` copies one collection,
`--dry-run` lists what it would copy, and `MODELLOCKER_KEY` passes an API key when downloads need one.

**Or load straight from the archive** (ComfyUI on the same server, or the share mounted over NFS/SMB). The archive
keeps `views/comfyui/` up to date with hard links (no extra space, the files stay read-only). In ComfyUI's
`extra_model_paths.yaml`:

```yaml
modellocker:
    base_path: /mnt/library/views/comfyui
    checkpoints: checkpoints
    diffusion_models: diffusion_models
    loras: loras
    vae: vae
    text_encoders: text_encoders
    controlnet: controlnet
    upscale_models: upscale_models
    clip_vision: clip_vision
```

GGUF image models go under `diffusion_models` (for the ComfyUI-GGUF loader); video models also go under
`diffusion_models`, and a VAE or text encoder shipped with a model goes to `vae` or `text_encoders`. If two models ship a file with the same name, the second is prefixed with its model's name.

## Mount the share

Every revision is a plain read-only folder, `models/<category>/<org>__<name>/<commit>/`, with a JSON manifest
next to it. Point llama.cpp, LM Studio or ComfyUI (`extra_model_paths.yaml`) at `models/` over NFS/SMB. The
library stays usable without the app.
