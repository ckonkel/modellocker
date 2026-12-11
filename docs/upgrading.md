# Upgrading

```sh
cd modellocker
cp -a data data.bak-$(date +%F)          # the registry; the models folder is untouched by upgrades
docker compose pull && docker compose up -d
```

(or re-run `install.sh`). The database migrates itself on start: new tables and columns are added, nothing is
dropped. The first start of a new version also keeps the old registry as
`library/registry-backups/before-<version>-*.sqlite3`. To go back, restore `data.bak-*` and pin the previous image: `MODELLOCKER_IMAGE=ghcr.io/spoisseroux/modellocker:0.1`.

Images: `:latest`, `:<major>.<minor>` (patch updates only) and `:<version>`.

## 0.1 to 0.2

- The image now comes from GHCR; `compose.yaml` no longer builds from source. Building yourself:
  `docker build -t modellocker:local .` and `MODELLOCKER_IMAGE=modellocker:local`.
- Take the new `compose.yaml` (it adds the import mount and new settings) and compare `.env` with `.env.example`.
- Agents without a key keep `read` unless you set a password; then they need a key.
- Nothing is pruned automatically unless you set `MODELLOCKER_PRUNE=auto`.
