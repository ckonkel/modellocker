# Import models you already have

Mount the folder at `/import` (`MODELLOCKER_IMPORT_DIR` in `.env`; it is mounted read-only), or list several in
`MODELLOCKER_IMPORT_DIRS`. Then open **Import**, scan, tick what you want and import.

Recognized layouts:

- **Hugging Face cache** (`models--org--name/snapshots/<commit>/`): imported as that repo and commit, so update
  checks work. LFS files are checked against the hash in the cache.
- **Ollama models folder** (`manifests/` + `blobs/`): each model becomes `ollama:<name>:<tag>`, blobs checked
  against their digest, servable back to Ollama byte for byte.
- **An modellocker archive folder** (with `modellocker-manifest.json`): re-imported with its recorded hashes.
- **Loose files**: each GGUF/safetensors file, or a folder with `config.json`/`model_index.json`, becomes one model.

Every file is hashed; a mismatch with a known hash fails as "damaged" instead of importing a bad copy. By default
files are copied and the originals are left alone. **Hard-link** saves the space when the folder is on the same disk
as the archive, but it makes the originals read-only and needs a writable mount (drop the `:ro` in compose.yaml).
