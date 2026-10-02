"""Local RemoteCLIP adapter; no model-hub access at runtime."""

from functools import lru_cache
from hashlib import sha256
import json

import numpy as np
from PIL import Image

from app.core.storage import storage_root

MODEL_VERSION = "remoteclip-vit-b-32-v1"
WEIGHTS_NAME = "RemoteCLIP-ViT-B-32.pt"


class RemoteClipEncoder:
    model_version = MODEL_VERSION

    def __init__(self):
        try:
            import open_clip
            import torch
        except ImportError as exc:
            raise RuntimeError("Install the local ML dependencies before using semantic indexing/search") from exc

        folder = storage_root() / "models" / "remoteclip-v1"
        weights = folder / WEIGHTS_NAME
        provenance = folder / "provenance.json"
        if not weights.is_file() or not provenance.is_file():
            raise RuntimeError("Local RemoteCLIP weights and provenance are required")
        expected = json.loads(provenance.read_text(encoding="utf-8-sig"))["sha256"]
        digest = sha256()
        with weights.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != expected.lower():
            raise RuntimeError("Local RemoteCLIP checksum mismatch")
        model, _, preprocess = open_clip.create_model_and_transforms("ViT-B-32", pretrained=None)
        state = torch.load(weights, map_location="cpu", weights_only=True)
        model.load_state_dict(state, strict=True)
        self.model = model.eval()
        self.preprocess = preprocess
        self.tokenizer = open_clip.get_tokenizer("ViT-B-32")
        self.torch = torch

    def encode_image(self, image: Image.Image) -> np.ndarray:
        with self.torch.inference_mode():
            vector = self.model.encode_image(self.preprocess(image).unsqueeze(0))
            vector = vector / vector.norm(dim=-1, keepdim=True)
        return vector[0].cpu().numpy().astype("float32")

    def encode_text(self, query: str) -> np.ndarray:
        with self.torch.inference_mode():
            vector = self.model.encode_text(self.tokenizer([query]))
            vector = vector / vector.norm(dim=-1, keepdim=True)
        return vector[0].cpu().numpy().astype("float32")


@lru_cache(maxsize=1)
def get_encoder() -> RemoteClipEncoder:
    return RemoteClipEncoder()
