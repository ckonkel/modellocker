<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.png">
    <img alt="ModelLocker" src="docs/brand/banner-light.png" width="560">
  </picture>
</p>

<h3 align="center">Manage your local AI models. Serve them across your network.</h3>

<p align="center">
  A self-hosted model manager, server and archive for open-weight models,<br>
  running as one container on your NAS or server.
</p>

<p align="center">
  <a href="https://github.com/spoisseroux/modellocker/actions/workflows/test.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/spoisseroux/modellocker/test.yml?branch=main&style=for-the-badge&label=tests"></a>
  <a href="https://github.com/spoisseroux/modellocker/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/spoisseroux/modellocker?style=for-the-badge&color=555"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue?style=for-the-badge"></a>
  <br>
  <a href="#install"><img alt="Docker, one container" src="https://img.shields.io/badge/Docker-one%20container-2496ED?style=for-the-badge&logo=docker&logoColor=white"></a>
  <a href="docs/agents.md"><img alt="MCP server built in" src="https://img.shields.io/badge/MCP-built%20in-333?style=for-the-badge"></a>
  <a href="docs/install.md"><img alt="Documentation" src="https://img.shields.io/badge/docs-read-8B5CF6?style=for-the-badge"></a>
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#connect-your-tools"><b>Connect your tools</b></a> ·
  <a href="#what-it-does"><b>Features</b></a> ·
  <a href="#screenshots"><b>Screenshots</b></a> ·
  <a href="#documentation"><b>Docs</b></a>
</p>

<p align="center">
  <img alt="ModelLocker in six slides: manage your local AI models; your own local copy, auto-update or lock it; every model pinned and verified; know what runs where and how fast; load from your network, not the internet; one place for every model" src="docs/tour.gif" width="760"><br>
  <sub><a href="https://github.com/spoisseroux/modellocker/releases/download/v0.3.3/modellocker-16x9.mp4">Full 32-second video with sound (MP4)</a></sub>
</p>

---

## What is ModelLocker?

ModelLocker is where your open-weight models live. Browse the library to see what each model is for, which of your
computers runs it (in the GPU, partly in RAM, or not at all) and roughly how fast. Add models from Hugging Face,
Ollama, ModelScope or Civitai, choose per model whether new versions download by themselves, wait for you, or never
come, and load them on every machine from here instead of the internet: Ollama, llama.cpp, LM Studio, ComfyUI,
Hugging Face tools, OpenAI-compatible harnesses and agents over MCP.

It's also an archive, because models disappear: repos get deleted, gated, renamed or rewritten. Every revision is
pinned to an upstream commit, checked against the hashes its source publishes, kept read-only and re-hashed on a
schedule, and nothing is deleted because of what happens upstream.

![The library: every model with its kind, format, where it runs and when it was last checked](docs/library.png)

---

## Install

**Prerequisites:** Docker with Compose v2.

```sh
curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh
```

Then open http://localhost:8770. It installs to `~/modellocker`, and running it again upgrades without touching
your settings. It only listens on localhost until you change that; [Tailscale](docs/tailscale.md) is the easy way to
reach it from other machines.

**On a NAS?** Use a template:

| Platform | Template |
|----------|----------|
| Unraid | [deploy/unraid/modellocker.xml](deploy/unraid/modellocker.xml) |
| TrueNAS SCALE | [deploy/truenas/compose.yaml](deploy/truenas/compose.yaml) |
| Synology | [deploy/synology/compose.yaml](deploy/synology/compose.yaml) |
| CasaOS | [deploy/casaos/docker-compose.yml](deploy/casaos/docker-compose.yml) |

→ **[Install guide](docs/install.md)** (by hand, storage locations, network access) ·
**[Tailscale](docs/tailscale.md)** · **[Reverse proxy](docs/reverse-proxy.md)**

### Connect your tools

Every machine loads from ModelLocker at LAN speed instead of the internet:

```sh
ollama pull nas.your-tailnet.ts.net/library/best-coding        # an alias, or any archived GGUF / Ollama model
export HF_ENDPOINT=https://nas.your-tailnet.ts.net/hf           # huggingface_hub, transformers, vLLM, SGLang
llama-server -mu https://nas.your-tailnet.ts.net/dl/best-coding # stable URL per alias for llama.cpp
```

| Tool | How it connects |
|------|-----------------|
| Ollama | `ollama pull` from ModelLocker, or push straight to an Ollama server |
| Hugging Face tools | `HF_ENDPOINT` |
| llama.cpp | Stable download URL per alias |
| LM Studio, ComfyUI | One command syncs the models |
| OpenHands, Continue, Open WebUI, aider | One OpenAI-compatible `/v1` endpoint, routed to llama-swap, Ollama or LM Studio |
| Claude Code, Codex, any MCP client | Built-in MCP server |

