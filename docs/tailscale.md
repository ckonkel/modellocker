# Tailscale

ModelLocker is made for a private network, and Tailscale is the easiest one: every machine you run models on can
reach the archive, from home or away, without opening a port to the internet. With Tailscale's HTTPS, Ollama
pulls also work without `--insecure`.

Pick one of the three setups below.

## 1. Tailscale on the host, HTTPS with `tailscale serve` (recommended)

If the NAS or server already runs Tailscale, leave ModelLocker on localhost (the default) and let Tailscale serve it:

```sh
tailscale serve --bg 8770
```

It's now at `https://<host>.<your-tailnet>.ts.net`, with a real certificate, for devices on your tailnet only. Turn
on MagicDNS and HTTPS certificates in the Tailscale admin console first if you haven't. Then tell ModelLocker its
address, so the commands it shows you are right, in `.env`:

```sh
MODELLOCKER_PUBLIC_URL=https://nas.your-tailnet.ts.net
```

and pull without `--insecure`:

```sh
ollama pull nas.your-tailnet.ts.net/library/best-coding
```

Don't use `tailscale funnel`, which puts it on the public internet.

## 2. ModelLocker as its own tailnet device (sidecar)

For a host without Tailscale, or to give ModelLocker its own name: a Tailscale container joins your tailnet as
`modellocker`, and ModelLocker shares its network. Nothing is published on the host.

1. Create an auth key in the Tailscale admin console (Settings > Keys). A tagged, reusable key suits a server.
2. Copy [`deploy/tailscale/compose.tailscale.yaml`](../deploy/tailscale/compose.tailscale.yaml) and the
   `tailscale/` folder next to your `compose.yaml`, and add `TS_AUTHKEY=tskey-...` to `.env`.
3. Start both (Docker Compose 2.24 or newer):

   ```sh
   docker compose -f compose.yaml -f compose.tailscale.yaml up -d
   ```

It's at `https://modellocker.<your-tailnet>.ts.net`. Set `MODELLOCKER_PUBLIC_URL` to that. The `serve.json` in
the folder is what turns on HTTPS.

## 3. Listen on the Tailscale address

The quickest change: set `MODELLOCKER_BIND` in `.env` to the host's Tailscale IP (`tailscale ip -4`), and
`MODELLOCKER_PUBLIC_URL=http://nas:8770` with your MagicDNS name. It's plain HTTP, so Ollama needs `--insecure`.
Docker can only bind that address once Tailscale is up, so after a reboot the container may need a restart:
option 1 avoids this.

## Sign-in on a tailnet

Everyone on your tailnet can reach it. That's often just you; if you share the tailnet, or nodes with other
people, set a password ([security](security.md)) and, for pulls too, `MODELLOCKER_DOWNLOADS=key`. Tailscale ACLs can
also limit which devices reach it.

## Machines on the tailnet

Runners only need to reach the archive, and the archive only needs to reach a runner to push a model or forward a
`/v1` request. Use MagicDNS names in each machine's URL on the Machines page, so the address survives IP changes.
