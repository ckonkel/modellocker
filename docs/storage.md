# Storage and backups

## Locations

The archive root is location `main`. Add more with `AI_LIBRARY_LOCATIONS=fast=/fast,cold=/cold` and mount each
folder in `compose.yaml`. `AI_LIBRARY_DEFAULT_LOCATION` picks where new models go; each model can override it
(**Edit details > New revisions go to**). **Move** on a revision copies it, re-hashes every file at the
destination, and only then removes the old copy. **Storage** shows usage and free space per location.

## Off-site copies (S3)

```sh
AI_LIBRARY_S3_URL=s3://my-bucket/ai-library
AI_LIBRARY_S3_ENDPOINT=https://<account>.r2.cloudflarestorage.com   # omit for AWS
AI_LIBRARY_S3_REGION=auto                                          # if your provider needs one
AI_LIBRARY_S3_AUTO=1                                               # back up every new revision
```

Put `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in `ai-library.env`. Works with AWS, Cloudflare R2,
Backblaze B2, Wasabi and MinIO. Objects carry their SHA-256; a second backup skips what is already there. A
revision marked damaged or deleted can be **restored** from its model page, and every restored file is re-hashed.

## Size cap

`AI_LIBRARY_CAP_GB` (default 1000): a download that would pass it is refused before it starts.
