# Development

ModelLocker is Python 3.11+ (FastAPI, Jinja templates, SQLite) with no front-end build step.

## Run the tests

In Docker, the same way CI does:

```sh
docker build -t modellocker:local .
docker run --rm --entrypoint python modellocker:local -m pytest -q
```

Or locally:

```sh
pip install -c requirements.lock -e ".[test,s3]" && pytest -q
```

Tests use fake Hugging Face, Civitai, ModelScope, Ollama and S3 back ends; nothing touches the network.

## Run the app from source

```sh
docker build -t modellocker:local . && MODELLOCKER_IMAGE=modellocker:local docker compose up -d
```

`python -m modellocker demo --yes` fills an empty registry with demo data, for screenshots and trying the UI
(see [install](install.md#try-it-with-demo-data)).

## Dependencies

Exact versions are pinned in `requirements.lock`, which the image and CI install with `-c requirements.lock`.
After changing dependencies in `pyproject.toml`, regenerate it with the image's Python:

```sh
docker run --rm -v "$PWD":/src:ro python:3.13-slim sh -c '
  cp -r /src /w && cd /w && pip install -q ".[test,s3]" &&
  head -2 /src/requirements.lock && pip freeze --exclude modellocker' > requirements.lock.new &&
  mv requirements.lock.new requirements.lock
```

## Releases

1. Bump the version in `modellocker/__init__.py` and `pyproject.toml`.
2. Add a section to `CHANGELOG.md` (the release notes are taken from it).
3. `git tag v0.3.0 && git push origin v0.3.0`.

CI runs the tests, builds amd64 and arm64 images to `ghcr.io/spoisseroux/modellocker` (tagged with the version,
`<major>.<minor>` and `latest`) and publishes a GitHub release.