→ **[Connect tools](docs/connect.md)** · **[Harnesses (OpenAI API)](docs/harnesses.md)**

### Use from Claude Code or any MCP client

```sh
claude mcp add --transport http modellocker http://nas:8770/mcp --header "Authorization: Bearer $MODELLOCKER_KEY"
```

Agents can search the archive, download, check what fits each machine and get load commands. An agent can install,
configure and run the whole thing without the web UI. → **[Agents (MCP)](docs/agents.md)**

---

## What it does

### Find and archive

- **Start with a good set.** A hand-checked starter list of open models (language, image, audio, video, embeddings)
  shows which run at full speed on your machine; tick the ones you want.
- **Find models.** Search Hugging Face, Ollama and ModelScope (or Civitai) from one box, see every quantization with
  its size and whether it fits your GPU, and peek inside a GGUF before downloading. Plain file URLs work too
  ([sources](docs/sources.md)).
- **Archive them.** Each download is pinned to a commit, verified file by file, then made read-only. Downloads can
  be paused, resumed, cancelled and run in parallel, and errors say what to do in plain language.
- **Import what you have.** A Hugging Face cache, an Ollama models folder or loose GGUFs are hashed and copied in
  ([import](docs/import.md)).

### Know what fits where, and how fast

- **Describe each computer** (several GPUs, Apple unified memory, RAM type), by hand or with one command on each.
- **Every model gets an estimate** of how it would split across the GPUs and RAM, and a rough tokens per second, so
  a 2×3090 box and a laptop each get a straight answer ([machines](docs/machines.md)).
- **Aliases can pick a different model per machine**, so `best-coding` can be a different model on each.

### Keep current, or keep as is

- **Per-model updates.** Weekly upstream checks, and per model a choice: **Auto-update** (verified, with size-limit
  and license-change guards), **Ask me** (an Update available badge, with Update or Dismiss), or **Don't update**.
- **Smart aliases.** Aliases can upgrade to the best-scoring model that fits, and pruning has a dry run first
  ([keeping current](docs/keeping-current.md)).

### Run it your way

- **On a NAS or on the GPU box.** Running on the same computer as the models, tools load files in place with no
  second copy, and heavy checks wait for a maintenance window ([same machine](docs/same-machine.md)).
