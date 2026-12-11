# Security

## Sign-in

```sh
docker run --rm -it ghcr.io/spoisseroux/modellocker hash-password
```

Put the result in `modellocker.env` in single quotes: `MODELLOCKER_PASSWORD_HASH='pbkdf2_sha256$...'`. In a compose
file (the NAS templates), write every `$` in the hash as `$$`. Or set `MODELLOCKER_PASSWORD` to a plain password and
it is hashed at startup. The web UI
then needs the password (signed session cookie, rate-limited login, *Sign out everywhere*). Tools and agents use
API keys from the Connect page. Pulls (Ollama, `/hf`, file URLs) stay open on your network unless you set
`MODELLOCKER_DOWNLOADS=key`; then they need a key too (`Authorization: Bearer ...`).

Without a password, keep the app on localhost or a private network ([Tailscale](tailscale.md) works well), or put a reverse proxy
with authentication in front.

## The container

Read-only root filesystem, all capabilities dropped, `no-new-privileges`, runs as your `PUID`, no Docker socket.

## Downloads

- Nothing downloaded is ever imported or run; `trust_remote_code` is not used anywhere.
- Pickle weights (`.bin .pt .pth .ckpt .pkl`) are skipped when a safetensors/GGUF copy exists; pickle-only repos go
  to `quarantine/`.
- Model cards are shown as escaped text. POSTs must come from the app's own origin.
- Files from upstream with unsafe paths (`..`, absolute) are refused.
