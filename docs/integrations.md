# Dashboards, monitoring and notifications

## Dashboard icon

Use the files in [`docs/brand/icons`](brand/icons/): a colour icon and white or dark single-colour versions, as
SVG, PNG and WebP. Until ModelLocker is in the dashboard-icons and selfh.st packs, link the file directly:

```
https://raw.githubusercontent.com/spoisseroux/modellocker/main/docs/brand/icons/modellocker.svg
```

## Homepage

```yaml
# services.yaml
- AI:
    - ModelLocker:
        href: http://nas:8770
        icon: https://raw.githubusercontent.com/spoisseroux/modellocker/main/docs/brand/icons/modellocker.png
        siteMonitor: http://nas:8770/healthz
        widget:
          type: customapi
          url: http://nas:8770/api/status
          headers:
            Authorization: Bearer ak_...        # only needed with sign-in on; a read-only key
          mappings:
            - field: models
              label: Models
            - field: { storage: used_gb }
              label: Stored
              format: number
              suffix: " GB"
```

## Glance

```yaml
- type: monitor
  sites:
    - title: ModelLocker
      url: http://nas:8770
      check-url: http://nas:8770/healthz
      icon: https://raw.githubusercontent.com/spoisseroux/modellocker/main/docs/brand/icons/modellocker.svg
```

## Uptime Kuma, Gatus, healthchecks

`GET /healthz` needs no sign-in. It returns `200` with `{"ok": true, "version": "..."}`, or `503` when a
background worker has stopped. Docker's own health check uses the same endpoint, so `docker ps` shows it too.

## Status for scripts and agents

`GET /api/status` (an API key with the read scope when sign-in is on) returns the version and any update, the
number of models, storage used, running jobs, machines, keys, which sources have tokens, and `setup_todo`.

## Notifications

`MODELLOCKER_NOTIFY_URL` in `modellocker.env` takes an incoming-webhook URL for Slack, Discord or Mattermost.
After each upstream check (weekly by default) ModelLocker posts which archived models have new versions. The body is
JSON with the message in both `text` (Slack, Mattermost) and `content` (Discord).

## Seeding with Pirate Face

You can seed the permissively licensed Hugging Face models in your ModelLocker archive to
[Pirate Face](https://pirateface.co) with the
[modellocker-pirateface](https://github.com/ckonkel/modellocker-pirateface) companion stack.

It mounts ModelLocker's `library/` folder **read-only**, watches `manifests/library.json` for new downloads, links
eligible revisions into qBittorrent with zero extra disk space, and removes managed torrents automatically when
ModelLocker prunes a revision.

Pick the profile that matches what you already run so you never run duplicate containers:

- `COMPOSE_PROFILES=` (default) — seeder only, connecting to an existing qBittorrent (and optional VPN)
- `COMPOSE_PROFILES=qbit` — seeder plus a bundled qBittorrent (no VPN)
- `COMPOSE_PROFILES=vpn` — seeder plus bundled qBittorrent routed through Gluetun VPN

```sh
git clone https://github.com/ckonkel/modellocker-pirateface.git
cd modellocker-pirateface
cp .env.example .env
# Set MODELLOCKER_MODELS_DIR, COMPOSE_PROFILES, PIRATEFACE_KEY and QBT_*
docker compose up -d --build
```

Pirate Face search inside **Discover** is planned and marked **Soon** in the UI.