- **Store it your way.** Several locations (fast SSD, big array) with verified moves, off-site copies on S3, R2,
  B2 or MinIO, optional community seeding to [Pirate Face](docs/integrations.md#seeding-with-pirate-face), and a
  registry you can rebuild from the files themselves ([storage](docs/storage.md)).
- **Careful defaults.** The default install listens on localhost only. Sign-in is off until you set a password;
  the NAS templates, which open the port to your network, ask for one before showing anything, and the app warns on
  every page while it is reachable without one. The container is read-only with no capabilities, runs as a normal
  user, and nothing downloaded is ever run ([security](docs/security.md)).

---

## Built to keep models for years

| | |
|---|---|
| **Exact copies** | Each revision is pinned to an upstream commit (a version id or digest for Civitai, Ollama and plain URLs). Weights are checked against the source's SHA-256, small repo files against their git hash, and the few files a source publishes no hash for are marked "not checked" ([per source](docs/sources.md)). The model card, license, config, tokenizer and chat template are kept with the weights. |
| **Checked, not just stored** | Files get read-only permissions (a guard against accidents, not a lock), and every file is re-hashed every 90 days. Damage is reported with the exact file and how to fix it. |
| **Lock what matters** | A model set to Don't update is never checked or offered a new version: it stays the version you chose. |
| **Survives upstream** | When a repo is deleted, gated, renamed or changes license, you're told, and your copy stays: ModelLocker won't delete a model that is gone upstream, and pinned revisions are never pruned. |
| **Readable without ModelLocker** | Plain folders of the original files, each with a JSON manifest of hashes and sources. The registry can be rebuilt from the folders alone. |
| **More than one copy** | Several storage locations with verified moves, and off-site backups to any S3-compatible storage. |

---

## Screenshots

<table>
  <tr>
    <td width="50%"><img alt="A model page: what fits on each machine and how fast, its Updates choice, and the commands to load it" src="docs/screenshots/model.png"><br><sub><b>Model page:</b> fit per machine, Updates choice, load commands</sub></td>
    <td width="50%"><img alt="Machines: each computer's GPUs and memory" src="docs/screenshots/machines.png"><br><sub><b>Machines:</b> describe each computer once</sub></td>
  </tr>
  <tr>
    <td><img alt="Aliases: names like best-coding that pick a model per machine" src="docs/screenshots/aliases.png"><br><sub><b>Aliases:</b> one name, the right model per machine</sub></td>
    <td><img alt="Connect: commands for each tool" src="docs/screenshots/connect.png"><br><sub><b>Connect:</b> commands for each tool</sub></td>
  </tr>
  <tr>
    <td><img alt="Starter list of open models" src="docs/screenshots/starter.png"><br><sub><b>Starter list:</b> a hand-checked set to begin with</sub></td>
    <td><img alt="Storage locations and off-site copies" src="docs/screenshots/storage.png"><br><sub><b>Storage:</b> locations and off-site copies</sub></td>
  </tr>
</table>

---

## How it compares

| If you use… | What it does | What ModelLocker adds |
|-------------|--------------|-----------------------|
| A shared folder or Hugging Face cache on the NAS | Stores files | Pins them to a commit, checks them, tells you which machine can run them, and gives every tool one place to load from |
| Ollama, LM Studio and similar apps | Keep their own store on each computer | Becomes the copy they pull from, at LAN speed, so each model is downloaded from the internet once |
| llama-swap, Open WebUI and other runners | Run models | Keeps the models and routes requests to them through `/v1`; use both |
| Artifact registries (Artifactory, Nexus) | Can proxy Hugging Face, built for company package management | Built for a homelab with a few GPUs |

---

## Upgrading

```sh
cd ~/modellocker && docker compose pull && docker compose up -d
```

The registry migrates itself on start and keeps a copy of the old one first. Notes for each version are in
[docs/upgrading.md](docs/upgrading.md), and every change is in the [changelog](CHANGELOG.md).

---

## Documentation

| Topic | Doc |
|-------|-----|
| Installing by hand, storage locations, network access | [Install](docs/install.md) |
| Ollama, Hugging Face tools, llama.cpp, LM Studio, ComfyUI | [Connect tools](docs/connect.md) |
| One `/v1` endpoint for OpenHands, Continue, Open WebUI, aider | [Harnesses (OpenAI API)](docs/harnesses.md) |
| MCP server and API keys for agents | [Agents (MCP)](docs/agents.md) |
| Describing computers, fit and speed estimates | [Machines](docs/machines.md) |
| Hugging Face, Ollama, ModelScope, Civitai, plain URLs | [Sources](docs/sources.md) |
| Bringing in models you already have | [Import](docs/import.md) |
| Update checks, aliases, pruning | [Keeping current](docs/keeping-current.md) |
| Storage locations and off-site backups | [Storage and backups](docs/storage.md) |
| Running on the GPU box itself | [Same machine](docs/same-machine.md) |
| Sign-in, API keys, container hardening | [Security](docs/security.md) |
| Every setting | [Configuration](docs/configuration.md) |
| Remote access | [Tailscale](docs/tailscale.md) · [Reverse proxy](docs/reverse-proxy.md) |
| Dashboards, monitoring and Pirate Face seeding | [Integrations](docs/integrations.md) |
| What it connects to on the internet | [Network connections](docs/privacy.md) |
| Version notes | [Upgrading](docs/upgrading.md) · [Changelog](CHANGELOG.md) |
| Working on the code | [Development](docs/development.md) |

The HTTP API is described at `/api/openapi.json` on your server.

---

## Contributing

Bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[code of conduct](CODE_OF_CONDUCT.md). Please report security problems privately, as described in
[SECURITY.md](SECURITY.md).

---

## License

[MIT](LICENSE). ModelLocker is an independent project and is not affiliated with Hugging Face, Ollama, Civitai or
ModelScope. Models you archive keep their own licenses, which ModelLocker records for each one.

## Acknowledgements

ModelLocker is built on [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn),
[Jinja](https://github.com/pallets/jinja), [HTTPX](https://github.com/encode/httpx),
[huggingface_hub](https://github.com/huggingface/huggingface_hub) and
[vanilla-colorful](https://github.com/web-padawan/vanilla-colorful), and works alongside
[Ollama](https://github.com/ollama/ollama), [llama.cpp](https://github.com/ggml-org/llama.cpp),
[llama-swap](https://github.com/mostlygeek/llama-swap), [LM Studio](https://lmstudio.ai) and
[ComfyUI](https://github.com/comfyanonymous/ComfyUI).
