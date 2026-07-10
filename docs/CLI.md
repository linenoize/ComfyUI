# `comfy_generate.py` — command-line image generation

A small, dependency-free CLI that drives a ComfyUI server to create images from
the terminal. You pick an **image type** (a workflow template), give it a prompt
and any overrides, and it submits the workflow, waits, and downloads the result.

- Tool: [`comfy_generate.py`](../comfy_generate.py)
- Templates: [`comfy_templates/`](../comfy_templates/) (one module per image type)

---

## 1. Prerequisites

The environment is already set up (torch + CUDA, deps from `requirements.txt`,
models in `models/checkpoints/`). Everything runs through the repo's venv:

```
venv/Scripts/python.exe comfy_generate.py ...
```

A ComfyUI server must be running on `http://127.0.0.1:8188`. You have two options:

**Let the CLI start it for you** (recommended for one-off use):

```
venv/Scripts/python.exe comfy_generate.py "a red fox in a snowy forest" --launch
```

`--launch` starts the server in the background if none is reachable, waits for
it to load (~30–90s the first time), then generates. The server **stays running**
afterward, so subsequent calls are fast and don't need `--launch` again.

**Or start it yourself** in a separate terminal and leave it up:

```
venv/Scripts/python.exe main.py --port 8188
```

---

## 2. First commands to run

```
# What image types (templates) exist?
venv/Scripts/python.exe comfy_generate.py --list-types

# What models does the server see?
venv/Scripts/python.exe comfy_generate.py --list-checkpoints

# Simplest generation (auto-picks a type + checkpoint):
venv/Scripts/python.exe comfy_generate.py "a lighthouse at dusk" --launch
```

Images are saved to `./output/` (override with `--output DIR`). The filename is
`<prefix>_00001_.png`; set the prefix with `--filename-prefix`.

---

## 3. Image types

Choose one with `--type`. If you omit `--type`, the tool **auto-detects** it from
the checkpoint name (e.g. a `...XLTURBO...` checkpoint → `sdxl-turbo`, a `flux...`
checkpoint → `flux`), falling back to `sd15`.

| `--type`     | What it does                              | Good default checkpoint (installed)         | Native size | Steps | CFG | Sampler / scheduler        |
|--------------|-------------------------------------------|---------------------------------------------|-------------|-------|-----|----------------------------|
| `sd15`       | SD 1.5 text-to-image                      | `dreamshaper_8.safetensors`                 | 512×512     | 20    | 7.0 | euler / normal             |
| `sdxl`       | SDXL text-to-image (highest quality)      | `juggernautXL_v8Rundiffusion.safetensors`   | 1024×1024   | 30    | 7.0 | dpmpp_2m / karras          |
| `sdxl-turbo` | Fast few-step SDXL (Turbo / Lightning)    | `wildcardxXLTURBO_...V10.safetensors`       | 1024×1024   | 6     | 2.0 | dpmpp_sde / sgm_uniform    |
| `flux`       | Flux dev fp8 (strong prompt adherence)    | `flux1-dev-fp8.safetensors`                 | 1024×1024   | 20    | 1.0 | euler / simple             |
| `img2img`    | Transform an existing image               | `dreamshaper_8.safetensors`                 | source img  | 20    | 7.0 | euler / normal, denoise 0.6|
| `inpaint`    | Repaint a masked region of an image       | `dreamshaper_8Inpainting.safetensors`       | source img  | 20    | 7.0 | euler / normal, denoise 1.0|
| `wallpaper`  | Fit a (tall) image to a wallpaper `--size`| `juggernautXL_v8Rundiffusion.safetensors`   | `--size`    | 28    | 7.0 | dpmpp_2m / karras          |

Every value in the table is a **default** — any `--flag` you pass overrides it.
`wallpaper` is a multi-stage type (detect focus → outpaint → upscale); see §4a.

> Note: `flux1-dev-fp8` is ~17 GB and the GPU has 16 GB VRAM, so ComfyUI offloads
> to system RAM. Flux works but is slower than SDXL; reduce `--steps`/size to speed
> up iteration.

---

## 4. Worked examples

### SD 1.5 — quick drafts
```
venv/Scripts/python.exe comfy_generate.py "a cozy bookstore cafe, warm light, watercolor" --type sd15 --seed 42
```

### SDXL — high quality
```
venv/Scripts/python.exe comfy_generate.py "a majestic lion on a rocky cliff at golden hour, highly detailed" --type sdxl --checkpoint juggernautXL_v8Rundiffusion.safetensors --width 1024 --height 1024 --steps 30
```

