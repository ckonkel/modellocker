# Machines

The archive usually lives on a NAS or a small server that never runs a model itself. The models run on other
computers that pull them over the network: a gaming PC, a workstation, a laptop. Each of those is a **machine**.

A machine has a name, its GPU memory, its RAM and, optionally, its GPU's name. That is all ModelLocker needs to
mark every model as one of:

- **Fits in the GPU**: the weights plus room for context fit in GPU memory.
- **Runs with offload**: part of the model sits in RAM. It works, but more slowly.
- **Too big**: it does not fit in GPU memory and RAM together.

## Adding machines

On first start, ModelLocker creates one machine from `MODELLOCKER_RUNNER_NAME`, `_VRAM_GB` and `_RAM_GB` and makes
it the default. After that, the **Machines** page is where machines are managed; those settings are not read again.

**By hand:** on **Machines**, fill in a name, GPU memory and RAM. Tick *The GPU shares system memory* for Apple
silicon and other unified-memory machines; about three quarters of the RAM then counts as GPU memory.

**Automatically:** run one command on the computer itself. It reads the GPU memory and RAM, and adds or updates
a machine named after the computer's hostname:

```sh
curl -fsSL http://nas:8770/machines/report.sh | sh          # Linux and macOS
```

```powershell
irm http://nas:8770/machines/report.ps1 | iex               # Windows PowerShell
```

The script detects NVIDIA GPUs (`nvidia-smi`), Apple silicon, and AMD and Intel GPUs on Windows. Read it first
at the same URL in a browser. To use a different name, set `MODELLOCKER_MACHINE=gaming-pc` before running it. Run
it again after a hardware change.

If sign-in is on, reporting needs an API key with the **queue** scope from **Connect**: set
`MODELLOCKER_KEY=<key>` before running the script. Your own scripts can report too:

```sh
curl -X POST http://nas:8770/api/machines/report -H 'Content-Type: application/json' \
  -d '{"name": "gaming-pc", "vram_gb": 24, "ram_gb": 64, "gpu": "RTX 4090"}'
```

`GET /api/machines` lists them.

## Which machine you're looking at

The picker at the bottom of the sidebar chooses the machine whose fit marks you see on the library, Explore and
model pages. It is remembered per browser, so each computer can show its own fit. Each model page also lists the
fit on every machine.

## Aliases per machine

An alias can point at a different model for each machine, so `best-general` can be a 35B model on the desktop and
a 4B model on the laptop. On a model page, **Set alias** asks which machine it is for. Tools ask for a machine
with a tag or parameter:

```sh
ollama pull --insecure nas:8770/library/best-general           # the default machine
ollama pull --insecure nas:8770/library/best-general:laptop    # the machine called laptop
```

Alias policies that require a model to fit check against the alias's machine. Renaming a machine moves its
aliases with it; a machine that aliases still use cannot be removed.

## Agents

The MCP tool `list_machines` returns the machines, and `search_library` takes a `machine` argument, so an agent
can ask for models that fit the computer it is running on.
