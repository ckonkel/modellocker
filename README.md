<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.png">
    <img alt="ModelLocker" src="docs/brand/banner-light.png" width="560">
  </picture>
</p>

<p align="center">
  <b>Your own verified archive of open-weight AI models.</b><br>
  Pinned, checksummed, and served to Ollama, llama.cpp, Hugging Face tools and agents from your own server.
</p>

<p align="center">
  <a href="https://github.com/spoisseroux/modellocker/actions/workflows/test.yml"><img alt="Tests" src="https://github.com/spoisseroux/modellocker/actions/workflows/test.yml/badge.svg"></a>
  <a href="https://github.com/spoisseroux/modellocker/releases"><img alt="Release" src="https://img.shields.io/github/v/release/spoisseroux/modellocker"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

Models disappear. Repos get deleted, gated or relicensed, and "latest" quietly changes under you. ModelLocker keeps
your own copy: every file is pinned to an upstream commit, checked against the publisher's SHA-256, and stored
read-only. It runs as one small container next to your NAS, shows what fits your GPU and how each model scores,
and lets every machine on your network load models from it instead of the internet.

![The library](docs/library.png)

## Install

You need Docker with Compose v2. One command:

```sh
curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh
```

Then open http://localhost:8770. It installs to `~/modellocker`, and running it again upgrades without touching
your settings. The [install guide](docs/install.md) covers doing it by hand, choosing where models are stored,
and reaching it from other machines (it only listens on localhost until you change that). Templates for
**Unraid, TrueNAS SCALE and Synology** are in [deploy/](deploy/).

## What it does

- **Find models.** Browse Hugging Face in the app, see every quantization with its size and whether it fits your
  GPU, and peek inside a GGUF before downloading. Civitai, ModelScope, the Ollama library and plain file URLs work
  too ([sources](docs/sources.md)).
- **Archive them.** Each download is pinned to a commit, verified file by file, then made read-only. Downloads can
  be paused, resumed, cancelled and run in parallel, and errors say what to do in plain language.
- **Import what you have.** A Hugging Face cache, an Ollama models folder or loose GGUFs are hashed and copied in
  ([import](docs/import.md)).
- **Load them anywhere.** `ollama pull nas:8770/...`, `HF_ENDPOINT=http://nas:8770/hf`, llama.cpp, LM Studio,
  stable URLs per alias, or push straight to an Ollama server ([connect](docs/connect.md)).
- **Know what fits where.** List the computers that run your models (by hand, or with one command on each) and
  see which models fit each one's GPU. Aliases can pick a different model per machine ([machines](docs/machines.md)).
- **Work with agents.** A built-in MCP server with scoped API keys lets Claude Code, Codex or any MCP client search
  the archive, check what fits and get load commands ([agents](docs/agents.md)).
- **Keep current, or keep as is.** Weekly upstream checks, a lock for models that should never change, a review of
  what changed before you update, aliases that upgrade to the best-scoring model that fits, and scheduled pruning
  with a dry run first ([keeping current](docs/keeping-current.md)).
- **Store it your way.** Several locations (fast SSD, big array) with verified moves, off-site copies on S3, R2,
  B2 or MinIO, and a registry you can rebuild from the files themselves ([storage](docs/storage.md)).
- **Safe by default.** Optional sign-in, a read-only container with no capabilities, and nothing downloaded is
  ever run ([security](docs/security.md)).

![Pulling a model with Ollama from the archive, and an agent finding a model over MCP](docs/demo.gif)

<table>
  <tr>
    <td><img alt="A model page with versions, files and load commands" src="docs/screenshots/model.png"></td>
    <td><img alt="The Connect page with setup for Ollama, Hugging Face tools and agents" src="docs/screenshots/connect.png"></td>
  </tr>
  <tr>
    <td><img alt="Storage locations and backups" src="docs/screenshots/storage.png"></td>
    <td><img alt="The library in dark mode" src="docs/screenshots/library-dark.png"></td>
  </tr>
</table>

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
[Upgrading](docs/upgrading.md) · [Development](docs/development.md)

## Contributing

Bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Please report security problems
privately, as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). ModelLocker is an independent project and is not affiliated with Hugging Face, Ollama, Civitai or
ModelScope. Models you archive keep their own licenses, which ModelLocker records for each one.
