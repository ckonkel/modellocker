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

## Submitting to the icon packs

Both need the repository to be public first.

- **dashboard-icons** (`di:` in Glance, Homarr): the form at https://dashboardicons.com/submit, signed in with
  GitHub. SVG only; they generate PNG and WebP. Send `modellocker.svg` plus `modellocker-light.svg` (for dark
  backgrounds) and `modellocker-dark.svg` (for light backgrounds).
- **selfh.st icons** (`sh:` in Glance, Homepage): a request in the repository's GitHub Discussions
  (https://github.com/selfhst/icons/discussions). Their `-dark` icons are pure black and `-light` pure white, which
  these are. Suggested text:

  > ModelLocker (https://github.com/spoisseroux/modellocker), a self-hosted archive for open-weight AI models.
  > Colour SVG and single-colour `-light` and `-dark` SVGs are in docs/brand/icons, MIT-licensed and the
  > project's own artwork.
