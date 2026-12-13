# Agents (MCP)

`http://nas:8770/mcp` is an MCP server (Streamable HTTP):

```sh
claude mcp add --transport http modellocker http://nas:8770/mcp --header "Authorization: Bearer $MODELLOCKER_KEY"
```

| Scope | Tools |
|---|---|
| `read` | `server_status` (version, update, storage, jobs, what's left to set up), `list_settings` (the webhook URL is hidden), `list_sources`, `search_library` (text, category, collection, "fits my GPU"), `model_details`, `how_to_use`, `list_aliases`, `list_collections`, `job_status`, `check_updates`, `review_update`, `search_huggingface`, `inspect_huggingface_repo` (quants, fit, GGUF header), `scan_imports` |
| `queue` | `add_model` (`lock` or `auto_update` sets its Updates choice; default from the Settings page), `download_model`, `verify_model`, `import_models`, `control_job` (pause, resume, cancel), `push_to_ollama`, `move_revision`, `backup_revision`, `restore_revision` |
| `mutate` | `set_settings` (anything on the Settings page that no environment variable locks), `set_source_key` (Hugging Face or Civitai token), `test_source_key`, `lock_model` (unlocking checks the model right away), `set_auto_update` (Auto-update or Ask me; turning it on unlocks and checks right away), `skip_update` (stay on the archived revision), `set_alias`, `set_alias_policy`, `add_to_collection`, `delete_revision` (needs the revision id as confirmation; pinned and aliased revisions are refused) |

Create keys on the **Connect** page, or:

```sh
docker compose exec modellocker python -m modellocker keys create claude-code --scopes read,queue
docker compose exec modellocker python -m modellocker keys list
docker compose exec modellocker python -m modellocker keys revoke claude-code
```

Keys are shown once and stored hashed. Without a key, agents get `MODELLOCKER_ANON_SCOPES` (default `read`,
nothing once a password is set). Every call, allowed or refused, is logged on the Connect page. Browsers on other
sites cannot call `/mcp`: cross-origin requests are refused.

For scripts without MCP, `GET /api/use?model=best-coding` returns the load command for each tool.

## Set it up with an agent, no browser needed

An agent with a shell on the server can install, configure and run ModelLocker end to end. Give it this page, or
`http://nas:8770/llms.txt` once it's running. The steps:

```sh
# 1. Install (or upgrade: re-running keeps settings and data)
curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh

# 2. A key for the agent itself, printed once
docker compose -f ~/modellocker/compose.yaml exec modellocker python -m modellocker keys create setup-agent --scopes read,queue,mutate

# 3. Source tokens, read from stdin so they never land in shell history or process lists
printf %s "$HF_TOKEN" | docker compose -f ~/modellocker/compose.yaml exec -T modellocker python -m modellocker source-key set huggingface

# 4. What's left to do
docker compose -f ~/modellocker/compose.yaml exec modellocker python -m modellocker status
```

`status` (or `GET /api/status`, or the `server_status` tool) returns JSON with the version and any update, model and
storage counts, running jobs, machines, keys, which sources have tokens, and a `setup_todo` list in plain words.
Work through `setup_todo` until it's empty. From there, everything in the web UI has an MCP tool:
`search_huggingface` and `download_model` to fill the archive, `set_alias` to name the models you use, and
`how_to_use` for the command each tool needs.

Tokens saved this way are stored in the registry and take effect at once. A token in the environment
(`HF_TOKEN`, `CIVITAI_TOKEN` in `modellocker.env`) always wins over a saved one. Neither is ever shown again: pages
and tools only say whether one is set and its last four characters.

### Keeping it running

- **Updates**: `server_status` says when a new release is out (ModelLocker checks GitHub once a day; turn that off
  with `MODELLOCKER_UPDATE_CHECK=0`). Upgrading is `install.sh` again, or `docker compose pull && docker compose up -d`.
- **Health**: `GET /healthz` returns 200 with the version, or 503 if the worker stopped.
- **Problems**: failed jobs show in `server_status` and `job_status`, with the error in plain words.
