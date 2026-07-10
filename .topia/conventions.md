# Detected Conventions

## Language & Style
- Python, snake_case modules/functions, PascalCase for node classes.
- Target Python >=3.10; local env is 3.12.10 (`venv/`).
- Ruff-enforced (see `[tool.ruff]` in `pyproject.toml`): flags print-usage (`T`), eval/exec (`S307`/`S102`), pyflakes (`F`), style (`E`/`W`). Ignored: E501 (line length), E722 (bare except), E731, E402, E741. CI: `.github/workflows/ruff.yml`.

## Custom CLI tooling conventions (this fork's added value)
- `comfy_generate.py` is **stdlib-only** — no third-party imports (urllib, argparse, subprocess, json). Preserve this: it must run without depending on the ComfyUI venv being healthy.
- Template registry pattern: modules in `comfy_templates/` are auto-discovered by `load_templates()`. Each defines a `TEMPLATE` dict plus either `build(p)` (single graph) or `run(p, ctx)` (multi-stage, gets a ctx of helpers). Graph must terminate in `SaveImage`. Broken modules are skipped, never fatal.
- Type selection: `--type` explicit, else auto-detected from checkpoint name via each template's `matches`/`priority`.
- Default server port for the CLI is **9443**; `--launch` starts `main.py --listen 0.0.0.0 --port <port>`.

## Server conventions
- aiohttp server (`server.py`), REST + WebSocket. No Host-header validation, no built-in auth — LAN-only exposure by design.
- SQLAlchemy 2.0 + alembic; DB at `user/comfyui.db`.

## Testing
- pytest; `testpaths = tests, tests-unit`; `pythonpath = .`; `addopts = -s`.
- Markers: `inference`, `execution`. Skip GPU-heavy: `-m "not inference"`.

## Runtime dirs (do not commit)
- `models/`, `input/`, `output/`, `temp/`, `user/`, `venv/`, `__pycache__/` — gitignored.
