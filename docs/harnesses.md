# Harnesses: one OpenAI endpoint for every archived model

Coding agents and chat apps (OpenHands, Continue, Open WebUI, aider, Cline, LibreChat) all speak the OpenAI API.
Point them at ModelLocker and they can choose from every model you've archived:

```
harness ──/v1──▶ ModelLocker ──▶ model server on a machine ──loads from──▶ the archive
                 lists models,     llama-swap, Ollama,
                 picks a machine   LM Studio, vLLM
```

![Harness setup on the Connect page](screenshots/harnesses.png)

ModelLocker doesn't run models. It knows what you have and which computer can run it; the model server on that
computer does the inference. Nothing is downloaded from the internet: the model server loads from the archive.

## 1. Give a machine a model server

On **Machines**, edit the computer with the GPU and fill in **Model server**, for example `http://gaming-pc:8080`.
Any OpenAI-compatible server works:

| Model server | Setup |
| --- | --- |
| **llama-swap** (recommended) | Loads models on demand and unloads them when another is asked for. ModelLocker writes its config (below). |
| **Ollama** | Nothing to do. The first request has Ollama pull the model from the archive; later ones go straight through. |
| **LM Studio**, **vLLM** | Requests are forwarded with the same model name; load the model there yourself. |

### llama-swap config

On the GPU machine:

```sh
curl -o config.yaml "http://nas:8770/api/llama-swap.yaml?machine=gaming-pc"
llama-swap --config config.yaml --listen :8080
```

The config lists every archived GGUF that fits that machine, under the names `/v1` uses (`best-coding`,
`unsloth/Qwen3.5-9B-GGUF`...). Models that fit in GPU memory get `-ngl 999`; ones that spill into RAM are marked
so you can tune `--n-cpu-moe`. Each model is fetched from the archive the first time it's loaded
(`llama-server -mu`); on the computer ModelLocker runs on, it loads the file in place instead
([same machine](same-machine.md)). Download the config again when your library changes, or run it from cron.

## 2. Point the harness at ModelLocker

```sh
OPENAI_BASE_URL=http://nas:8770/v1
OPENAI_API_KEY=ak_...          # a ModelLocker API key with the read scope; anything, if keys are off
```

- **OpenHands**: Settings > LLM > Advanced: custom model `openai/best-coding`, base URL `http://nas:8770/v1`,
  your key. Or `LLM_MODEL=openai/best-coding LLM_BASE_URL=http://nas:8770/v1 LLM_API_KEY=ak_...`.
- **Continue** (`~/.continue/config.yaml`): `provider: openai`, `model: best-coding`, `apiBase: http://nas:8770/v1`.
- **aider**: `aider --model openai/best-coding --openai-api-base http://nas:8770/v1 --openai-api-key ak_...`
- **Open WebUI**: Settings > Connections > OpenAI API: `http://nas:8770/v1`. Every archived model shows in the picker.

`GET /v1/models` lists aliases first (`best-coding`, `best-coding@laptop`), then every archived language and
embedding model by repo id (plus `org/repo:<quant>` entries when multiple GGUF quants are archived for one repo).
Using an alias is the point: move `best-coding` to a newer model (or a specific quant per machine) in ModelLocker
and every harness switches with no config change.

## Which machine runs it

1. `model@machine` in the model name (`unsloth/Qwen3.5-9B-GGUF@laptop`), or the header
   `X-ModelLocker-Machine: laptop`.
2. Otherwise the default machine, if it has a model server.
3. Otherwise the first machine with a model server that fits the model.

The response carries `X-ModelLocker-Machine` so you can see where it ran. Streaming (`"stream": true`) is passed
through as it arrives.

## Endpoints

| Path | |
| --- | --- |
| `GET /v1/models` | Archived models and aliases |
| `POST /v1/chat/completions` | Forwarded, streamed |
| `POST /v1/completions` | Forwarded, streamed |
| `POST /v1/embeddings` | Forwarded |
| `GET /api/llama-swap.yaml?machine=NAME&ctx=16384` | A llama-swap config for that machine |

With sign-in on, every `/v1` call needs an API key (`Authorization: Bearer ak_...`) with the read scope.
