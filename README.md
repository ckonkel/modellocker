<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.png">
    <img alt="ModelLocker" src="docs/brand/banner-light.png" width="560">
  </picture>
</p>

<p align="center">
  <b>Manage your local AI models. Serve them across your network.</b><br>
  A self-hosted model manager, server and archive for open-weight models, running as one container on your NAS or
  server.
</p>

<p align="center">
  <a href="https://github.com/spoisseroux/modellocker/actions/workflows/test.yml"><img alt="Tests" src="https://github.com/spoisseroux/modellocker/actions/workflows/test.yml/badge.svg"></a>
  <a href="https://github.com/spoisseroux/modellocker/releases"><img alt="Release" src="https://img.shields.io/github/v/release/spoisseroux/modellocker"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

ModelLocker is where your open-weight models live. Browse the library to see what each model is for, which of your
computers runs it (in the GPU, partly in RAM, or not at all) and roughly how fast. Add models from Hugging Face,
Ollama, ModelScope or Civitai, choose per model whether new versions download by themselves, wait for you, or never
come, and load them on every machine from here instead of the internet: Ollama, llama.cpp, LM Studio, ComfyUI,
Hugging Face tools, OpenAI-compatible harnesses and agents over MCP.

It's also an archive, because models disappear: repos get deleted, gated, renamed or rewritten. Every revision is
pinned to an upstream commit, checked against the hashes its source publishes, kept read-only and re-hashed on a
schedule, and nothing is deleted because of what happens upstream.

<p align="center">
  <img alt="ModelLocker in six slides: manage your local AI models; your own local copy, auto-update or lock it; every model pinned and verified; know what runs where and how fast; load from your network, not the internet; one place for every model" src="docs/tour.gif" width="720"><br>
  <sub><a href="https://github.com/spoisseroux/modellocker/releases/download/v0.3.3/modellocker-16x9.mp4">Full 32-second video with sound (MP4)</a></sub>
</p>

![The library: every model with its kind, format, where it runs and when it was last checked](docs/library.png)

## Install

You need Docker with Compose v2. One command:

```sh
curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh
```

Then open http://localhost:8770. It installs to `~/modellocker`, and running it again upgrades without touching
your settings. The [install guide](docs/install.md) covers doing it by hand, choosing where models are stored,
and reaching it from other machines (it only listens on localhost until you change that;
[Tailscale](docs/tailscale.md) is the easy way). Templates for
**Unraid, TrueNAS SCALE and Synology** are in [deploy/](deploy/).

## What it does

- **Start with a good set.** A hand-checked starter list of open models (language, image, audio, video, embeddings)
  shows which run at full speed on your machine; tick the ones you want.
- **Find models.** Search Hugging Face, Ollama and ModelScope (or Civitai) from one box, see every quantization with
  its size and whether it fits your GPU, and peek inside a GGUF before downloading. Plain file URLs work too
  ([sources](docs/sources.md)).
- **Archive them.** Each download is pinned to a commit, verified file by file, then made read-only. Downloads can
  be paused, resumed, cancelled and run in parallel, and errors say what to do in plain language.
- **Import what you have.** A Hugging Face cache, an Ollama models folder or loose GGUFs are hashed and copied in
  ([import](docs/import.md)).
- **Load them anywhere.** `ollama pull nas.your-tailnet.ts.net/...`, `HF_ENDPOINT=https://nas.your-tailnet.ts.net/hf`, and
  stable URLs per alias for llama.cpp; LM Studio and ComfyUI sync with one command; or push straight to an Ollama
  server ([connect](docs/connect.md)).
- **Know what fits where, and how fast.** Describe each computer (several GPUs, Apple unified memory, RAM type), by
  hand or with one command on each. Every model gets an estimate of how it would split across the GPUs and RAM, and a rough
  tokens per second, so a 2×3090 box and a laptop each get a straight answer. Aliases can pick a different model per machine
  ([machines](docs/machines.md)).
- **One endpoint for your harnesses.** OpenHands, Continue, Open WebUI or aider point at `/v1` and pick from every
  archived model; ModelLocker hands each request to llama-swap, Ollama or LM Studio on the machine that fits it, and
  writes the llama-swap config for you ([harnesses](docs/harnesses.md)).
- **Agent-first.** A built-in MCP server with scoped API keys (enforced once sign-in is on) lets Claude Code, Codex or any MCP client search the
  archive, download, check what fits and get load commands. An agent can install, configure and run the whole thing
  without the web UI ([agents](docs/agents.md)).
