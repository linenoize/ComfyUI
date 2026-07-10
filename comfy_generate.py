#!/usr/bin/env python
"""Generate images from the command line via a ComfyUI server.

This talks to ComfyUI's HTTP API (the same one the web UI uses): it picks a
workflow *template* for the kind of image you want, injects your prompt/params,
submits it to /prompt, waits for it to finish, and downloads the result(s).

Quick start
-----------
    # let the CLI start the server for you and generate one image:
    venv/Scripts/python.exe comfy_generate.py "a red fox in a snowy forest" --launch

    # or, if a server is already running:
    venv/Scripts/python.exe comfy_generate.py "a red fox in a snowy forest"

See docs/CLI.md for full usage and examples.

Templates
---------
Each "image type" is a workflow template living in ./comfy_templates/. Run
`--list-types` to see them. Add a new type by dropping a module in that folder
that defines a TEMPLATE dict and a build(p) function (see comfy_templates/sd15.py
for the reference implementation and the params contract).
"""

import argparse
import json
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from comfy_templates import load_templates, detect_type

REPO_ROOT = Path(__file__).resolve().parent


# --------------------------------------------------------------------------- #
# HTTP helpers (urllib only, no third-party deps)
# --------------------------------------------------------------------------- #
def api_get(base, path):
    with urllib.request.urlopen(f"{base}{path}") as resp:
        return json.loads(resp.read())


def api_get_raw(base, path):
    with urllib.request.urlopen(f"{base}{path}") as resp:
        return resp.read()


def api_post(base, path, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"{base}{path}", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def server_reachable(base):
    try:
        api_get(base, "/system_stats")
        return True
    except (urllib.error.URLError, OSError):
        return False


def upload_image(base, path, image_type="input"):
    """Upload a local image into the server's input folder; return its name."""
    path = Path(path)
    if not path.is_file():
        raise SystemExit(f"Image not found: {path}")
    boundary = "----comfycli-boundary-7f1a"
    parts = []

    def field(name, value):
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f'{value}\r\n'.encode())

    field("type", image_type)
    field("overwrite", "true")
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
        f'filename="{path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
    parts.append(path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base}/upload/image", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())["name"]