### SDXL Turbo — fast iteration (few steps, low CFG)
```
venv/Scripts/python.exe comfy_generate.py "a neon cyberpunk street at night, rain, reflections" --type sdxl-turbo --steps 6 --cfg 2.0
```

### Flux — strong prompt following
```
venv/Scripts/python.exe comfy_generate.py "a serene japanese garden with a red bridge over a koi pond" --type flux --steps 20
# faster preview:
venv/Scripts/python.exe comfy_generate.py "..." --type flux --steps 8 --width 768 --height 768
```

### img2img — restyle / vary an existing image
`--denoise` controls how much it changes (0.3 ≈ subtle, 0.7 ≈ strong):
```
venv/Scripts/python.exe comfy_generate.py "a wooden table with a bowl full of ripe strawberries, top-down" --type img2img --init-image output/mybase.png --denoise 0.65
```

### inpaint — edit just the masked area
The mask is a black image with **white where you want new content**:
```
# make a quick circular mask matching your image size:
venv/Scripts/python.exe -c "from PIL import Image, ImageDraw; m=Image.new('RGB',(512,512),'black'); d=ImageDraw.Draw(m); d.ellipse([160,160,352,352],fill='white'); m.save('input/mask.png')"

venv/Scripts/python.exe comfy_generate.py "a bowl full of ripe red strawberries" --type inpaint --init-image output/mybase.png --mask input/mask.png
```

### Batch + reproducibility
```
# 4 variations in one call:
venv/Scripts/python.exe comfy_generate.py "a fox" --type sdxl --batch 4

# fixed seed = reproducible; omit --seed for a random one each run:
venv/Scripts/python.exe comfy_generate.py "a fox" --type sdxl --seed 12345
```

---

## 4a. Wallpaper — turn a (tall) image into a wallpaper of an exact size

`--type wallpaper` takes a source image (typically portrait/tall) and produces a
wallpaper at the exact `--size` you ask for, keeping the artistic focus intact
and generating the rest of the scene around it. It runs a multi-stage pipeline:

1. **Find the focus** — BiRefNet saliency detects the main subject; the CLI
   computes its bounding box.
2. **Auto-compose** — decides, per image, whether the subject is *dominant*
   (fills the height, sides get generated) or *small* (scaled down, placed with
   surrounding scene generated), and centres it so it's never cropped.
3. **Outpaint** — extends the canvas to the target aspect in progressive ~200px
   passes (each conditioned on the last, so the scene stays continuous), using a
   local SDXL checkpoint. The prompt is a WD14 auto-caption of the source unless
   you pass `--prompt`.
4. **Harmonise + upscale** — a colour-match to the source palette and a light
   full-image pass remove seams, then `4x-UltraSharp` upscales and it's resized
   to the exact `--size`.

Everything is local, so NSFW sources are handled like any other.

```
# 4K wallpaper from a tall image (auto everything):
venv/Scripts/python.exe comfy_generate.py --type wallpaper --init-image tall.png --size 3840x2160

# named presets: 4k, 1440p, 1080p, ultrawide (3440x1440), ultrawide4k (5120x2160)
venv/Scripts/python.exe comfy_generate.py --type wallpaper --init-image tall.png --size ultrawide

# steer what gets generated around the subject (overrides the auto-caption):
venv/Scripts/python.exe comfy_generate.py --type wallpaper --init-image tall.png --size 1440p --prompt "misty pine forest, snow, dawn"

# pick the outpaint model (any installed SDXL checkpoint works):
venv/Scripts/python.exe comfy_generate.py --type wallpaper --init-image tall.png --size 4k -c epicrealismXL_v8Kiss.safetensors
```

Notes / current limits:
- Best results when the source palette is coherent (a normal photo). Sources with
  an extreme, localised tone (e.g. a near-black storm sky) can leave a faint step
  where the original meets the generated area.
- Requires the `color-matcher` package (already installed) and the local
  BiRefNet / 4x-UltraSharp / WD14 models (already present).
- Composition is currently symmetric-centred with auto dominant/small sizing;
  rule-of-thirds off-centre placement is a planned refinement.

---

## 5. All flags

