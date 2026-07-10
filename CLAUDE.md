# ComfyUI (linenoize fork) — Project Configuration

## Overview
Personal fork of **ComfyUI** (`Comfy-Org/ComfyUI`, v0.25.0) — a modular, node-graph AI image/video generation engine served over HTTP. This fork adds a **custom image-generation CLI tooling layer** on top of stock ComfyUI. Kept as a private copy (no upstream PRs); custom work lives on the `my-tools` branch while `master` stays a clean mirror of upstream.

<!-- manual -->
## What's custom in this fork (the reason it exists)
These files are **ours**, not upstream. They are the primary thing to work on here:
- `comfy_generate.py` — dependency-free (stdlib-only) CLI that generates images by POSTing an API-format workflow to a *running* ComfyUI server (`/prompt`, `/history`, `/view`, `/upload/image`) and downloading results to `./output`. Pluggable template registry; `--launch` auto-starts a server. Default port **9443**.
- `comfy_monitor.py` — live terminal dashboard (GPU/VRAM/CPU/RAM/pagefile/disk/queue) built to diagnose system-wide slowdown when big models offload to RAM → pagefile thrash on the 16GB card.
- `comfy_templates/` — image-"type" template modules auto-discovered by `comfy_generate.py` (`sd15`, `sdxl`, `sdxl_turbo`, `flux`, `img2img`, `inpaint`, `wallpaper`). Add a type = drop a new module.
- `docs/CLI.md` — usage + examples for the CLI.
- `start-comfyui.bat` — launch server on `0.0.0.0:9443` with auto browser open (LAN-visible).
- `setup-lan-route.bat` — (run as admin, once) `netsh` port-proxy 80→9443 + firewall so `http://imagine.fief.lan` reaches ComfyUI. DNS `imagine.fief.lan → 192.168.1.208` is set at the router.

See `docs/CLI.md` for full CLI reference and `.topia/DEVELOPER-GUIDE.md` for setup.
<!-- /manual -->

## Tech Stack
- Framework: aiohttp HTTP server (`server.py`) + custom node-graph execution engine (`comfy_execution/`)
- Language: Python (project requires >=3.10; **this env runs 3.12.10**)
- Package Manager: pip + venv (`requirements.txt`); no poetry/uv/lockfile
- Test Framework: pytest (`pytest.ini`; markers: `inference`, `execution`; `pythonpath=.`)
- Build Tool: none — run directly via `main.py`
- Linter: Ruff (`[tool.ruff]` in `pyproject.toml`) + pylint config; CI enforces Ruff (`.github/workflows/ruff.yml`)
- Python Environment: **venv** at `venv/` (Windows: `venv/Scripts/python.exe`)

## Directory Structure
- `comfy/` — core: model management, loading, sampling, VRAM handling
- `comfy_execution/` — graph execution engine
- `comfy_api/`, `comfy_api_nodes/` — API + partner/API-backed nodes
- `comfy_extras/` — built-in extra nodes
- `comfy_templates/` — **[custom]** CLI image-type template registry
- `custom_nodes/` — third-party node packs (many; some have missing deps — see notes)
- `api_server/`, `app/`, `middleware/`, `blueprints/` — server infrastructure
- `models/` — model weights (checkpoints, vae, loras, upscalers, …)
- `web/` — frontend (packaged via `comfyui-frontend-package`)
- `tests/`, `tests-unit/` — pytest suites
- `alembic_db/` — DB migrations (`user/comfyui.db`, SQLAlchemy + alembic)
- `input/`, `output/`, `temp/`, `user/` — runtime I/O (gitignored)
- `docs/` — **[custom]** CLI documentation
- `script_examples/` — example workflow JSON

## Conventions
- Naming: snake_case modules/functions, PascalCase node classes
- Custom CLI tooling: **stdlib-only** (no third-party deps in `comfy_generate.py` — urllib/argparse/subprocess); keep it that way so it runs without touching the venv
- Templates: each module exposes a `TEMPLATE` dict + either `build(p)` (single-graph) or `run(p, ctx)` (multi-stage). Must end in a `SaveImage` node. Broken template modules are skipped, not fatal.
- Error handling: server code uses try/except + logging; CLI raises `SystemExit` with actionable messages
- API pattern: REST + WebSocket over aiohttp; ComfyUI does **not** validate the Host header (so LAN hostnames work), and has no auth — do not expose to the internet
- Test structure: separate `tests/` and `tests-unit/` dirs; `-m "not inference"` to skip GPU tests

## Commands
- Install deps: `venv/Scripts/python.exe -m pip install -r requirements.txt`
- Run server (custom LAN setup): `start-comfyui.bat`  (= `main.py --listen 0.0.0.0 --port 9443 --auto-launch`)
- Run server (stock): `venv/Scripts/python.exe main.py --port 8188`
- Generate an image (CLI): `venv/Scripts/python.exe comfy_generate.py "a prompt" --launch`
- Monitor: `venv/Scripts/python.exe comfy_monitor.py`
- Test: `venv/Scripts/python.exe -m pytest -m "not inference"`
- Lint: `venv/Scripts/python.exe -m ruff check .`

## Key Files
- Entry point (server): `C:\CodeBase\ComfyUI\main.py` → `server.py`
- CLI entry: `C:\CodeBase\ComfyUI\comfy_generate.py`
- CLI args/flags: `C:\CodeBase\ComfyUI\comfy\cli_args.py`
- Config: `C:\CodeBase\ComfyUI\pyproject.toml`, `requirements.txt`, `pytest.ini`
- Custom templates: `C:\CodeBase\ComfyUI\comfy_templates\`

## Hardware / Ops notes
- RTX 4070 Ti SUPER, 16GB VRAM; torch 2.9.1+cu126. Large models (e.g. Flux ~17GB) offload to system RAM → possible pagefile thrash → use `comfy_monitor.py` to diagnose.
- The venv was once stale vs `requirements.txt` (`comfy-aimdo`, `blake3` missing blocked startup); fixed via `pip install -r requirements.txt`.
