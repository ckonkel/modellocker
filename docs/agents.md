# Agents (MCP)

`http://nas:8770/mcp` is an MCP server (Streamable HTTP):

```sh
claude mcp add --transport http modellocker http://nas:8770/mcp --header "Authorization: Bearer $MODELLOCKER_KEY"
```

| Scope | Tools |
|---|---|
| `read` | `search_library` (text, category, collection, "fits my GPU"), `model_details`, `how_to_use`, `list_aliases`, `list_collections`, `job_status`, `check_updates`, `review_update`, `search_huggingface`, `inspect_huggingface_repo` (quants, fit, GGUF header), `scan_imports` |
| `queue` | `add_model`, `download_model`, `verify_model`, `import_models`, `control_job` (pause, resume, cancel), `push_to_ollama`, `move_revision`, `backup_revision`, `restore_revision` |
| `mutate` | `set_alias`, `set_alias_policy`, `add_to_collection`, `delete_revision` (needs the revision id as confirmation; pinned and aliased revisions are refused) |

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
