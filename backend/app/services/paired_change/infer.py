"""Checkpoint-gated georeferenced inference; no random-weight predictions."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import Affine
import torch

from app.services.change_model import SiameseUNet
from .dataset import read_manifest


def overlapping_probability(model, before: np.ndarray, after: np.ndarray, device: str, tile: int, stride: int) -> np.ndarray:
    height, width = before.shape[-2:]
    total = np.zeros((height, width), dtype=np.float32)
    weight = np.zeros((height, width), dtype=np.float32)
    rows = sorted(set(list(range(0, max(1, height - tile + 1), stride)) + [max(0, height - tile)]))
    cols = sorted(set(list(range(0, max(1, width - tile + 1), stride)) + [max(0, width - tile)]))
    with torch.inference_mode():
        for row in rows:
            for col in cols:
                h, w = min(tile, height - row), min(tile, width - col)
                left = np.zeros((before.shape[0], tile, tile), dtype=np.float32)
                right = np.zeros_like(left)
                left[:, :h, :w], right[:, :h, :w] = before[:, row:row+h, col:col+w], after[:, row:row+h, col:col+w]
                a = torch.from_numpy(left[None]).to(device)
                b = torch.from_numpy(right[None]).to(device)
                probability = torch.sigmoid(model(a, b))[0, 0, :h, :w].cpu().numpy()
                total[row:row+h, col:col+w] += probability
                weight[row:row+h, col:col+w] += 1
    return total / np.maximum(weight, 1)


def infer(manifest: Path, checkpoint: Path, output: Path, *, tile: int = 256, stride: int = 256,
          threshold_override: float | None = None, device: str = "auto") -> dict:
    if not checkpoint.is_file():
        raise FileNotFoundError("Validated compatible checkpoint required; no local training checkpoint exists")
    artifact = torch.load(checkpoint, map_location="cpu", weights_only=True)
    metadata = artifact["metadata"]
    threshold = threshold_override if threshold_override is not None else metadata.get("selected_threshold")
    if threshold is None or not 0 < float(threshold) < 1:
        raise ValueError("Checkpoint lacks a validated threshold")
    device = "cuda" if device == "auto" and torch.cuda.is_available() else "cpu" if device == "auto" else device
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")
    model = SiameseUNet(int(metadata["in_channels"]), int(metadata["base_channels"]))
    model.load_state_dict(artifact["model_state"], strict=True)
    model.to(device).eval()
    output.mkdir(parents=True, exist_ok=True)
    rows = read_manifest(manifest)
    complete = []
    for row in rows:
        with np.load(row["before_tensor_path"]) as tensor:
            before, after, valid = tensor["before"], tensor["after"], tensor["valid"].astype(bool)
        if before.shape[0] != metadata["in_channels"] or json.loads(row["band_names"]) != metadata["input_bands"] or json.loads(row["scaling"]) != metadata["normalisation"]:
            raise ValueError(f"Checkpoint channels/bands/scaling incompatible with {row['tile_id']}")
        probability = overlapping_probability(model, before, after, device, tile, stride)
        probability[~valid] = 0
        binary = ((probability >= threshold) & valid).astype(np.uint8)
        folder = output / row["tile_id"]
        folder.mkdir(exist_ok=True)
        transform = Affine(*json.loads(row["transform"]))
        profile = {"driver": "GTiff", "width": valid.shape[1], "height": valid.shape[0], "count": 1,
                   "crs": row["crs"], "transform": transform, "compress": "deflate"}
        with rasterio.open(folder / "change_probability.tif", "w", dtype="float32", nodata=None, **profile) as dst:
            dst.write(probability.astype(np.float32), 1)
            dst.write_mask(valid.astype(np.uint8) * 255)
        with rasterio.open(folder / "change_mask.tif", "w", dtype="uint8", nodata=None, **profile) as dst:
            dst.write(binary, 1)
            dst.write_mask(valid.astype(np.uint8) * 255)
        Image.fromarray((probability * 255).round().astype(np.uint8)).save(folder / "probability.png")
        Image.fromarray(binary * 255).save(folder / "mask.png")
        complete.append({"tile_id": row["tile_id"], "probability_tif": str(folder / "change_probability.tif"), "mask_tif": str(folder / "change_mask.tif")})
    summary = {"model_id": checkpoint.name + ":" + __import__("hashlib").sha256(checkpoint.read_bytes()).hexdigest()[:16],
               "threshold": threshold, "tiles": len(complete), "outputs": complete}
    (output / "inference.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
