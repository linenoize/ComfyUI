"""Turn a source image (usually tall) into a wallpaper of an exact requested size.

This is a *multi-stage* template (it defines run(p, ctx) instead of build(p)):

  Stage 1  Detect the artistic focus with BiRefNet saliency -> subject bounding box.
  Python   Auto-compose: decide how large the subject should sit on the target-
           aspect canvas and how much to extend on each side (never cropping it).
  Stage 2  Outpaint the extended area with a local SDXL checkpoint (prompt taken
           from a WD14 auto-caption of the source, unless --prompt is given), then
           upscale with 4x-UltraSharp and resize to the exact requested WxH.

Everything runs locally, so NSFW sources are handled the same as any other.

Usage:
    comfy_generate.py --type wallpaper --init-image tall.png --size 3840x2160
    comfy_generate.py --type wallpaper --init-image tall.png --size ultrawide \
        --prompt "misty pine forest, snow"   # override the auto-caption
"""

import io
import math

from PIL import Image
import numpy as np

TEMPLATE = {
    "name": "wallpaper",
    "description": "Focus-aware: fit a (tall) image onto a wallpaper canvas of a "
                   "requested --size by outpainting + upscaling.",
    "priority": -1,          # never auto-detected; must be chosen explicitly
    "matches": [],
    "prefer_checkpoints": [
        "juggernautXL_v8Rundiffusion.safetensors",
        "juggernautXL_v7Rundiffusion.safetensors",
        "epicrealismXL_v8Kiss.safetensors",
    ],
    "defaults": {
        "steps": 28,
        "cfg": 7.0,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
        "denoise": 1.0,
    },
    "needs_init_image": True,
    "prompt_optional": True,  # falls back to a WD14 auto-caption
}

# Named target sizes (width x height).
PRESETS = {
    "4k": (3840, 2160), "uhd": (3840, 2160),
    "1440p": (2560, 1440), "qhd": (2560, 1440),
    "1080p": (1920, 1080), "fhd": (1920, 1080),
    "ultrawide": (3440, 1440), "uw": (3440, 1440),
    "ultrawide4k": (5120, 2160), "uw4k": (5120, 2160),
}

BIREFNET_MODEL = "BiRefNet-ep480.pth"
WD14_MODEL = "wd-v1-4-vit-tagger-v2"          # installed locally (no download)
UPSCALE_MODEL = "4x-UltraSharp.pth"
NEGATIVE = ("blurry, seam, visible border, distorted, deformed, duplicate, "
            "watermark, text, signature, low quality, jpeg artifacts")
WORK_LONG = 1536                               # long side of the outpaint canvas
STEP_PX = 200                                  # max extension per progressive pass
FEATHER = 40                                   # blend width at each new border
UNIFY_DENOISE = 0.30                           # final full-image pass to harmonize tone


def _parse_size(size):
    if not size:
        print("No --size given; defaulting to 4k (3840x2160).")
        return 3840, 2160
    key = size.lower().strip()
    if key in PRESETS:
        return PRESETS[key]
    for sep in ("x", "X", "*", ","):
        if sep in key:
            w, h = key.split(sep, 1)
            return int(w), int(h)
    raise SystemExit(
        f"Could not parse --size '{size}'. Use WxH (e.g. 3840x2160) or a preset: "
        + ", ".join(sorted(PRESETS)))


def _round8(v):
    return max(8, int(round(v / 8)) * 8)


def _first_image(entry):
    for node_output in entry.get("outputs", {}).values():
        imgs = node_output.get("images")
        if imgs:
            return imgs[0]
    return None


def _bbox_fractions(mask_png_bytes):
    """Return the salient region's bbox as fractions (x0,y0,x1,y1) of the mask,
    or None if the mask is essentially empty."""
    im = Image.open(io.BytesIO(mask_png_bytes)).convert("L")
    w, h = im.size
    arr = np.asarray(im)
    ys, xs = np.where(arr > 40)          # threshold out near-black background
    if xs.size == 0:
        return None
    x0, x1 = xs.min(), xs.max() + 1
    y0, y1 = ys.min(), ys.max() + 1
    return (x0 / w, y0 / h, x1 / w, y1 / h)


