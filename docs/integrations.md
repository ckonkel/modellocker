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
