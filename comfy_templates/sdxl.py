"""Stable Diffusion XL text-to-image.

Same node graph as sd15 (CheckpointLoaderSimple -> two CLIPTextEncode ->
EmptyLatentImage -> KSampler -> VAEDecode -> SaveImage) but tuned for SDXL:
1024px native resolution and the dpmpp_2m/karras sampler defaults that suit
SDXL checkpoints such as Juggernaut XL.
"""

TEMPLATE = {
    "name": "sdxl",
    "description": "Stable Diffusion XL text-to-image (1024px native, dpmpp_2m/karras).",
    "priority": 10,
    "matches": ["xl", "juggernaut", "realvis", "epicrealism", "crystalclear", "animemix"],
    "prefer_checkpoints": [
        "juggernautXL_v8Rundiffusion.safetensors",
        "juggernautXL_v7Rundiffusion.safetensors",
    ],
    "defaults": {
        "width": 1024,
        "height": 1024,
        "steps": 30,
        "cfg": 7.0,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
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
