# Keeping current

## Upstream checks

Every `MODELLOCKER_WATCH_HOURS` (default weekly) the archive checks each tracked model for a new revision, removal,
gating or a license change, and lists new releases from `MODELLOCKER_WATCH_AUTHORS` under **Discovered**. Nothing
downloads by itself. `MODELLOCKER_NOTIFY_URL` receives a short summary.

## Locking a model

Some models you want exactly as they are: a known-good build, a version a project depends on, something likely to
be withdrawn upstream. **Lock version** on a model page (or *Lock this version* when adding it, also in Explore)
keeps it as downloaded: it is skipped by the upstream checks, never listed under **Updates**, and shows a
**locked** badge in the library. **Unlock** turns checks back on. Agents can do the same with `lock_model`.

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