| Flag | Default | Meaning |
|------|---------|---------|
| `prompt` (positional) | — | Positive text prompt. |
| `--negative` | "" | Negative prompt (ignored by Flux, which runs at CFG 1). |
| `--type`, `-t` | `auto` | Image type / template (`--list-types`). `auto` infers from checkpoint. |
| `--checkpoint`, `-c` | template auto-pick | Model to use (`--list-checkpoints`). |
| `--width` / `--height` | template default | Output size (ignored by img2img/inpaint). |
| `--steps` | template default | Sampling steps. |
| `--cfg` | template default | Guidance scale. |
| `--sampler` / `--scheduler` | template default | Sampler + scheduler names. |
| `--denoise` | template default | Denoise strength; img2img uses `<1.0`. |
| `--seed` | random | Sampler seed. |
| `--batch` | 1 | Number of images. |
| `--init-image` | — | Source image (required for img2img/inpaint). |
| `--mask` | — | Mask image (required for inpaint; white = repaint). |
| `--size` | 4k | Target size for `wallpaper`: `WxH` or a preset (4k, 1440p, 1080p, ultrawide, ultrawide4k). |
| `--filename-prefix` | `cli` | Output filename prefix. |
| `--output`, `-o` | `output` | Save directory. |
| `--host` / `--port` | 127.0.0.1 / 8188 | Server address. |
| `--timeout` | 600 | Seconds to wait for a result. |
| `--launch` | off | Auto-start a server if none is reachable. |
| `--list-types` / `--list-checkpoints` | — | List, then exit. |

---

## 6. How it works (for extending it)

`comfy_generate.py` never touches the model code directly. It:

1. Ensures a server is reachable (starts one with `--launch` if asked).
2. Picks a **template** (`comfy_templates/<type>.py`) and a checkpoint.
3. Uploads any `--init-image` / `--mask` to the server.
4. Calls the template's `build(p)` to get a ComfyUI **API-format workflow**.
5. POSTs it to `/prompt`, polls `/history/<id>`, and downloads images via `/view`.

### Adding a new image type

Drop a module in `comfy_templates/`. It's auto-discovered — no registration.
Each module defines a `TEMPLATE` dict (name, description, defaults, checkpoint
hints, whether it needs an init image) and a `build(p)` function that returns the
workflow graph. `p` is the resolved params dict:

```
prompt, negative, checkpoint, width, height, steps, cfg, sampler, scheduler,
denoise, seed, batch, filename_prefix, init_image_name, mask_name
```

The graph must end in a `SaveImage` node. See
[`comfy_templates/sd15.py`](../comfy_templates/sd15.py) for the reference and
[`comfy_templates/__init__.py`](../comfy_templates/__init__.py) for the full
contract. Tip: the easiest way to get a correct graph for a new pipeline is to
build it in the ComfyUI web UI, then **Workflow → Export (API)** and adapt the
resulting JSON into a `build(p)` function.

---

## 7. Planning the next step ("the other side")

This CLI is deliberately a thin, extensible base. To decide what to build next,
here are the open design questions — pick the ones that match how you want to use it:

**a. Which image types matter most?** The six here cover the common ground
(SD1.5 / SDXL / Turbo / Flux text-to-image, plus img2img and inpaint editing).
Candidate additions, each a new template module:
   - **LoRA support** — add `--lora NAME --lora-strength` (a `LoraLoader` node) so
     you can drive style/character LoRAs. Probably the highest-value next feature.
   - **ControlNet** — pose / depth / canny / lineart guidance from a control image
     (your `awsome-line-art` workflow suggests line-art is of interest).
   - **Upscaling / hi-res fix** — a second pass for larger, sharper outputs.
   - **Flux with separate UNet/CLIP/VAE** (GGUF or full weights) rather than the
     all-in-one fp8, if you want higher quality or quantized variants.

**b. How do you want to *pass* prompts?** Today it's one prompt per invocation.
Options: a `--prompts-file` for batches, a JSON "job" file (prompt + all params),
reading prompts from stdin, or a `--preset NAME` system that saves favourite
type+checkpoint+param combos under short names.

**c. What should the interface be?** The current shape is a one-shot CLI. If you
want to script many images or integrate elsewhere, worth deciding between:
keeping it a pure CLI, adding a thin Python API (`generate(prompt, type=...)`),
or a tiny batch runner that reads a CSV/JSON of jobs.

**d. Output handling.** Right now files land in `output/` with a prefix + counter.
Do you want per-run subfolders, embedded metadata (prompt/seed in the PNG), a
manifest (`results.json` mapping prompt → file → params), or auto-naming from the
prompt?

**e. Model management.** All checkpoints are local. If you'll add models often,
a `--list-checkpoints` is there today; we could add filtering, per-type model
menus, or download helpers.

The natural first increment is **presets + LoRA support**, since together they
turn this from "generate one image" into "reliably reproduce the looks I like."
When you're ready, tell me which of a–e you care about and I'll spec it out.
