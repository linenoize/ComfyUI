"""Image-to-image: transform an existing image with SD 1.5.

The source image is VAE-encoded into a latent, then partially re-diffused by
KSampler at a fractional `denoise`. There is NO EmptyLatentImage, so width and
height are ignored — the output matches the source image's size.

Selected only via `--type img2img` (never auto-detected). Requires --init-image.
"""

TEMPLATE = {
    "name": "img2img",
    "description": "Image-to-image: transform an existing image (SD 1.5).",
    "priority": 0,
    "matches": [],  # never auto-detected; must be chosen with --type img2img
    "prefer_checkpoints": ["dreamshaper_8.safetensors"],
    "defaults": {
        "steps": 20,
        "cfg": 7.0,
        "sampler": "euler",
        "scheduler": "normal",
        "denoise": 0.6,
    },
    "needs_init_image": True,
}


def build(p):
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
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["11", 0], "vae": ["4", 2]},
        },
        "11": {
            "class_type": "LoadImage",
            "inputs": {"image": p["init_image_name"]},
        },
    }
