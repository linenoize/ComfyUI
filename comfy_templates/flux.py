"""Flux dev (fp8 all-in-one checkpoint) text-to-image.

Flux needs a different graph than SD/SDXL. `flux1-dev-fp8.safetensors` is an
all-in-one checkpoint that loads via CheckpointLoaderSimple (MODEL/CLIP/VAE).
Key differences from SD:
  * The positive prompt is wrapped in FluxGuidance (guidance hardcoded to 3.5).
  * Flux runs at CFG 1.0, so the negative conditioning is unused — we feed the
    KSampler a ConditioningZeroOut of an empty CLIPTextEncode.
  * Flux is a 16-channel latent model, so the empty latent comes from
    EmptySD3LatentImage (NOT EmptyLatentImage).
"""

TEMPLATE = {
    "name": "flux",
    "description": "Flux dev fp8 all-in-one text-to-image (1024px native, guidance 3.5).",
    "priority": 30,
    "matches": ["flux"],
    "prefer_checkpoints": ["flux1-dev-fp8.safetensors"],
    "defaults": {
        "width": 1024,
        "height": 1024,
        "steps": 20,
        "cfg": 1.0,
        "sampler": "euler",
        "scheduler": "simple",
        "denoise": 1.0,
    },
    "needs_init_image": False,
}


def build(p):
    return {
        "4": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": p["checkpoint"]},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": p["prompt"], "clip": ["4", 1]},
        },
        "10": {
            "class_type": "FluxGuidance",
            "inputs": {"conditioning": ["6", 0], "guidance": 3.5},
        },
        "7": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "", "clip": ["4", 1]},
        },
        "11": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["7", 0]},
        },
        "5": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {
                "width": p["width"],
                "height": p["height"],
                "batch_size": p["batch"],
            },
        },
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
                "positive": ["10", 0],
                "negative": ["11", 0],
                "latent_image": ["5", 0],
            },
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
