# Developer Guide: ComfyUI (linenoize fork)

## What This Does
A personal fork of ComfyUI — a node-graph AI image/video generation engine — with an added stdlib-only image-generation CLI and ops tooling. Used locally (RTX 4070 Ti SUPER box) and served to other machines on the LAN at `http://imagine.fief.lan`.

## Quick Setup
```bash
# Windows / PowerShell — the interpreter is the repo venv
# Install/refresh dependencies
venv/Scripts/python.exe -m pip install -r requirements.txt

# Run the server (custom LAN config: 0.0.0.0:9443 + auto browser)
start-comfyui.bat
#   or stock:  venv/Scripts/python.exe main.py --port 8188

# Generate an image from the CLI (auto-starts a server if none is up)
venv/Scripts/python.exe comfy_generate.py "a fox in the snow, cinematic" --launch

# Monitor GPU/VRAM/RAM/queue while generating
venv/Scripts/python.exe comfy_monitor.py

# Run tests (skip GPU-heavy inference tests)
venv/Scripts/python.exe -m pytest -m "not inference"
```

## Key Files
- `main.py` — server entry point; parses CLI args from `comfy/cli_args.py`.
- `server.py` — aiohttp routes / WebSocket.
- `comfy_generate.py` — **custom** image-gen CLI (stdlib-only).
- `comfy_templates/` — **custom** image-type templates (`sd15`, `sdxl`, `sdxl_turbo`, `flux`, `img2img`, `inpaint`, `wallpaper`).
- `comfy_monitor.py` — **custom** live resource/queue dashboard.
- `docs/CLI.md` — full CLI usage and examples.
- `start-comfyui.bat` / `setup-lan-route.bat` — **custom** launch + LAN routing.
- `pyproject.toml` / `requirements.txt` / `pytest.ini` — config.

## How to Contribute (to this fork)
1. Branch from `master` (which mirrors upstream): `git checkout my-tools` or a new branch.
2. Make changes; run tests: `venv/Scripts/python.exe -m pytest -m "not inference"` and lint: `ruff check .`
3. Push to `origin` (your fork). Keep `master` clean — pull upstream with `git pull upstream master`.

## Common Issues
- **Server won't start / ModuleNotFoundError (`comfy-aimdo`, `blake3`, …)** → venv is stale. Run `venv/Scripts/python.exe -m pip install -r requirements.txt`.
- **Whole PC goes sluggish during big-model gen** → model offloaded to RAM and Windows is paging. Confirm with `comfy_monitor.py` (watch pagefile MB/s); use a smaller/fp8 model or reduce batch.
- **Other machines can't reach `http://imagine.fief.lan`** → (1) router DNS record `imagine.fief.lan → 192.168.1.208` set? (2) `setup-lan-route.bat` run **as admin** (port-proxy 80→9443 + firewall)? (3) server actually running (`start-comfyui.bat`)?
- **CLI can't reach a server** → start one, or re-run with `--launch`. Default port is 9443.
- Some `custom_nodes/` fail to import (missing deps like `piexif`, `dill`, `gguf`) — these warnings are pre-existing and unrelated to core image gen.
