# Configuration

`.env` holds compose settings; `modellocker.env` holds secrets and app settings (both are read by the container).

| Setting | Default | Meaning |
|---|---|---|
| `MODELLOCKER_MODELS_DIR`, `MODELLOCKER_DATA_DIR` | `./library`, `./data` | archive folder; registry folder (local disk) |
| `MODELLOCKER_IMPORT_DIR` / `MODELLOCKER_IMPORT_DIRS` | `./import` / `/import` | folders offered on Import |
| `PUID`, `PGID` | 1000 | user the container runs as |
| `MODELLOCKER_BIND`, `MODELLOCKER_PORT` | `127.0.0.1`, 8770 | listen address |
| `MODELLOCKER_PUBLIC_URL` | | base URL other machines use, for copyable commands |
| `MODELLOCKER_RUNNER_NAME`, `_VRAM_GB`, `_RAM_GB` | my-pc, 12, 64 | the machine models run on, for fit marks |
| `MODELLOCKER_EVALS` | published | `published`, `local` or `off` (per-model override) |
| `MODELLOCKER_OLLAMA` | | Ollama servers to push to, `name=url,...` |
| `MODELLOCKER_PASSWORD_HASH` | | enables sign-in ([security](security.md)) |
| `MODELLOCKER_DOWNLOADS` | open | `key` = pulls need an API key |
| `MODELLOCKER_ANON_SCOPES` | read (none with a password) | what agents may do without a key |
| `MODELLOCKER_PARALLEL_DOWNLOADS` | 1 | downloads at once, 1 to 4 (also on Jobs) |
| `MODELLOCKER_CAP_GB` | 1000 | archive size cap |
| `MODELLOCKER_KEEP_REVISIONS` | 2 | revisions kept per model before pruning is suggested |
| `MODELLOCKER_PRUNE`, `_GRACE_DAYS` | off, 7 | scheduled pruning ([keeping current](keeping-current.md)) |
| `MODELLOCKER_REGISTRY_SNAPSHOTS` | 14 | daily registry copies kept ([storage](storage.md#if-the-registry-is-lost)) |
| `MODELLOCKER_LOCATIONS`, `MODELLOCKER_DEFAULT_LOCATION` | | extra storage ([storage](storage.md)) |
| `MODELLOCKER_S3_URL`, `_ENDPOINT`, `_REGION`, `_AUTO` | | off-site copies |
| `MODELLOCKER_WATCH_HOURS` | 168 | upstream check interval |
| `MODELLOCKER_WATCH_AUTHORS` | | Hugging Face orgs whose new releases show under Discovered |
| `MODELLOCKER_NOTIFY_URL` | | webhook for the check summary (`{"text": ...}`) |
| `HF_TOKEN`, `CIVITAI_TOKEN` | | for gated repos and some Civitai files |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | | for S3 |
