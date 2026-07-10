"""Inpainting: repaint the masked region of an existing image with SD 1.5.

The source image and a mask are VAE-encoded together (VAEEncodeForInpaint);
KSampler then regenerates only the masked area. The mask's RED channel is the
selector — white = repaint, black = keep. `grow_mask_by` feathers the edge.

Selected only via `--type inpaint` (never auto-detected). Requires --init-image
and --mask.
"""

TEMPLATE = {
    "name": "inpaint",
    "description": "Inpainting: repaint the masked region of an image (SD 1.5).",
    "priority": 0,
    "matches": [],  # never auto-detected; must be chosen with --type inpaint
    "prefer_checkpoints": [
        "dreamshaper_8Inpainting.safetensors",
        "dreamshaper_8.safetensors",
    ],
    "defaults": {
        "steps": 20,
        "cfg": 7.0,
        "sampler": "euler",
        "scheduler": "normal",
        "denoise": 1.0,
    },
    "needs_init_image": True,
}


def build(p):
    if p["mask_name"] is None:
        raise ValueError("inpaint requires --mask (white = area to repaint)")
    return {
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": p["seed"],
                "steps": p["steps"],
                "cfg": p["cfg"],
                "sampler_name": p["sampler"],
                "scheduler": p["scheduler"],
                "denoise": p["denoise"],
                "model": ["4", 0],
                "positive": ["6", 0],
                "negative": ["7", 0],
                "latent_image": ["10", 0],
            },
        },
        "4": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": p["checkpoint"]},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": p["prompt"], "clip": ["4", 1]},
        },
        "7": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": p["negative"], "clip": ["4", 1]},
        },
        "8": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["3", 0], "vae": ["4", 2]},
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": p["filename_prefix"], "images": ["8", 0]},
        },
        "10": {
            "class_type": "VAEEncodeForInpaint",
            "inputs": {
                "pixels": ["11", 0],
                "vae": ["4", 2],
                "mask": ["12", 0],
                "grow_mask_by": 6,
            },
        },
        "11": {
            "class_type": "LoadImage",
            "inputs": {"image": p["init_image_name"]},
        },
        "12": {
            "class_type": "LoadImageMask",
            "inputs": {"image": p["mask_name"], "channel": "red"},
        },
    }
