"""Compact local Sentinel-2 detector and region classifier.

Imported only in the ML worker/training runtime, where PyTorch is installed.
Weights are always loaded from checksum-verified local artifacts.
"""

from hashlib import sha256
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from app.services.evaluation import CLASSES

BANDS = ("B02", "B03", "B04", "B08", "B11", "B12")
MODEL_ARCHITECTURE = "sentinel2-siamese-unet16-regioncnn-v1"


class ConvBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(in_channels, out_channels, 3, padding=1), nn.BatchNorm2d(out_channels), nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, 3, padding=1), nn.BatchNorm2d(out_channels), nn.ReLU(inplace=True),
        )

    def forward(self, image):
        return self.layers(image)


class SiameseUNet(nn.Module):
    def __init__(self, in_channels: int = 6, base_channels: int = 16):
        super().__init__()
        c = base_channels
        if in_channels < 1 or c < 1:
            raise ValueError("in_channels and base_channels must be positive")
        self.enc1 = ConvBlock(in_channels, c)
        self.enc2 = ConvBlock(c, 2 * c)
        self.enc3 = ConvBlock(2 * c, 4 * c)
        self.enc4 = ConvBlock(4 * c, 8 * c)
        self.dec3 = ConvBlock(8 * c + 4 * c, 4 * c)
        self.dec2 = ConvBlock(4 * c + 2 * c, 2 * c)
        self.dec1 = ConvBlock(2 * c + c, c)
        self.output = nn.Conv2d(c, 1, 1)

    def _encode(self, image):
        a = self.enc1(image)
        b = self.enc2(F.max_pool2d(a, 2))
        c = self.enc3(F.max_pool2d(b, 2))
        d = self.enc4(F.max_pool2d(c, 2))
        return a, b, c, d

    def forward(self, before, after):
        left, right = self._encode(before), self._encode(after)
        diff = [torch.abs(a - b) for a, b in zip(left, right)]
        x = self.dec3(torch.cat([F.interpolate(diff[3], size=diff[2].shape[-2:], mode="bilinear", align_corners=False), diff[2]], dim=1))
        x = self.dec2(torch.cat([F.interpolate(x, size=diff[1].shape[-2:], mode="bilinear", align_corners=False), diff[1]], dim=1))
        x = self.dec1(torch.cat([F.interpolate(x, size=diff[0].shape[-2:], mode="bilinear", align_corners=False), diff[0]], dim=1))
        return self.output(x)


class RegionClassifier(nn.Module):
    def __init__(self):
        super().__init__()
        self.features = nn.Sequential(
            ConvBlock(12, 16), nn.MaxPool2d(2),
            ConvBlock(16, 32), nn.MaxPool2d(2),
            ConvBlock(32, 64), nn.AdaptiveAvgPool2d(1),
        )
        self.output = nn.Linear(64, len(CLASSES) + 1)

    def forward(self, before, after):
        x = self.features(torch.cat([before, after], dim=1)).flatten(1)
        return self.output(x)


def reflectance_stack(bands: dict[str, np.ndarray]) -> np.ndarray:
    """Use bounded reflectance with nodata set to zero; quality mask is separate."""
    stack = np.stack([bands[band] for band in BANDS]).astype(np.float32)
    return np.nan_to_num(np.clip(stack, 0, 1), nan=0.0, posinf=0.0, neginf=0.0)


def verified_load(model: nn.Module, path: Path, expected_sha256: str, device: str):
    digest = sha256(path.read_bytes()).hexdigest()
    if digest.lower() != expected_sha256.lower():
        raise RuntimeError(f"Model checksum mismatch: {path.name}")
    model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=True)
    return model.to(device).eval()


def sliding_window_probabilities(model: SiameseUNet, before: np.ndarray, after: np.ndarray, *, device: str = "cpu", tile: int = 256, stride: int = 192) -> np.ndarray:
    """Overlap-average logits in bounded 256-pixel tiles."""
    height, width = before.shape[-2:]
    result = np.zeros((height, width), dtype=np.float32)
    counts = np.zeros((height, width), dtype=np.float32)
    rows = list(range(0, max(1, height - tile + 1), stride))
    cols = list(range(0, max(1, width - tile + 1), stride))
    rows.append(max(0, height - tile))
    cols.append(max(0, width - tile))
    with torch.inference_mode():
        for row in sorted(set(rows)):
            for col in sorted(set(cols)):
                patch_before = np.zeros((6, tile, tile), dtype=np.float32)
                patch_after = np.zeros((6, tile, tile), dtype=np.float32)
                h, w = min(tile, height - row), min(tile, width - col)
                patch_before[:, :h, :w] = before[:, row:row + h, col:col + w]
                patch_after[:, :h, :w] = after[:, row:row + h, col:col + w]
                a = torch.from_numpy(patch_before[None]).to(device)
                b = torch.from_numpy(patch_after[None]).to(device)
                probability = torch.sigmoid(model(a, b))[0, 0, :h, :w].cpu().numpy()
                result[row:row + h, col:col + w] += probability
                counts[row:row + h, col:col + w] += 1
    return result / np.maximum(counts, 1)


def crop_pair(before: np.ndarray, after: np.ndarray, row: int, col: int, size: int = 64) -> tuple[np.ndarray, np.ndarray]:
    """Center a fixed-size classifier patch on a candidate or labeled site."""
    def crop(array):
        padded = np.pad(array, ((0, 0), (size, size), (size, size)))
        center_row, center_col = row + size, col + size
        return padded[:, center_row - size // 2:center_row + size // 2, center_col - size // 2:center_col + size // 2]
    return crop(before), crop(after)
