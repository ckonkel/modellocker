# Install

You need Docker with Compose v2, a disk or NAS share for the models, and local disk for the small SQLite registry.

## Four commands

```sh
mkdir -p ai-library/library ai-library/data && cd ai-library
curl -fsSLO https://raw.githubusercontent.com/OWNER/ai-library/main/compose.yaml
curl -fsSL https://raw.githubusercontent.com/OWNER/ai-library/main/.env.example -o .env
PUID=$(id -u) PGID=$(id -g) docker compose up -d
```

Open http://localhost:8770. Then edit `.env` to set where models go (`AI_LIBRARY_MODELS_DIR`), your GPU machine
(`AI_LIBRARY_RUNNER_VRAM_GB`, `_RAM_GB`) and the listen address, and run `docker compose up -d` again.

## One command

```sh
curl -fsSL https://raw.githubusercontent.com/OWNER/ai-library/main/install.sh | sh
```

It installs to `~/ai-library` (set `AI_LIBRARY_DIR` to change it), creates `.env` and `ai-library.env` once, and
pulls the image. Running it again upgrades and keeps your settings. Read the script first if you prefer:
it is about forty lines.

## NAS

- **Unraid**: copy [deploy/unraid/ai-library.xml](../deploy/unraid/ai-library.xml) to
  `/boot/config/plugins/dockerMan/templates-user/`, then *Docker > Add Container* and pick it.
- **TrueNAS SCALE 24.10+**: *Apps > Discover > Install via YAML* and paste
  [deploy/truenas/compose.yaml](../deploy/truenas/compose.yaml) after creating the two datasets it names.
- **Synology DSM 7.2+**: *Container Manager > Project > Create* with
  [deploy/synology/compose.yaml](../deploy/synology/compose.yaml).

Any other host: point `AI_LIBRARY_MODELS_DIR` at the share (an NFS or SMB mount is fine) and keep
`AI_LIBRARY_DATA_DIR` on local disk, because SQLite on a network share corrupts. `PUID`/`PGID` must own both folders.

## Reaching it from other machines

The default listens on `127.0.0.1` only. To use it from your LAN or tailnet, set `AI_LIBRARY_BIND` to that
address (or `0.0.0.0`), set `AI_LIBRARY_PUBLIC_URL=http://nas:8770` so copyable commands use the right host, and
either set a password ([security](security.md)) or keep the network private.

## Try it with demo data

```sh
mkdir -p demo-data demo-library
export AI_LIBRARY_DATA_DIR=./demo-data AI_LIBRARY_MODELS_DIR=./demo-library
docker compose run --rm ai-library demo --yes && docker compose up -d
```

This fills an empty registry with the 21-model starter list, scores, aliases and collections. The files are sparse
placeholders that use no disk space, so nothing actually loads. Use throwaway folders, as above.

## Starter set (real downloads)

21 models, ~147 GB (chat, coding, image, video, speech, embeddings, vision):

```sh
docker compose exec ai-library python -m ai_library.seed_import seed/starter-list.verified.json \
    --apply --descriptions seed/descriptions.json
docker compose exec ai-library python -m ai_library.benchmarks seed/benchmarks.json --apply
```

`python tools/verify_list.py seed/starter-list.json -o my-list.verified.json` re-pins a list to today's upstream
commits and reports sizes, licenses and gating first.

## From source

```sh
git clone https://github.com/OWNER/ai-library && cd ai-library
docker build -t ai-library:local . && AI_LIBRARY_IMAGE=ai-library:local docker compose up -d
```
