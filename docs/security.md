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

Without a password ModelLocker also only answers to addresses a web page can't take over: IP addresses, short names
(`http://nas:8770`), local names (`.local`, `.lan`, `.home.arpa`, `.ts.net`) and the address you set as
`MODELLOCKER_PUBLIC_URL`. Another domain gets a short error instead of the app; add it to `MODELLOCKER_ALLOWED_HOSTS`
(comma-separated) or set a password. This stops DNS rebinding: a site you visit pointing its own name at your server.
Behind a reverse proxy on your own domain, that usually means `MODELLOCKER_ALLOWED_HOSTS=models.example.com`.
`/healthz` answers on any name, for uptime checks.

## What it fetches

ModelLocker downloads whatever URL you add, including addresses on your own network, so anyone who may add models
can make it read a page on your LAN and keep the result. It refuses link-local and cloud metadata addresses
(`169.254.x.x`, `fe80::`, `100.100.100.200`, `fd00:ec2::254`), on every redirect hop. With a password set, only
signed-in people and API keys with the `queue` scope can add models.

Tokens given to agents (`set_source_key`) and secret settings are shown as `(hidden)` in the agent log.

## The container

Read-only root filesystem, all capabilities dropped, `no-new-privileges`, runs as your `PUID`, no Docker socket.

## Downloads

- Nothing downloaded is ever imported or run; `trust_remote_code` is not used anywhere.
- Pickle weights (`.bin .pt .pth .ckpt .pkl`) are skipped when a safetensors/GGUF copy exists; pickle-only repos go
  to `quarantine/`.
- Model cards are shown as escaped text. POSTs must come from the app's own origin.
- Files from upstream with unsafe paths (`..`, absolute) are refused.
