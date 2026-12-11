# Dashboard icons

For Homepage, Glance, Homarr, Dashy, Heimdall and other self-hosted dashboards.

![The icon in colour and in light and dark single-colour versions](preview.png)

| File | Use |
| --- | --- |
| `modellocker.svg` / `.png` / `.webp` | Colour icon (512×512) |
| `modellocker-light.svg` / `.png` / `.webp` | White mark, for dark backgrounds |
| `modellocker-dark.svg` / `.png` / `.webp` | Ink mark, for light backgrounds |

Until it's in the icon packs, link the file directly:

```yaml
# Glance (monitor widget)
- title: ModelLocker
  url: http://nas:8770
  icon: https://raw.githubusercontent.com/spoisseroux/modellocker/main/docs/brand/icons/modellocker.svg
```

```yaml
# Homepage (services.yaml)
- ModelLocker:
    href: http://nas:8770
    icon: https://raw.githubusercontent.com/spoisseroux/modellocker/main/docs/brand/icons/modellocker.png
    widget: { type: customapi, url: http://nas:8770/api/status, mappings: [{ field: models, label: Models }] }
```

Once accepted, the short names will be `di:modellocker` (dashboard-icons) and `sh:modellocker` (selfh.st).

## Submissions (drafts, not sent)

**homarr-labs/dashboard-icons**: via the "Add icon" form at dashboardicons.com/submit, or an issue using the
icon-request template.

> **Icon name:** modellocker
> **Website:** https://github.com/spoisseroux/modellocker
> **Description:** ModelLocker is a self-hosted archive for open-weight AI models (Ollama, llama.cpp, Hugging
> Face). MIT-licensed; the icon is the project's own and may be redistributed.
> **Files:** modellocker.svg (colour), modellocker-light.svg and modellocker-dark.svg (single colour). PNG and
> WebP at 512×512 attached.
> **Categories:** AI, self-hosted, storage

**selfhst/icons**: an issue with the "Icon request" template.

> ModelLocker (https://github.com/spoisseroux/modellocker), a self-hosted archive for open-weight AI models.
> Colour SVG plus `-light` and `-dark` single-colour variants attached, all the project's own artwork under MIT.
