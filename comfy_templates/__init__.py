"""Workflow templates for the comfy_generate.py CLI.

Each image *type* is a module in this package that defines two things:

    TEMPLATE = {
        "name":  "sd15",                 # the --type value (must match filename stem)
        "description": "...",            # shown by --list-types
        "priority": 0,                   # higher = checked first during auto-detect
        "matches": ["dreamshaper", ...], # checkpoint-name substrings for auto-detect
        "prefer_checkpoints": [...],     # auto-pick order when --checkpoint is omitted
        "defaults": {                    # per-type defaults; an explicit CLI flag wins
            "width": 512, "height": 512, "steps": 20, "cfg": 7.0,
            "sampler": "euler", "scheduler": "normal", "denoise": 1.0,
        },
        "needs_init_image": False,       # True => --init-image is required
    }

    def build(p):
        '''Return a ComfyUI API-format workflow (dict of node_id -> node).

        `p` is a dict with the resolved params:
            prompt, negative, checkpoint, width, height, steps, cfg, sampler,
            scheduler, denoise, seed, batch, filename_prefix,
            init_image_name, mask_name

        The graph MUST end in a SaveImage node so the CLI can retrieve output.
        '''
        ...

Drop a new module in this folder and it is auto-discovered — no registration
needed. See sd15.py for the reference implementation.
"""

import importlib
import pkgutil
import sys
from pathlib import Path

_PACKAGE = __name__


def load_templates():
    """Discover every template module in this package; return {name: template}.

    A module that fails to import is skipped with a warning rather than taking
    the whole CLI down, so one broken template can't disable the others.
    """
    registry = {}
    pkg_dir = Path(__file__).resolve().parent
    for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
        if mod_info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"{_PACKAGE}.{mod_info.name}")
        except Exception as exc:  # noqa: BLE001 - keep other templates usable
            print(f"warning: skipping template '{mod_info.name}': {exc}", file=sys.stderr)
            continue
        tmpl = getattr(module, "TEMPLATE", None)
        build = getattr(module, "build", None)      # simple single-graph template
        run = getattr(module, "run", None)          # multi-stage orchestrated template
        if not isinstance(tmpl, dict) or not (callable(build) or callable(run)):
            continue
        entry = dict(tmpl)
        if callable(build):
            entry["build"] = build
        if callable(run):
            entry["run"] = run
        entry.setdefault("name", mod_info.name)
        registry[entry["name"]] = entry
    if not registry:
        raise RuntimeError("No CLI templates found in comfy_templates/.")
    return registry


def detect_type(checkpoint_name, templates):
    """Infer an image type from a checkpoint filename via each template's
    `matches` substrings, honouring `priority` (highest first)."""
    name = (checkpoint_name or "").lower()
    ranked = sorted(templates.values(), key=lambda t: t.get("priority", 0), reverse=True)
    for tmpl in ranked:
        if tmpl.get("needs_init_image"):
            continue  # never auto-select an editing template for txt2img
        for token in tmpl.get("matches", []):
            if token.lower() in name:
                return tmpl["name"]
    return "sd15" if "sd15" in templates else next(iter(templates))
