"""Stable Diffusion 1.5 text-to-image.

Reference template: a plain checkpoint -> CLIP encode -> KSampler -> VAEDecode
-> SaveImage graph. Copy this file as the starting point for new image types.
"""

TEMPLATE = {
    "name": "sd15",
    "description": "Stable Diffusion 1.5 text-to-image (512px native).",
    "priority": 0,  # fallback default
    "matches": ["dreamshaper_8", "sd15", "sd-1-5", "v1-5", "realisticvision"],
    "prefer_checkpoints": ["dreamshaper_8.safetensors"],
    "defaults": {
        "width": 512,
        "height": 512,
        "steps": 20,
        "cfg": 7.0,
        "sampler": "euler",
        "scheduler": "normal",
        "denoise": 1.0,
    },
    "needs_init_image": False,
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
                "latent_image": ["5", 0],
            },
        },
        "4": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": p["checkpoint"]},
        },
        "5": {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": p["width"],
                "height": p["height"],
                "batch_size": p["batch"],
            },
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
    }