def _compose(Ws, Hs, bbox_frac, Wt, Ht):
    """Decide placed size + per-side padding on the target-aspect work canvas."""
    if Wt >= Ht:
        workW, workH = WORK_LONG, _round8(WORK_LONG * Ht / Wt)
    else:
        workH, workW = WORK_LONG, _round8(WORK_LONG * Wt / Ht)

    if bbox_frac is None:                # no subject found: treat whole image as focus
        bbox_frac = (0.0, 0.0, 1.0, 1.0)
    bx0, by0, bx1, by1 = (bbox_frac[0] * Ws, bbox_frac[1] * Hs,
                          bbox_frac[2] * Ws, bbox_frac[3] * Hs)
    subj_h = max(1.0, by1 - by0)
    subj_h_frac = subj_h / Hs
    dominant = subj_h_frac >= 0.62       # auto: big subject -> fill height

    if dominant:
        scale = workH / Hs
    else:
        scale = (0.58 * workH) / subj_h  # small subject -> ~58% of canvas height
    placedH = _round8(Hs * scale)
    placedW = _round8(Ws * scale)
    if placedH > workH:                  # never taller than the canvas
        scale = workH / Hs
        placedH, placedW = _round8(Hs * scale), _round8(Ws * scale)
    if placedW > workW:                  # never wider than the canvas
        scale = workW / Ws
        placedW, placedH = _round8(Ws * scale), _round8(Hs * scale)

    subj_cx = ((bx0 + bx1) / 2) * scale
    subj_cy = ((by0 + by1) / 2) * scale
    left = round(workW / 2 - subj_cx)                 # center subject horizontally
    top = 0 if dominant else round(workH / 2 - subj_cy)
    left = max(0, min(left, workW - placedW))
    top = max(0, min(top, workH - placedH))
    right = workW - placedW - left
    bottom = workH - placedH - top
    return {
        "workW": workW, "workH": workH, "placedW": placedW, "placedH": placedH,
        "left": left, "top": top, "right": right, "bottom": bottom,
        "dominant": dominant,
    }


def _detect_graph(image_name):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "2": {"class_type": "BiRefNet_ModelLoader_Zho",
              "inputs": {"birefnet_model": BIREFNET_MODEL}},
        "3": {"class_type": "BiRefNet_Zho",
              "inputs": {"birefnetmodel": ["2", 0], "image": ["1", 0]}},
        "4": {"class_type": "MaskToImage", "inputs": {"mask": ["3", 1]}},
        "5": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": "wp_mask", "images": ["4", 0]}},
    }


def _split(total, k):
    """Distribute `total` px across k passes (remainder loaded onto the last passes)."""
    base = total // k
    rem = total - base * k
    return [base + (1 if i >= k - rem else 0) for i in range(k)]


