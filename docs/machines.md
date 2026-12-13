# Machines

The archive usually lives on a NAS or a small server that never runs a model itself. The models run on other
computers that pull them over the network: a gaming PC, a workstation, a laptop. Each of those is a **machine**.

A machine has a name, its GPUs (one or several, each with its memory), its RAM and, optionally, the RAM type.
That is all ModelLocker needs to mark every model as one of:

- **Full speed on the GPU**: the weights plus room for context fit in GPU memory.
- **Runs with part in RAM**: the rest spills into system RAM. It works, but more slowly.
- **Too big**: it does not fit in GPU memory and RAM together.

![Machines with their GPUs and RAM](screenshots/machines.png)

## How fit and speed are worked out

- **Working memory.** A model needs its file size plus room for context and buffers (about 10%, at least 0.5 GB).
  Each GPU keeps 0.3 GB back for the driver, and 12 GB of RAM is left for the system.
- **Several GPUs.** Language models (and embeddings, rerankers, translation) are estimated as split across every
  card, the way llama.cpp and Ollama would split them. ModelLocker never runs a model; it only works out the fit. Image, video and audio models run on the largest single card, since most of their
  tools can't split one model.
- **Apple silicon and other unified memory.** GPU and RAM are one pool; about three quarters of it is usable by
  the GPU.
- **Speed.** Generating a token reads the whole model (for a mixture-of-experts model, just its active experts),
  so speed is roughly memory bandwidth divided by how much is read. Each card's bandwidth comes from a table of
  known GPUs; RAM speed from the RAM type (DDR4 about 50 GB/s, DDR5 about 80, server and Apple chips much more).
  The figure is a rough estimate for comparing machines, not a benchmark.

Each model page shows the estimated split as a bar per GPU and one for RAM, with the speed estimate beside it.

![A model's estimated split between GPU and RAM, with its speed](screenshots/model.png)

## Adding machines

On first start, ModelLocker creates one machine from `MODELLOCKER_RUNNER_NAME`, `_VRAM_GB` and `_RAM_GB` and makes
it the default. After that, the **Machines** page is where machines are managed; those settings are not read again.

**By hand:** on **Machines**, fill in a name, then a row per GPU. Start typing a card's name (RTX 3090, RX 7900
XTX, Apple M3 Max...) and its memory is filled in; **Add GPU** adds another card. Pick the RAM type if you know it.
Tick *The GPU shares system memory* for Apple silicon and other unified-memory machines.

**Automatically:** run one command on the computer itself. It reads the GPU memory and RAM, and adds or updates
a machine named after the computer's hostname:

```sh
curl -fsSL http://nas:8770/machines/report.sh | sh          # Linux and macOS
```

```powershell
irm http://nas:8770/machines/report.ps1 | iex               # Windows PowerShell
```

The script finds every NVIDIA GPU (`nvidia-smi`), AMD GPUs on Linux and Windows, Intel GPUs on Windows, Apple
silicon, and on Windows the RAM type and speed. Read it first
at the same URL in a browser. To use a different name, set `MODELLOCKER_MACHINE=gaming-pc` before running it. Run
it again after a hardware change.

If sign-in is on, reporting needs an API key with the **queue** scope from **Connect**: set
`MODELLOCKER_KEY=<key>` before running the script. Your own scripts can report too:

```sh
curl -X POST http://nas:8770/api/machines/report -H 'Content-Type: application/json' \
  -d '{"name": "workstation", "ram_gb": 128, "ram_kind": "ddr4",
       "gpus": [{"name": "RTX 3090", "vram_gb": 24}, {"name": "RTX 3090", "vram_gb": 24}]}'
```

`GET /api/machines` lists them.

## Which machine you're looking at

The picker at the bottom of the sidebar chooses the machine whose fit marks you see on the library, search results and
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
