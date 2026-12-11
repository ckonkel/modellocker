# ModelLocker brand

One page so the app, the README, social images and videos look like the same thing.

## Name and voice

- **ModelLocker**, one word, capital M and L. The wordmark sets *Model* in regular and *Locker* in bold.
- The package, command and image are lowercase: `modellocker`.
- Plain, calm and specific. Say what happens ("checked against the publisher's SHA-256"), not how amazing it is.
  No exclamation marks, no "AI-powered", no emoji in the product.
- Tagline: **Download AI models once. Keep them for good.** Supporting line: *A self-hosted archive for open-weight
  models: verified, read-only copies on your own disks, ready for Ollama, llama.cpp, Hugging Face tools and agents.*

## Logo

| File | Use |
| --- | --- |
| [`logo.svg`](logo.svg) | App icon, favicon, avatars. A dark locker face on a rounded square of spectrum light. |
| [`wordmark.svg`](wordmark.svg) | Logo plus name, for headers and banners. |
| [`icon-512.png`](icon-512.png) | Raster icon for stores and templates (Unraid, TrueNAS, Synology). |
| [`banner-light.png`](banner-light.png), [`banner-dark.png`](banner-dark.png) | README header. |
| [`social-preview.png`](social-preview.png) | GitHub social preview, 1280×640. |
| [`linkedin-post.png`](linkedin-post.png), [`linkedin-fit.png`](linkedin-fit.png) | Portrait post images, 2160×2700: the archive, and fit and speed per machine. |

Keep clear space of a quarter of the icon's width around it. Don't recolour, outline, rotate or put it on a busy
photo. The spectrum belongs to the logo: the interface itself stays quiet.

## Colour

The interface is ink on warm paper with one blue accent. Colour carries meaning; it isn't decoration.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| Paper `--bg` | `#f7f6f2` | `#121314` | Page background |
| Surface `--surface` | `#ffffff` | `#1a1b1d` | Panels and cards |
| Ink `--ink` | `#16171a` | `#ececea` | Text |
| Muted `--muted` | `#676b72` | `#a0a3a8` | Secondary text |
| Accent `--accent` | `#2b55c0` | `#8fabff` | Links, primary buttons, selection |
| OK `--ok` | `#1d7347` | `#6fcf98` | Verified, fits in the GPU |
| Warn `--warn` | `#8a5800` | `#e6b45c` | Runs with part in RAM, updates |
| Bad `--bad` | `#b3261e` | `#ff8f86` | Damage, too big, errors |

**Hardware**, in placement bars: GPU 1 `#3b6fe0`, GPU 2 `#8a5be8`, GPU 3 `#0f9bb5`, GPU 4 `#d9468f`, RAM `#b8b2a6`
(hatched).

**Kinds of model**, a hue each, taken from the logo's spectrum: Language `#3b6fe0`, Image `#d9468f`,
Video `#e0702b`, Audio `#16a37a`, Embeddings `#0f9bb5`, Reranker `#5b7d2e`, Vision `#7a6af0`, 3D `#8a5be8`,
Translation `#c0892a`, Other `#7d8288`.

**Spectrum**, for marketing only (a 4 px rule on the welcome panel is the one place it appears in the app):
`#ff3d6e → #ff9a1f → #ffd30a → #3ddc84 → #22b8ff → #6b5bff → #d64bff`.

Light and dark follow the system setting (`prefers-color-scheme`).

## Type

- **Inter** for everything, bundled with the app (SIL Open Font License, see
  [`inter-LICENSE.txt`](../../modellocker/static/inter-LICENSE.txt)). Character variant `cv11` (single-storey a) on.
  Headings 700 with tight tracking (−0.022 em); body 400 at 14.5 px; labels 600.
- **Monospace** (system: `ui-monospace`, SF Mono, Cascadia, Consolas) for sizes, hashes, commands and numbers in
  tables.

## Shapes

Radius 10–12 px on panels, 8 px on inputs and buttons, 999 px on pills. Hairline 1 px borders, almost no shadow.
Icons are 1.75 px stroke outlines at 16–18 px.

## Screenshots and images

- Take them from the demo data (`python -m modellocker demo --yes`), never a real archive.
- 1080 px wide at 2× for the README; 1400 px at 1.5× for posts.
- Light mode first; dark mode as the companion.
- Marketing frames: paper `#f7f6f2` or ink `#16171a` backgrounds, Inter, the wordmark top-left, one sentence of
  copy, and a screenshot with a 16 px radius and a soft shadow.
