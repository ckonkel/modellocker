# Development

```sh
pip install -e ".[test,s3]" && pytest -q
```

Tests use fake Hugging Face, Civitai, ModelScope, Ollama and S3 back ends; nothing touches the network.

Releases: bump `ai_library/__init__.py` and `pyproject.toml`, add a `CHANGELOG.md` section, then
`git tag v0.2.0 && git push --tags`. CI tests, builds amd64 and arm64 images to GHCR and cuts a GitHub release.

`python -m ai_library demo --yes` fills an empty registry with demo data for screenshots.
