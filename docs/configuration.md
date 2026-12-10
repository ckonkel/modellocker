# Configuration

`.env` holds compose settings; `ai-library.env` holds secrets and app settings (both are read by the container).

| Setting | Default | Meaning |
|---|---|---|
| `AI_LIBRARY_MODELS_DIR`, `AI_LIBRARY_DATA_DIR` | `./library`, `./data` | archive folder; registry folder (local disk) |
| `AI_LIBRARY_IMPORT_DIR` / `AI_LIBRARY_IMPORT_DIRS` | `./import` / `/import` | folders offered on Import |
| `PUID`, `PGID` | 1000 | user the container runs as |
| `AI_LIBRARY_BIND`, `AI_LIBRARY_PORT` | `127.0.0.1`, 8770 | listen address |
| `AI_LIBRARY_PUBLIC_URL` | | base URL other machines use, for copyable commands |
| `AI_LIBRARY_RUNNER_NAME`, `_VRAM_GB`, `_RAM_GB` | my-pc, 12, 64 | the machine models run on, for fit marks |
| `AI_LIBRARY_EVALS` | published | `published`, `local` or `off` (per-model override) |
| `AI_LIBRARY_OLLAMA` | | Ollama servers to push to, `name=url,...` |
| `AI_LIBRARY_PASSWORD_HASH` | | enables sign-in ([security](security.md)) |
| `AI_LIBRARY_DOWNLOADS` | open | `key` = pulls need an API key |
| `AI_LIBRARY_ANON_SCOPES` | read (none with a password) | what agents may do without a key |
| `AI_LIBRARY_PARALLEL_DOWNLOADS` | 1 | downloads at once, 1 to 4 (also on Jobs) |
| `AI_LIBRARY_CAP_GB` | 1000 | archive size cap |
| `AI_LIBRARY_KEEP_REVISIONS` | 2 | revisions kept per model before pruning is suggested |
| `AI_LIBRARY_PRUNE`, `_GRACE_DAYS` | off, 7 | scheduled pruning ([keeping current](keeping-current.md)) |
| `AI_LIBRARY_REGISTRY_SNAPSHOTS` | 14 | daily registry copies kept ([storage](storage.md#if-the-registry-is-lost)) |
| `AI_LIBRARY_LOCATIONS`, `AI_LIBRARY_DEFAULT_LOCATION` | | extra storage ([storage](storage.md)) |
| `AI_LIBRARY_S3_URL`, `_ENDPOINT`, `_REGION`, `_AUTO` | | off-site copies |
| `AI_LIBRARY_WATCH_HOURS` | 168 | upstream check interval |
| `AI_LIBRARY_WATCH_AUTHORS` | | Hugging Face orgs whose new releases show under Discovered |
| `AI_LIBRARY_NOTIFY_URL` | | webhook for the check summary (`{"text": ...}`) |
| `HF_TOKEN`, `CIVITAI_TOKEN` | | for gated repos and some Civitai files |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | | for S3 |
