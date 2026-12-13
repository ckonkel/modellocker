# Keeping current

## Upstream checks

Every `MODELLOCKER_WATCH_HOURS` (default weekly) the archive checks each tracked model for a new revision, removal,
gating or a license change, and lists new releases from `MODELLOCKER_WATCH_AUTHORS` under **Discovered**.
`MODELLOCKER_NOTIFY_URL` receives a short summary. What happens to a new revision depends on the model's
**New versions** setting.

## New versions: ask, automatic or locked

Each model page has a **New versions** choice (also on the add forms):

- **Ask me** (the default): the new revision is listed under **Updates**, and you review and download it.
- **Download automatically** (Hugging Face, Civitai and ModelScope models with a copy archived): after each check,
  the new revision is queued and downloaded like any other, every file verified. On Hugging Face, files that didn't
  change are hard-linked instead of downloaded again. The current revision stays until it is pruned, and
  *auto-updated* appears under **Updates** only once a new revision has verified. Under **Updates** you also see:
  - *held*: the download would pass the archive size limit. It goes ahead at a later check once there's room.
  - *skipped*: the license changed upstream (seen on Hugging Face). Nothing downloads automatically until you
    download an update yourself or save the model's New versions choice again.
  - *failed*: the download didn't finish. It's tried again at the next check, up to three times per revision.

  Models removed or gated upstream have nothing new to download. Aliases still move only if their own policy says so.
  Ollama tags and direct links have no exact revision to fetch, so they offer Ask me and Locked.
- **Locked**: keep it exactly as downloaded, a known-good build, a version a project depends on, something likely to
  be withdrawn upstream. It is skipped by the upstream checks, never listed under **Updates**, and shows a
  **locked** badge in the library.

**Update new models automatically** on the Settings page (`MODELLOCKER_AUTO_UPDATE=1`) makes *Download
automatically* the starting choice for models you add (Add, Explore, the starter list, Discovered, agents); models
already in the library keep theirs. A registry rebuilt from the manifests starts every model on Ask me. Agents use
`set_auto_update`, `lock_model`, or `auto_update` / `lock` on `add_model`.

## Review before updating

**Review changes** on a model or on **Updates** compares the new commit with your copy, for the files you archive:
added, changed and removed, how much must be downloaded and how much is reused. Unchanged files are hard-linked
into the new revision, not downloaded again. Old revisions stay until you prune them.

## Alias policies

An alias (`best-coding`, `best-coding@laptop`) is a stable name for the current pick. On **Aliases**, each one
can keep itself current:

- **Follow the model**: move to the newest verified revision of the same model.
- **Follow a category**: move to the downloaded model with the highest score on a benchmark you name (say
  `LiveCodeBench`) that fits the alias's machine (or fits with offload), and only if it wins by at least N points.

*Tell me* records an event; *switch the alias* moves it and keeps the previous pick for **Roll back**, which also
drops the policy to *tell me* so it does not flip straight back. A new revision must be at least `soak` hours old
(default 24) and fully hash-checked first. Agents can set policies with `set_alias_policy`.

## Pruning

Revisions beyond the newest `MODELLOCKER_KEEP_REVISIONS` per model are suggested on **Storage**, except pinned,
aliased and critical ones, and anything whose model vanished or was gated upstream.

`MODELLOCKER_PRUNE`:
- `off` (default): suggestions only; deleting needs you to type the revision id.
- `report`: once a day, a plan with a delete-after date for each suggestion (`MODELLOCKER_PRUNE_GRACE_DAYS`, default
  7), recorded as an event. Nothing is deleted.
- `auto`: the same plan, and revisions are deleted once their date passes. Pin one (**Keep**) to save it.

Start with `report` for a week and read the events before switching to `auto`.