def _generate_graph(p, geo):
    """Chain of progressive outpaint passes -> upscale -> exact resize, one graph.

    Extending the canvas in ~200px chunks (each pass conditioned on the previous
    decode) keeps the horizon/scene continuous instead of hallucinating a new
    scene in one big jump."""
    image_name = p["init_image_name"]
    steps = max(1, math.ceil(max(geo["left"], geo["top"],
                                 geo["right"], geo["bottom"]) / STEP_PX))
    Ls, Ts = _split(geo["left"], steps), _split(geo["top"], steps)
    Rs, Bs = _split(geo["right"], steps), _split(geo["bottom"], steps)

    graph = {
        "10": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "11": {"class_type": "ImageScale",
               "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                          "width": geo["placedW"], "height": geo["placedH"],
                          "crop": "disabled"}},
        "13": {"class_type": "CheckpointLoaderSimple",
               "inputs": {"ckpt_name": p["checkpoint"]}},
        "14": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["13", 1]}},
        "15": {"class_type": "CLIPTextEncode",
               "inputs": {"text": NEGATIVE, "clip": ["13", 1]}},
    }
    if p.get("prompt"):
        graph["14"]["inputs"]["text"] = p["prompt"]
    else:
        graph["20"] = {"class_type": "WD14Tagger|pysssss",
                       "inputs": {"image": ["10", 0], "model": WD14_MODEL,
                                  "threshold": 0.35, "character_threshold": 0.85,
                                  "replace_underscore": True, "trailing_comma": False,
                                  "exclude_tags": ""}}
        graph["14"]["inputs"]["text"] = ["20", 0]   # feed caption into the encoder

    cur = ["11", 0]                              # image being progressively extended
    for i in range(steps):
        if not (Ls[i] or Ts[i] or Rs[i] or Bs[i]):
            continue                             # nothing to add this pass
        pad, cond, ks, dec = f"3{i}0", f"3{i}1", f"3{i}2", f"3{i}3"
        graph[pad] = {"class_type": "ImagePadForOutpaint",
                      "inputs": {"image": cur, "left": Ls[i], "top": Ts[i],
                                 "right": Rs[i], "bottom": Bs[i], "feathering": FEATHER}}
        graph[cond] = {"class_type": "InpaintModelConditioning",
                       "inputs": {"positive": ["14", 0], "negative": ["15", 0],
                                  "vae": ["13", 2], "pixels": [pad, 0],
                                  "mask": [pad, 1], "noise_mask": True}}
        graph[ks] = {"class_type": "KSampler",
                     "inputs": {"seed": p["seed"] + i, "steps": p["steps"],
                                "cfg": p["cfg"], "sampler_name": p["sampler"],
                                "scheduler": p["scheduler"], "denoise": 1.0,
                                "model": ["13", 0], "positive": [cond, 0],
                                "negative": [cond, 1], "latent_image": [cond, 2]}}
        graph[dec] = {"class_type": "VAEDecode",
                      "inputs": {"samples": [ks, 0], "vae": ["13", 2]}}
        cur = [dec, 0]

    # Match the generated regions to the SOURCE palette so an exotic source tone
    # (e.g. vivid red desert) propagates outward instead of leaving a colour box.
    graph["43"] = {"class_type": "ColorMatch",
                   "inputs": {"image_ref": ["11", 0], "image_target": cur,
                              "method": "mkl"}}
    cur = ["43", 0]

    # Final full-image, low-denoise pass to harmonize exposure across the seams
    # (the masked outpaint keeps original pixels exactly, so tone can otherwise
    # step at each border). This unifies lighting and erases residual banding.
    graph["40"] = {"class_type": "VAEEncode",
                   "inputs": {"pixels": cur, "vae": ["13", 2]}}
    graph["41"] = {"class_type": "KSampler",
                   "inputs": {"seed": p["seed"] + 999, "steps": p["steps"],
                              "cfg": p["cfg"], "sampler_name": p["sampler"],
                              "scheduler": p["scheduler"], "denoise": UNIFY_DENOISE,
                              "model": ["13", 0], "positive": ["14", 0],
                              "negative": ["15", 0], "latent_image": ["40", 0]}}
    graph["42"] = {"class_type": "VAEDecode",
                   "inputs": {"samples": ["41", 0], "vae": ["13", 2]}}
    cur = ["42", 0]

    graph["19"] = {"class_type": "UpscaleModelLoader",
                   "inputs": {"model_name": UPSCALE_MODEL}}
    graph["21"] = {"class_type": "ImageUpscaleWithModel",
                   "inputs": {"upscale_model": ["19", 0], "image": cur}}
    graph["22"] = {"class_type": "ImageScale",
                   "inputs": {"image": ["21", 0], "upscale_method": "lanczos",
                              "width": p["target"][0], "height": p["target"][1],
                              "crop": "disabled"}}
    graph["23"] = {"class_type": "SaveImage",
                   "inputs": {"filename_prefix": p["filename_prefix"], "images": ["22", 0]}}
    return graph, steps


def run(p, ctx):
    Wt, Ht = _parse_size(p["size"])
    p["target"] = (Wt, Ht)
    src = Image.open(p["source_path"])
    Ws, Hs = src.size

    print(f"Type       : wallpaper")
    print(f"Checkpoint : {p['checkpoint']}")
    print(f"Source     : {p['source_path']} ({Ws}x{Hs})")
    print(f"Target     : {Wt}x{Ht}")

    # Stage 1 — find the artistic focus.
    print("Detecting artistic focus (BiRefNet)...")
    entry = ctx["submit"](_detect_graph(p["init_image_name"]))
    mask_img = _first_image(entry)
    if not mask_img:
        raise SystemExit("Focus detection produced no mask.")
    bbox_frac = _bbox_fractions(ctx["fetch_image_bytes"](mask_img))
    if bbox_frac is None:
        print("  no clear subject found; treating the whole image as the focus.")

    geo = _compose(Ws, Hs, bbox_frac, Wt, Ht)
    mode = "dominant subject (fill height)" if geo["dominant"] else "small subject (extend around)"
    print(f"Composition: {mode}; canvas {geo['workW']}x{geo['workH']}, "
          f"source placed {geo['placedW']}x{geo['placedH']} "
          f"(pad L{geo['left']} R{geo['right']} T{geo['top']} B{geo['bottom']})")
    print("Prompt     : " + (p["prompt"] if p.get("prompt") else "(auto WD14 caption of source)"))
    print(f"Seed       : {p['seed']}")

    # Stage 2 — progressive outpaint + upscale to the exact requested size.
    graph, passes = _generate_graph(p, geo)
    print(f"Outpainting in {passes} progressive pass(es) + upscaling...")
    entry = ctx["submit"](graph)
    return ctx["download_images"](entry)
