"""Fast SDXL Turbo / Lightning text-to-image (distilled few-step models).

Same node graph as sd15/SDXL (CheckpointLoaderSimple -> two CLIPTextEncode ->
EmptyLatentImage -> KSampler -> VAEDecode -> SaveImage), but tuned for
distilled few-step SDXL checkpoints (Turbo, Lightning). These models produce a
full image in a handful of steps at low CFG, so the defaults use few steps and
a low guidance scale.
"""

TEMPLATE = {
    "name": "sdxl-turbo",
    "description": "Fast SDXL Turbo/Lightning text-to-image (1024px, few-step distilled models).",
    "priority": 20,  # higher than plain sdxl so turbo/lightning checkpoints win
    "matches": ["turbo", "lightning"],
    "prefer_checkpoints": [
        "wildcardxXLTURBO_wildcardxXLTURBOV10.safetensors",
        "realvisxlV40_v40LightningBakedvae.safetensors",
    ],
    "defaults": {
        "width": 1024,
        "height": 1024,
        "steps": 6,
        "cfg": 2.0,
        "sampler": "dpmpp_sde",
        "scheduler": "sgm_uniform",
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
