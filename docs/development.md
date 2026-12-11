# Development

```sh
pip install -e ".[test,s3]" && pytest -q
```

Dependencies are pinned in `requirements.lock`, which the image and CI install with `-c requirements.lock`. After
changing `pyproject.toml`, regenerate it in the image's Python:

```sh
docker run --rm -v "$PWD":/src:ro python:3.13-slim sh -c   'cp -r /src /w && cd /w && pip install -q ".[test,s3]" && pip freeze --exclude modellocker' > requirements.lock
```

(then put the two comment lines back at the top).

Tests use fake Hugging Face, Civitai, ModelScope, Ollama and S3 back ends; nothing touches the network.

Releases: bump `modellocker/__init__.py` and `pyproject.toml`, add a `CHANGELOG.md` section, then
`git tag v0.2.0 && git push --tags`. CI tests, builds amd64 and arm64 images to GHCR and cuts a GitHub release.

`python -m modellocker demo --yes` fills an empty registry with demo data for screenshots.
