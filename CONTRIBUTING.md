# Contributing

Thanks for helping. Bug reports, fixes and docs improvements are all welcome.

## Before you start

- **Bugs**: open an issue with the version (from `/healthz`), how you run it (Compose, Unraid, TrueNAS,
  Synology) and what happened. Logs from `docker compose logs modellocker` help a lot.
- **Features**: open an issue first to talk it through, so your time isn't spent on something that doesn't fit.
- **Security problems**: see [SECURITY.md](SECURITY.md). Please don't open a public issue.

## Working on the code

The app is Python (FastAPI, Jinja templates, SQLite) with no front-end build step. Setup, tests and the
dependency lock file are covered in [docs/development.md](docs/development.md). In short:

```sh
docker build -t modellocker:local .
docker run --rm --entrypoint python modellocker:local -m pytest -q
```

## Using an AI agent

Agents are welcome. [AGENTS.md](AGENTS.md) has the map, the commands and the house rules; Claude Code, Codex and
most other agents read it automatically. You are still responsible for what you submit: run the tests, read the
diff, and say in the pull request if an agent wrote most of it.

Maintainers can mention `@claude` in an issue or pull request to have Claude answer, review or push a fix, or add
the `claude-review` label to a pull request for a review. Only maintainers can start either.

## Pull requests

- Keep each pull request to one change, with a test when it changes behaviour.
- Tests must pass; CI runs them on every pull request.
- Add a line under a new heading at the top of [CHANGELOG.md](CHANGELOG.md) if users will notice the change.
- New settings need a row in [docs/configuration.md](docs/configuration.md) and, if they belong in `.env`, an
  entry in `compose.yaml` and `.env.example`.

By contributing you agree that your work is released under the [MIT license](LICENSE).
