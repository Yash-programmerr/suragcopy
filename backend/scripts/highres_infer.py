"""Isolated MBCTD runner. Prints only a JSON result; image-space coordinates only."""

import json
import os
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
import torch


def load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(ImageOps.exif_transpose(image).convert("RGB"))


def align(before: np.ndarray, after: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if before.shape != after.shape:
        raise ValueError("Before and after image dimensions differ")
    gray_before = cv2.cvtColor(before, cv2.COLOR_RGB2GRAY)
    gray_after = cv2.cvtColor(after, cv2.COLOR_RGB2GRAY)
    height, width = before.shape[:2]
    detector = cv2.ORB_create(nfeatures=3000)
    left_key, left_desc = detector.detectAndCompute(gray_before, None)
    right_key, right_desc = detector.detectAndCompute(gray_after, None)
    matrix, inliers = None, None
    if left_desc is not None and right_desc is not None:
        pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(left_desc, right_desc, k=2)
        good = [a for a, b in pairs if a.distance < 0.72 * b.distance]
        if len(good) >= 20:
            left_points = np.float32([left_key[m.queryIdx].pt for m in good])
            right_points = np.float32([right_key[m.trainIdx].pt for m in good])
            matrix, inliers = cv2.estimateAffinePartial2D(right_points, left_points, method=cv2.RANSAC, ransacReprojThreshold=3)
    feature_aligned = matrix is not None and inliers is not None and int(inliers.sum()) >= 20 and float(inliers.mean()) >= 0.55
    if feature_aligned:
        scale = float(np.linalg.norm(matrix[0, :2]))
        angle = float(np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0])))
        if not 0.98 <= scale <= 1.02 or abs(angle) > 2 or abs(matrix[0, 2]) > width * .08 or abs(matrix[1, 2]) > height * .08:
            raise ValueError("Before/after framing or scale differs too much")
        flags = 0
    else:
        # Large real construction can remove most ORB matches. ECC on reduced grayscale
        # permits small shifts only, and still rejects unrelated views by correlation.
        shrink = min(1.0, 1024 / max(width, height))
        small_size = (round(width * shrink), round(height * shrink))
        left = cv2.resize(gray_before, small_size).astype("float32") / 255
        right = cv2.resize(gray_after, small_size).astype("float32") / 255
        try:
            score, matrix = cv2.findTransformECC(left, right, np.eye(2, 3, dtype="float32"), cv2.MOTION_TRANSLATION,
                                                 (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5), None, 5)
        except cv2.error as exc:
            raise ValueError("Before/after alignment is unreliable") from exc
        matrix[0, 2] /= shrink
        matrix[1, 2] /= shrink
        if score < 0.25 or abs(matrix[0, 2]) > width * .08 or abs(matrix[1, 2]) > height * .08:
            raise ValueError("Before/after alignment is unreliable")
        flags = cv2.WARP_INVERSE_MAP
    aligned = cv2.warpAffine(after, matrix, (width, height), flags=cv2.INTER_LINEAR | flags, borderMode=cv2.BORDER_CONSTANT)
    valid = cv2.warpAffine(np.ones((height, width), dtype=np.uint8), matrix, (width, height), flags=cv2.INTER_NEAREST | flags) > 0
    return aligned, valid


def boxes_from_mask(mask: np.ndarray, valid: np.ndarray) -> list[list[int]]:
    mask = (mask.astype(bool) & valid).astype(np.uint8)
    components, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    boxes = []
    for index in range(1, components):
        x, y, width, height, area = map(int, stats[index])
        if area >= 16 and width >= 4 and height >= 4:
            boxes.append([x, y, x + width, y + height])
    return sorted(boxes, key=lambda box: (box[1], box[0]))[:200]


def infer_new_mask(model, before: np.ndarray, after: np.ndarray, device: torch.device) -> np.ndarray:
    height, width = before.shape[:2]
    pad_h, pad_w = (-height) % 256, (-width) % 256
    before = np.pad(before, ((0, pad_h), (0, pad_w), (0, 0)), mode="reflect")
    after = np.pad(after, ((0, pad_h), (0, pad_w), (0, 0)), mode="reflect")
    mask = np.zeros(before.shape[:2], dtype=np.uint8)
    mean = torch.tensor([0.485, 0.456, 0.406], device=device)[:, None, None]
    std = torch.tensor([0.229, 0.224, 0.225], device=device)[:, None, None]
    def tensor(patch):
        return ((torch.from_numpy(patch.copy()).to(device).permute(2, 0, 1).float() / 255 - mean) / std)[None]
    with torch.inference_mode():
        for y in range(0, before.shape[0], 256):
            for x in range(0, before.shape[1], 256):
                logits = model(tensor(before[y:y+256, x:x+256]), tensor(after[y:y+256, x:x+256]))
                mask[y:y+256, x:x+256] = (torch.sigmoid(logits[0, 2]) >= 0.7).byte().cpu().numpy()
    return mask[:height, :width]


def main() -> None:
    before_path, after_path, overlay_path, checkpoint_path, source_path = map(Path, sys.argv[1:6])
    sys.path.insert(0, str(source_path))
    from config import MBCTDConfig
    from model import MBCTD

    before = load_rgb(before_path)
    after = load_rgb(after_path)
    aligned, valid = align(before, after)
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    # The complete checkpoint supplies backbone weights. Never fetch unrelated hub weights.
    with torch.serialization.safe_globals([MBCTDConfig]):
        checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    config = checkpoint.get("config", MBCTDConfig())
    config.pretrained = False
    config.device = device
    model = MBCTD(config)
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)
    model.to(device).eval()
    # Channel 2 = new. Replacement pixels are kept, demolition-only pixels are excluded.
    boxes = boxes_from_mask(infer_new_mask(model, before, aligned, device), valid)
    Image.fromarray(aligned).save(overlay_path.with_name("aligned-after.png"))
    canvas = Image.fromarray(aligned)
    painter = ImageDraw.Draw(canvas)
    for index, box in enumerate(boxes, start=1):
        painter.rectangle(box, outline=(255, 180, 0), width=3)
        painter.text((box[0] + 3, box[1] + 3), str(index), fill=(0, 0, 0), stroke_width=2, stroke_fill=(255, 180, 0))
    canvas.save(overlay_path)
    print(json.dumps({"model_version": "mbctd-579bd756-0.7", "boxes": boxes}))


if __name__ == "__main__":
    main()