- **On a NAS or on the GPU box.** Running on the same computer as the models, tools load files in place with no
  second copy, and heavy checks wait for a maintenance window ([same machine](docs/same-machine.md)).
- **Keep current, or keep as is.** Weekly upstream checks, and per model a choice: **Auto-update** (verified, with
  size-limit and license-change guards), **Ask me** (an Update available badge, with Update or Dismiss), or
  **Don't update**. Aliases can upgrade to the best-scoring model that fits, and pruning has a dry run first
  ([keeping current](docs/keeping-current.md)).
- **Store it your way.** Several locations (fast SSD, big array) with verified moves, off-site copies on S3, R2,
  B2 or MinIO, and a registry you can rebuild from the files themselves ([storage](docs/storage.md)).
- **Careful defaults.** The default install listens on localhost only. Sign-in is off until you set a password;
  the NAS templates, which open the port to your network, ask for one before showing anything, and the app warns on
  every page while it is reachable without one. The container is read-only with no capabilities, runs as a normal
  user, and nothing downloaded is ever run ([security](docs/security.md)).

![A model page: what fits on each machine and how fast, its Updates choice, and the commands to load it](docs/screenshots/model.png)

## Built to keep models for years

- **Exact copies.** Each revision is pinned to an upstream commit (a version id or digest for Civitai, Ollama and
  plain URLs). Weights are checked against the source's SHA-256, small repo files against their git hash, and the
  few files a source publishes no hash for are marked "not checked" ([per source](docs/sources.md)). The model card,
  license, config, tokenizer and chat template are kept with the weights.
- **Checked, not just stored.** Files get read-only permissions (a guard against accidents, not a lock), and
  every file is re-hashed every 90 days. Damage is
  reported with the exact file and how to fix it.
- **Lock what matters.** A model set to Don't update is never checked or offered a new version: it stays the
  version you chose.
- **Survives upstream.** When a repo is deleted, gated, renamed or changes license, you're told, and your copy stays:
  ModelLocker won't delete a model that is gone upstream, and pinned revisions are never pruned.
- **Readable without ModelLocker.** Plain folders of the original files, each with a JSON manifest of hashes and
  sources. The registry can be rebuilt from the folders alone.
- **More than one copy.** Several storage locations with verified moves, and off-site backups to any S3-compatible
  storage.

## How it compares

- **A shared folder or Hugging Face cache on the NAS** stores files, but nothing pins them to a commit, checks them,
  or tells you which machine can run them, and every tool needs its own path setup.
- **Ollama, LM Studio and similar apps** keep their own store on each computer. ModelLocker is the copy they pull
  from, at LAN speed, so each model is downloaded from the internet once.
- **llama-swap, Open WebUI and other runners** run models. ModelLocker keeps them and routes requests to them
  through `/v1`; use both.
- **Artifact registries (Artifactory, Nexus)** can proxy Hugging Face, but they're built for company package
  management, not a homelab with a few GPUs.

## Upgrading

```sh
cd ~/modellocker && docker compose pull && docker compose up -d
```

The registry migrates itself on start and keeps a copy of the old one first. Notes for each version are in
[docs/upgrading.md](docs/upgrading.md), and every change is in the [changelog](CHANGELOG.md).

## Docs

[Install](docs/install.md) · [Connect tools](docs/connect.md) · [Agents (MCP)](docs/agents.md) ·
[Machines](docs/machines.md) · [Sources](docs/sources.md) · [Import](docs/import.md) · [Keeping current](docs/keeping-current.md) ·
[Storage and backups](docs/storage.md) · [Security](docs/security.md) · [Configuration](docs/configuration.md) ·
[Harnesses (OpenAI API)](docs/harnesses.md) · [Same machine](docs/same-machine.md) ·
[Tailscale](docs/tailscale.md) · [Reverse proxy](docs/reverse-proxy.md) · [Dashboards and monitoring](docs/integrations.md) ·
[Network connections](docs/privacy.md) · [Upgrading](docs/upgrading.md) · [Development](docs/development.md)

## Contributing

Bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[code of conduct](CODE_OF_CONDUCT.md). The HTTP API is described at `/api/openapi.json` on your server. Please report security problems
privately, as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). ModelLocker is an independent project and is not affiliated with Hugging Face, Ollama, Civitai or
ModelScope. Models you archive keep their own licenses, which ModelLocker records for each one.
