# Load models on other machines

Every model's page has a **Use it** panel with the exact command for each tool. All of them pull from your
archive, never from the internet. Below, `nas:8770` stands for your `MODELLOCKER_PUBLIC_URL`.

## Ollama

```sh
ollama pull --insecure nas:8770/library/best-coding                 # an alias (add :laptop for the machine called laptop)
ollama pull --insecure nas:8770/unsloth/gemma-4-E4B-it-GGUF:Q5_K_M   # any archived GGUF repo; tag = quant
ollama pull --insecure nas:8770/ollama/qwen3:8b                      # archived from the Ollama library, byte for byte
```

`--insecure` is needed because it is plain HTTP on your LAN. Ollama stores only what the manifest lists, so the
archive includes what `ollama create` would have chosen: chat renderer or template, parser and stop tokens. These
come from a recipe per architecture. A few are built in, and the archive learns a new one each time it pushes a
model to an Ollama server (below). Without a recipe a model still runs with Ollama's default template.

**Push to Ollama.** List servers in `MODELLOCKER_OLLAMA` (`desktop=http://192.168.1.20:11434`; Ollama must listen on
the network). A model page then offers *Send to Ollama*: the archive checks which blobs the server already has,
uploads the rest and creates the model, vision projector included. Split GGUFs are not supported by Ollama.

## Hugging Face tools

```sh
export HF_ENDPOINT=http://nas:8770/hf
hf download Qwen/Qwen3-Embedding-0.6B                     # huggingface_hub, transformers, vLLM, SGLang
vllm serve Qwen/Qwen3-Embedding-0.6B
MODEL_ENDPOINT=http://nas:8770/hf/ llama-server -hf unsloth/Qwen3.5-9B-GGUF:Q4_K_M
hf download library/best-coding                           # aliases are virtual repos; --revision <machine>
```

Only archived models are served; anything else is a clean "not found". ModelScope models are served here too
(same `org/name`).

## llama.cpp, LM Studio, curl

```sh
llama-server -mu http://nas:8770/dl/best-coding           # an alias' main GGUF (shard 1 if split)
curl -LO http://nas:8770/dl/best-coding/README.md         # any other file of that revision
curl http://nas:8770/api/aliases                          # every alias: file, size, sha256, URLs
```

Downloads support HTTP ranges, so they resume. Move an alias to a newer revision and every machine using its URL
gets the upgrade. LM Studio's command (on the model page) downloads into `~/.lmstudio/models/`.

## Mount the share

Every revision is a plain read-only folder, `models/<category>/<org>__<name>/<commit>/`, with a JSON manifest
next to it. Point llama.cpp, LM Studio or ComfyUI (`extra_model_paths.yaml`) at `models/` over NFS/SMB. The
library stays usable without the app.
