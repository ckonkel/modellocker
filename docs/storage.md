# Storage and backups

## Locations

The archive root is location `main`. Add more with `MODELLOCKER_LOCATIONS=fast=/fast,cold=/cold` and mount each
folder in `compose.yaml`. `MODELLOCKER_DEFAULT_LOCATION` picks where new models go; each model can override it
(**Edit details > New revisions go to**). **Move** on a revision copies it, re-hashes every file at the
destination, and only then removes the old copy. **Storage** shows usage and free space per location.

## Off-site copies (S3)

```sh
MODELLOCKER_S3_URL=s3://my-bucket/modellocker
MODELLOCKER_S3_ENDPOINT=https://<account>.r2.cloudflarestorage.com   # omit for AWS
MODELLOCKER_S3_REGION=auto                                          # if your provider needs one
MODELLOCKER_S3_AUTO=1                                               # back up every new revision
```

Put `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in `modellocker.env`. Works with AWS, Cloudflare R2,
Backblaze B2, Wasabi and MinIO. Objects carry their SHA-256; a second backup skips what is already there. A
revision marked damaged or deleted can be **restored** from its model page, and every restored file is re-hashed.

## If the registry is lost

The models folder can always be read without the app, but the registry (`data/registry.sqlite3`) is what knows
about them. It is protected three ways:

- **Daily snapshots** in `<library>/registry-backups/` (the last 14, `MODELLOCKER_REGISTRY_SNAPSHOTS`), and one per
  weekday on S3 when off-site copies are set up. Snapshots leave out secrets: the sign-in secret (everyone
  signs in again after a restore), source tokens saved on the Connect page, and the webhook URL. Set those again
  after restoring one; tokens and the webhook given as environment variables need nothing.
- **Before an upgrade** changes the database, the old one is kept as `registry-backups/before-<version>-*.sqlite3`.
- **Rebuild from the models**: every revision folder carries `modellocker-manifest.json`, so the registry can be
  made again in place, with nothing copied.

Restore a snapshot:

```sh
docker compose stop
cp library/registry-backups/registry-<newest>.sqlite3 data/registry.sqlite3 && rm -f data/registry.sqlite3-wal data/registry.sqlite3-shm
docker compose start
```

No snapshot at all (new data folder, or the registry is damaged):

```sh
docker compose exec modellocker python -m modellocker rebuild --dry-run   # what it would add
docker compose exec modellocker python -m modellocker rebuild             # add it (--verify re-hashes every file)
```

Rebuild checks each file's size against the manifest (or its SHA-256 with `--verify`) and marks damaged revisions.
Aliases, collections, alias policies and model notes come back from `manifests/library.json`, which is refreshed
daily. It is safe to run on a working library: it only adds what is missing.

## Size cap

`MODELLOCKER_CAP_GB` (default 1000): a download that would pass it is refused before it starts.

## Community seeding (Pirate Face)

To share your archived open-weight Hugging Face models back to the community over BitTorrent without duplicating
files or granting write access to your archive, see [Seeding with Pirate Face](integrations.md#seeding-with-pirate-face).
