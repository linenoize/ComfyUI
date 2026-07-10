# Architecture Decisions

| Date | Decision | Rationale | Status |
|------|----------|-----------|--------|
| 2026-07-10 | Fork upstream as personal copy; `master` mirrors upstream, custom work on `my-tools` branch | Keep a clean sync path from `Comfy-Org/ComfyUI` while owning custom tooling | Active |
| 2026-07-10 | Serve on `0.0.0.0:9443`, route `http://imagine.fief.lan` via netsh port-proxy 80→9443 | LAN access for other machines; DNS can't carry a port so an OS-level forward is required | Active |
| 2026-07-08 | Image-gen CLI (`comfy_generate.py`) is stdlib-only with a pluggable template registry | Runs independent of venv health; new image types = drop-in modules | Active |
