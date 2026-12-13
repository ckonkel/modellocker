# Working on ModelLocker

Instructions for AI coding agents (Claude Code, Codex, Copilot and others) and a quick map for human contributors.
Read [CONTRIBUTING.md](CONTRIBUTING.md) too.

## What it is

A self-hosted model manager, server and archive for open-weight AI models. It runs as one container, usually on a NAS: it downloads models,
pins and SHA-256-verifies every file, makes them read-only, and serves them to Ollama, llama.cpp, Hugging Face
tools and agents (MCP) on the local network. The computers that run the models are separate **machines**.

## Map

| Path | What |
|------|------|
| `modellocker/web.py` | FastAPI app: every page and HTTP route (`create_app`) |
| `modellocker/worker.py`, `fetch.py` | download queue, resumable downloads, verification |
| `modellocker/db.py` | SQLite schema, migrations, `export()` and manifests |
| `modellocker/agent.py` | MCP server, tool list (`TOOLS`) and API keys |
| `modellocker/registry.py`, `serve.py` | Ollama registry and Hugging Face-compatible endpoints |
| `modellocker/machines.py`, `fit.py` | machines and the GPU fit estimate |
| `modellocker/policies.py`, `prune.py`, `watch.py` | alias policies, pruning, upstream checks and automatic updates (`watch.auto_update`) |
| `modellocker/sources.py`, `providers.py`, `hfapi.py` | Hugging Face, Civitai, ModelScope, Ollama, URL sources |
| `modellocker/templates/`, `static/` | Jinja templates and one CSS file, no build step |
| `tests/` | pytest; fakes for every upstream, no network |
| `deploy/` | TrueNAS, Unraid and Synology templates |
| `docs/` | user docs, linked from the README |

## Commands

```sh
pip install -c requirements.lock -e ".[test,s3]"   # Python 3.11+
pytest -q                                          # all tests, about a minute
ruff check --select E9,F63,F7,F82 .                # what CI lints
python -m modellocker demo --yes                   # demo data in an empty registry (MODELLOCKER_ROOT, _DB)
```

Or in Docker, as CI does: `docker build -t modellocker:local . && docker run --rm --entrypoint python modellocker:local -m pytest -q`.

## Rules

- **Tests come with behaviour changes.** Add or update a test in `tests/` for every route, setting or fix. Use the
  fakes in `tests/test_library.py` (`FakeApi`, `FakeRepo`); never reach the network.
- **Never weaken verification.** Files are hashed before they count as archived and are read-only afterwards.
  Nothing downloaded is ever executed. Don't add code that runs, imports or unpickles model files.
- **Schema changes are migrations** in `db.py` that work on an existing registry, and new tables belong in
  `export()` and `recovery.py` so backups and `rebuild` keep them.
- **Settings:** a new `MODELLOCKER_*` setting goes in `config.py`, `docs/configuration.md`, and `.env.example` /
  `compose.yaml` or `modellocker.env.example` (secrets in `modellocker.env`, compose-level settings in `.env`).
- **Writing for users:** plain language in the UI and docs. Say what happened and what to do, avoid jargon and
  internal names, use sentence case, and no emoji. Name things the way the UI does (Library, Machines, Aliases).
- **Dependencies:** add to `pyproject.toml` and regenerate `requirements.lock` (see `docs/development.md`). Keep the
  image small; prefer the standard library.
- **Users notice it?** Add a bullet at the top of `CHANGELOG.md` under the unreleased version, and update the docs
  page it touches.
- **Keep it generic.** No hostnames, IPs, usernames, tokens or personal paths in code, tests, docs or screenshots.

## Pull requests

One change per pull request, with a title that says what changes for users. Fill in the template: what changed,
how you tested it. CI must pass (tests, lint, a multi-arch image build). If an agent wrote most of it, say which.
