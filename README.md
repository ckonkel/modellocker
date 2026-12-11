# Modellocker

**Your own archive of open-weight AI models.** Every file is pinned to a commit and checked against the publisher's
SHA-256. It shows what runs on your GPU and how each model scores, and serves the models to Ollama, llama.cpp,
Hugging Face tools and agents from your own server. Your copies survive deletions, gating and license changes
upstream. It runs as one small container next to your NAS.

![The library](docs/library.png)

![Pull with Ollama from the archive; an agent finds a model over MCP](docs/demo.gif)

## Install

```sh
mkdir -p modellocker/library modellocker/data && cd modellocker
curl -fsSLO https://raw.githubusercontent.com/spoisseroux/modellocker/main/compose.yaml
curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/.env.example -o .env
PUID=$(id -u) PGID=$(id -g) docker compose up -d
```

Open http://localhost:8770. Or run `curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh`,
which does the same and keeps your settings on upgrade. Templates for **Unraid, TrueNAS and Synology** are in
[deploy/](deploy/). See [docs/install.md](docs/install.md).

## What it does

- **Find models**: browse Hugging Face in the app, see every quantization with its size and whether it fits your GPU,
  and peek inside a GGUF before downloading. It also takes Civitai, ModelScope, the Ollama library and plain file
  URLs ([sources](docs/sources.md)).
- **Archive them**: each download is pinned to a commit, verified file by file, then made read-only. You can pause,
  resume, cancel and run downloads in parallel. Errors say what to do in plain language.
- **Import what you have**: a Hugging Face cache, an Ollama models folder or loose GGUFs, hashed and copied in
  ([import](docs/import.md)).
- **Load them anywhere**: `ollama pull nas:8770/...`, `HF_ENDPOINT=http://nas:8770/hf`, llama.cpp, LM Studio, stable
  URLs per alias, or push straight to an Ollama server ([connect](docs/connect.md)).
- **Agents**: an MCP server with scoped API keys lets Claude Code, Codex or any MCP client search, check fit and get
  load commands ([agents](docs/agents.md)).
- **Keep current**: weekly upstream checks, a review of what changed before you update, alias policies that
  upgrade to the best-scoring model that fits, and scheduled pruning with a dry run first
  ([keeping current](docs/keeping-current.md)).
- **Storage**: several locations (fast SSD, big array) with verified moves, plus off-site copies on S3, R2, B2 or
  MinIO ([storage](docs/storage.md)).
- **Organize**: saved views and collections.
- **Safe by default**: optional sign-in, a read-only container with no capabilities, and nothing downloaded is
  ever run ([security](docs/security.md)).

## What's new in 0.2.1

The registry can now be recovered: daily snapshots next to the models and on S3, a copy before every upgrade,
and `rebuild` to re-make it from the models themselves. Also a stricter health check and pinned dependencies.

### 0.2.0

Explore Hugging Face with a quant picker and GGUF peek, folder import, update review with file reuse, pause and
cancel downloads, optional sign-in, multiple storage locations with S3 backups, plain-language errors, saved views
and collections, ModelScope, Ollama library and URL sources, alias upgrade policies, scheduled pruning, multi-arch
images and NAS templates. Full list: [CHANGELOG.md](CHANGELOG.md).

## Upgrading

```sh
docker compose pull && docker compose up -d
```

The database migrates itself on start; back up the `data` folder first. Version notes:
[docs/upgrading.md](docs/upgrading.md).

## Docs

[Install](docs/install.md) · [Connect tools](docs/connect.md) · [Agents (MCP)](docs/agents.md) ·
[Sources](docs/sources.md) · [Import](docs/import.md) · [Keeping current](docs/keeping-current.md) ·
[Storage and backups](docs/storage.md) · [Security](docs/security.md) · [Configuration](docs/configuration.md) ·
[Upgrading](docs/upgrading.md) · [Development](docs/development.md)

## License

MIT
