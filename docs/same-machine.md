# Running models on the same computer

ModelLocker usually lives on a NAS and other computers pull from it. It works just as well on the computer that
runs the models: a single workstation, or a home server with a GPU. The difference is that tools there can read the
archive folder directly, so nothing is downloaded or stored twice.

## Set it up

1. In `.env`, give the archive folder as an **absolute path**, so ModelLocker can show paths that work outside the
   container:

   ```sh
   MODELLOCKER_MODELS_DIR=/srv/models          # not ./library
   ```

   (Compose passes it on as `MODELLOCKER_HOST_LIBRARY`. If you run the container by hand, set that yourself.)

2. On **Machines**, edit this computer and tick **ModelLocker runs on this computer too**. Or report it from the
   computer itself against `http://localhost:8770`.

3. Every model page now has a **This computer** tab with commands that use the file where it is:

   ```sh
   llama-server -m /srv/models/models/llm/general/unsloth__Qwen3.5-9B-GGUF/3885219b6810/Qwen3.5-9B-Q5_K_M.gguf
   ```

## Which tools avoid a second copy

| Tool | Reads the archive in place? |
| --- | --- |
| llama.cpp (`llama-server -m`), llama-swap | Yes |
| vLLM, transformers | Yes: a revision folder is a complete Hugging Face snapshot (`vllm serve <folder>`) |
| ComfyUI | Yes, with `extra_model_paths.yaml` pointing at `views/comfyui` (Connect > ComfyUI) |
| LM Studio | Yes, if you symlink the file into `~/.lmstudio/models/<publisher>/<repo>/` |
| Ollama | No: `ollama create` and `ollama pull` copy the weights into Ollama's own store |

The archive is read-only, so these tools can't change or damage it, and memory-mapping a GGUF from it is as fast
as from anywhere else on the same disk.

## Tuning for one computer

- **Memory for ModelLocker itself.** It uses about 0.2 GB when idle and up to 2 GB while downloading (Compose caps
  it at `MODELLOCKER_MEM_LIMIT`, 3 GB by default). Fit marks for the computer marked as this server already hold
  2 GB back. To make downloads lighter, set `MODELLOCKER_MEM_LIMIT=2g` and keep `MODELLOCKER_PARALLEL_DOWNLOADS=1`.
- **Keep heavy work out of the way.** Re-hashing every file every 90 days reads the whole archive from disk. Set a
  window and it only happens then, along with pruning and registry snapshots:

  ```sh
  MODELLOCKER_MAINTENANCE_HOURS=2-6       # 02:00 to 06:00; 22-6 wraps midnight
  ```

  Downloads you start still run straight away.
- **Put hot models on the fast disk.** With a second storage location (`MODELLOCKER_LOCATIONS=fast=/fast`), move
  the models you run every day to the NVMe from their model page; every file is verified after the move. Load
  times are then those of the NVMe, and the big archive disk can spin down.
- **GPU memory is the tool's business.** ModelLocker never touches the GPU, so all of it is there for the models.

## When the computer is also the only client

You can skip the network entirely: bind the web UI to localhost (the default, `MODELLOCKER_BIND=127.0.0.1`) and
use the This computer commands. Agents on the same computer connect to `http://localhost:8770/mcp`.