# --------------------------------------------------------------------------- #
# Server lifecycle
# --------------------------------------------------------------------------- #
def launch_server(base, port, timeout=240):
    """Start `main.py` in the background and wait until it answers."""
    print(f"No server at {base}; launching one (this loads models, ~30-90s)...")
    main_py = REPO_ROOT / "main.py"
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen(
        [sys.executable, str(main_py), "--listen", "0.0.0.0", "--port", str(port)],
        cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if server_reachable(base):
            print(f"Server ready (pid {proc.pid}). It stays running for future calls.")
            print("Its log is at user/comfyui.log")
            return proc
        if proc.poll() is not None:
            raise SystemExit("Server exited during startup. Check user/comfyui.log")
        time.sleep(2)
    raise SystemExit(f"Timed out after {timeout}s waiting for the launched server.")


# --------------------------------------------------------------------------- #
# Checkpoints
# --------------------------------------------------------------------------- #
def available_checkpoints(base):
    info = api_get(base, "/object_info/CheckpointLoaderSimple")
    try:
        return info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except (KeyError, IndexError, TypeError):
        return []


def resolve_checkpoint(requested, available, prefer):
    if not available:
        raise SystemExit(
            "The server reports no checkpoints. Put a model in models/checkpoints "
            "and restart the server.")
    if requested:
        if requested in available:
            return requested
        for name in available:
            if name.lower() == requested.lower() or Path(name).stem.lower() == requested.lower():
                return name
        raise SystemExit(
            f"Checkpoint '{requested}' not found. Available:\n  " + "\n  ".join(available))
    for name in prefer or []:
        if name in available:
            return name
        for cand in available:
            if name.lower() in cand.lower():
                return cand
    return available[0]


# --------------------------------------------------------------------------- #
# Result handling
# --------------------------------------------------------------------------- #
def wait_for_result(base, prompt_id, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = api_get(base, f"/history/{prompt_id}")
        if prompt_id in history:
            entry = history[prompt_id]
            status = entry.get("status", {})
            if status.get("completed") or status.get("status_str") == "success":
                return entry
            if status.get("status_str") == "error":
                raise SystemExit(
                    f"Generation failed on the server:\n{json.dumps(status, indent=2)}")
        time.sleep(0.5)
    raise SystemExit(f"Timed out after {timeout}s waiting for the image.")


def submit_and_wait(base, workflow, timeout):
    """POST a workflow, block until it finishes, return its history entry."""
    result = api_post(base, "/prompt", {"prompt": workflow})
    return wait_for_result(base, result["prompt_id"], timeout)


def fetch_image_bytes(base, image):
    """Download one image (a dict from a history 'images' list) as raw bytes."""
    params = urllib.parse.urlencode({
        "filename": image["filename"],
        "subfolder": image.get("subfolder", ""),
        "type": image.get("type", "output"),
    })
    return api_get_raw(base, f"/view?{params}")


def download_images(base, entry, out_dir):
    saved = []
    for node_output in entry.get("outputs", {}).values():
        for image in node_output.get("images", []):
            if image.get("type") == "temp":
                continue
            params = urllib.parse.urlencode({
                "filename": image["filename"],
                "subfolder": image.get("subfolder", ""),
                "type": image.get("type", "output"),
            })
            data = api_get_raw(base, f"/view?{params}")
            dest = out_dir / image["filename"]
            dest.write_bytes(data)
            saved.append(dest)
    return saved


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser(templates):
    parser = argparse.ArgumentParser(
        description="Create images from the command line via a ComfyUI server.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("prompt", nargs="?", help="Positive text prompt.")
    parser.add_argument("--negative", default="", help="Negative text prompt.")
    parser.add_argument("--type", "-t", default="auto",
                        help="Image type / template (see --list-types). "
                             "'auto' infers it from the checkpoint.")
    parser.add_argument("--checkpoint", "-c", default=None,
                        help="Checkpoint name (default: template-appropriate auto-pick).")
    # Sampler / size params default to None so a template can supply its own
    # defaults; an explicit CLI value always wins.
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--steps", type=int, default=None)
    parser.add_argument("--cfg", type=float, default=None)
    parser.add_argument("--sampler", default=None)
    parser.add_argument("--scheduler", default=None)
    parser.add_argument("--denoise", type=float, default=None,
                        help="Denoise strength (img2img/inpaint use <1.0).")
    parser.add_argument("--seed", type=int, default=None, help="Seed (default: random).")
    parser.add_argument("--batch", type=int, default=1, help="Images to generate.")
    parser.add_argument("--init-image", default=None,
                        help="Source image for img2img/inpaint templates.")
    parser.add_argument("--mask", default=None,
                        help="Mask image for inpaint templates (white = repaint).")
    parser.add_argument("--size", default=None,
                        help="Target size for the wallpaper type: WxH (e.g. 3840x2160) "
                             "or a preset (4k, 1440p, 1080p, ultrawide, ultrawide4k).")
    parser.add_argument("--filename-prefix", default="cli", help="Output filename prefix.")
    parser.add_argument("--output", "-o", default="output", help="Directory to save into.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9443)
    parser.add_argument("--timeout", type=float, default=600, help="Seconds to wait.")
    parser.add_argument("--launch", action="store_true",
                        help="Start a server automatically if none is reachable.")
    parser.add_argument("--list-checkpoints", action="store_true",
                        help="List checkpoints the server can see, then exit.")
    parser.add_argument("--list-types", action="store_true",
                        help="List image-type templates, then exit.")
    return parser


def resolve_params(args, template, ckpt, seed, init_name, mask_name):
    d = template.get("defaults", {})

    def pick(cli_val, key, fallback):
        if cli_val is not None:
            return cli_val
        return d.get(key, fallback)

    return {
        "prompt": args.prompt,
        "negative": args.negative,
        "checkpoint": ckpt,
        "width": pick(args.width, "width", 1024),
        "height": pick(args.height, "height", 1024),
        "steps": pick(args.steps, "steps", 25),
        "cfg": pick(args.cfg, "cfg", 7.0),
        "sampler": pick(args.sampler, "sampler", "euler"),
        "scheduler": pick(args.scheduler, "scheduler", "normal"),
        "denoise": pick(args.denoise, "denoise", 1.0),
        "seed": seed,
        "batch": args.batch,
        "filename_prefix": args.filename_prefix,
        "init_image_name": init_name,
        "mask_name": mask_name,
        "source_path": args.init_image,   # local path (for reading source dimensions)
        "size": args.size,                # raw --size string; multi-stage types parse it
    }


def main():
    templates = load_templates()
    parser = build_parser(templates)
    args = parser.parse_args()

    if args.list_types:
        print("Available image types (--type):")
        for name, tmpl in sorted(templates.items()):
            print(f"  {name:12s} {tmpl.get('description', '')}")
        return

    base = f"http://{args.host}:{args.port}"

    if not server_reachable(base):
        if args.launch:
            launch_server(base, args.port)
        else:
            raise SystemExit(
                f"Cannot reach a ComfyUI server at {base}.\n"
                f"Start one with:  venv/Scripts/python.exe main.py --listen 0.0.0.0 --port {args.port}\n"
                f"or re-run this command with --launch to start one automatically.")

    checkpoints = available_checkpoints(base)

    if args.list_checkpoints:
        print("Checkpoints the server can see:")
        for name in checkpoints:
            print(f"  {name}")
        return

    # Resolve template + checkpoint (they inform each other).
    if args.type != "auto":
        if args.type not in templates:
            raise SystemExit(
                f"Unknown type '{args.type}'. Available: {', '.join(sorted(templates))}")
        type_name = args.type
        ckpt = resolve_checkpoint(args.checkpoint, checkpoints,
                                  templates[type_name].get("prefer_checkpoints"))
    else:
        ckpt = resolve_checkpoint(args.checkpoint, checkpoints,
                                  ["dreamshaper_8.safetensors"])
        type_name = detect_type(ckpt, templates)

    template = templates[type_name]

    if not args.prompt and not template.get("prompt_optional"):
        parser.error("a prompt is required (or use --list-types / --list-checkpoints)")

    if template.get("needs_init_image") and not args.init_image:
        raise SystemExit(f"Type '{type_name}' requires --init-image (a source image).")

    init_name = upload_image(base, args.init_image) if args.init_image else None
    mask_name = upload_image(base, args.mask) if args.mask else None

    seed = args.seed if args.seed is not None else random.randint(0, 2**63 - 1)
    p = resolve_params(args, template, ckpt, seed, init_name, mask_name)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Multi-stage templates take over orchestration via run(p, ctx); simple
    # templates just return one workflow graph via build(p).
    if callable(template.get("run")):
        ctx = {
            "base": base,
            "args": args,
            "out_dir": out_dir,
            "checkpoints": checkpoints,
            "submit": lambda wf, timeout=args.timeout: submit_and_wait(base, wf, timeout),
            "fetch_image_bytes": lambda image: fetch_image_bytes(base, image),
            "download_images": lambda entry, d=out_dir: download_images(base, entry, d),
            "api_get": lambda path: api_get(base, path),
        }
        saved = template["run"](p, ctx)
        if not saved:
            raise SystemExit("Run finished but produced no images.")
        print("Saved:")
        for path in saved:
            print(f"  {Path(path).resolve()}")
        return

    workflow = template["build"](p)

    print(f"Type       : {type_name}")
    print(f"Checkpoint : {ckpt}")
    print(f"Prompt     : {args.prompt}")
    if init_name:
        src = f"source {init_name}" + (f" + mask {mask_name}" if mask_name else "")
        print(f"Input      : {src} (size follows the source image)")
        print(f"Sampling   : {p['steps']} steps, cfg {p['cfg']}, denoise {p['denoise']}")
    else:
        print(f"Size/steps : {p['width']}x{p['height']}, {p['steps']} steps, cfg {p['cfg']}")
    print(f"Seed       : {seed}")

    result = api_post(base, "/prompt", {"prompt": workflow})
    prompt_id = result["prompt_id"]
    print(f"Queued     : {prompt_id} (waiting...)")

    entry = wait_for_result(base, prompt_id, args.timeout)
    saved = download_images(base, entry, out_dir)
    if not saved:
        raise SystemExit("Server finished but returned no images.")
    print("Saved:")
    for path in saved:
        print(f"  {path.resolve()}")


if __name__ == "__main__":
    main()
