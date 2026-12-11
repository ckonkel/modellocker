# Upgrading

```sh
cd ~/modellocker
cp -a data data.bak-$(date +%F)          # the registry; upgrades never touch the models folder
docker compose pull && docker compose up -d
```

Or run `install.sh` again: it does the same and keeps your settings.

The registry migrates itself on start. New tables and columns are added and nothing is dropped. The first start of
a new version also keeps the old registry as `library/registry-backups/before-<version>-*.sqlite3`.

To go back, restore `data.bak-*` and pin the previous version in `.env`, for example
`MODELLOCKER_IMAGE=ghcr.io/spoisseroux/modellocker:0.3.0`.

Images are tagged `:latest`, `:<major>.<minor>` (patch updates only) and `:<version>`. Pin `:<major>.<minor>` if
you only want fixes.

## Before each upgrade

Read that version's section in the [changelog](../CHANGELOG.md). When `compose.yaml` or `.env.example` change, take
the new `compose.yaml` and compare your `.env` with `.env.example`; `install.sh` fetches the new `compose.yaml` for
you and leaves `.env` alone.

## Version notes

### 0.3.0

- Your `MODELLOCKER_RUNNER_*` settings become the first machine on the **Machines** page. Later changes to them are
  ignored: edit the machine there instead. Existing alias profiles other than `default` need a machine of the same
  name before you can set new aliases for them; pulling by those profiles keeps working.
- If you ran the pre-release under its old name, ai-library: rename `ai-library.env` to `modellocker.env` and every
  `AI_LIBRARY_*` setting to `MODELLOCKER_*`, and switch the image to `ghcr.io/spoisseroux/modellocker`. Existing
  libraries keep working; their `ai-library-manifest.json` files are still read.
- Running without Compose: the listen port setting is now `MODELLOCKER_LISTEN_PORT`.
