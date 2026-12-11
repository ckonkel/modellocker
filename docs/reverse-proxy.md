# Behind a reverse proxy

ModelLocker works behind Caddy, Traefik, nginx, Nginx Proxy Manager or SWAG on its own (sub)domain, for example
`models.home.example`. Serving it under a path (`example.com/models/`) isn't supported: Ollama and Hugging Face
tools expect the registry at the root.

Three things matter for every proxy:

1. **Tell ModelLocker its address**, so the commands it shows use it:
   `MODELLOCKER_PUBLIC_URL=https://models.home.example` in `.env`.
2. **Pass the original `Host` header.** Form posts are checked against it (a browser on another site can't post
   to ModelLocker). Caddy and Traefik do this by default; nginx needs `proxy_set_header Host $host`.
3. **Don't buffer.** Model files are tens of gigabytes and `/v1` answers are streamed. Turn response buffering
   off and allow long reads.

The proxy's address must be trusted for `X-Forwarded-For`, or sign-in rate limits apply to the proxy instead of
each visitor. A proxy on the same host or in Docker already is; otherwise add it:
`MODELLOCKER_TRUSTED_PROXIES=127.0.0.1,::1,172.16.0.0/12,192.168.1.10`.

## Caddy

```caddy
models.home.example {
    reverse_proxy modellocker:8080 {
        flush_interval -1
    }
}
```

## Traefik (labels on the ModelLocker service)

```yaml
labels:
  - traefik.enable=true
  - traefik.http.routers.modellocker.rule=Host(`models.home.example`)
  - traefik.http.routers.modellocker.entrypoints=websecure
  - traefik.http.routers.modellocker.tls.certresolver=letsencrypt
  - traefik.http.services.modellocker.loadbalancer.server.port=8080
```

Put ModelLocker on Traefik's network instead of publishing a port.

## nginx / Nginx Proxy Manager / SWAG

```nginx
location / {
    proxy_pass http://modellocker:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_http_version 1.1;
    proxy_buffering off;              # stream multi-GB files and /v1 answers
    proxy_request_buffering off;
    proxy_max_temp_file_size 0;
    proxy_read_timeout 1h;
}
```

In Nginx Proxy Manager, paste the lines after `proxy_pass` into the host's **Advanced** tab.

## Sign-in in front (Authelia, Authentik, oauth2-proxy)

A forward-auth proxy can protect the web pages. Leave these paths open to machines, or give the tools API keys
and let them through by header, because Ollama, `hf`, llama.cpp and agents can't do a browser login:

`/v2/` (Ollama registry) · `/hf/` · `/files/` · `/dl/` (alias URLs) · `/comfyui/` · `/api/` · `/v1/` · `/mcp` ·
`/machines/report.*` · `/healthz` · `/llms.txt`

ModelLocker's own sign-in and API keys protect those paths already (see [security](security.md)).

## On the internet?

ModelLocker is built for a home or office network. To use it from outside, prefer [Tailscale](tailscale.md) or another VPN over
opening it to the internet. Tunnels and CDNs such as Cloudflare's aren't made for multi-gigabyte downloads: check
their limits and terms before sending model files through them.
