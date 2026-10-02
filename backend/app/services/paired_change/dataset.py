"""Strict labelled-data loader; no image difference is treated as ground truth."""

from __future__ import annotations

import csv
from pathlib import Path
import random

import numpy as np
from PIL import Image
import rasterio


def read_manifest(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in ("before_tensor_path", "after_tensor_path", "mask_path", "before_geotiff", "after_geotiff"):
            if row.get(key) and not Path(row[key]).is_absolute():
                row[key] = str((path.parent / row[key]).resolve())
    return rows


def labelled_rows(rows: list[dict]) -> list[dict]:
    marked = [row for row in rows if row.get("mask_path")]
    if not marked:
        raise ValueError(f"Verified binary ground-truth mask_path absent for all {len(rows)} tiles. Training is blocked.")
    missing = [row["tile_id"] for row in marked if not Path(row["mask_path"]).is_file()]
    if missing:
        raise ValueError(f"Ground-truth mask_path missing on disk for {len(missing)} labelled tiles; first: {missing[0]}")
    eligible = [row for row in marked if row.get("registration_status") == "pass" and str(row.get("label_verified", "false")).lower() == "true"]
    if not eligible:
        raise ValueError("No verified binary ground-truth labels on registration-passing tiles; set label_verified=true only after independent review")
    return eligible


def group_split(rows: list[dict], seed: int = 42) -> list[dict]:
    groups = sorted({row.get("source_aoi_id") or row["source_pair_id"] for row in rows})
    if len(groups) < 3:
        raise ValueError("At least three independent source AOIs are required for train/validation/test; neighbouring tiles cannot be randomly split")
    random.Random(seed).shuffle(groups)
    train_end = min(max(1, round(len(groups) * .7)), len(groups) - 2)
    val_end = min(max(train_end + 1, round(len(groups) * .85)), len(groups) - 1)
    split_map = {group: "train" if index < train_end else "validation" if index < val_end else "test"
                 for index, group in enumerate(groups)}
    return [dict(row, split=split_map[row.get("source_aoi_id") or row["source_pair_id"]]) for row in rows]


def load_item(row: dict, *, augment: bool = False, rng: random.Random | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    with np.load(row["before_tensor_path"]) as tensor:
        before = tensor["before"].copy().astype(np.float32)
        after = tensor["after"].copy().astype(np.float32)
        valid = tensor["valid"].copy().astype(bool)
    path = Path(row["mask_path"])
    if path.suffix.lower() in {".tif", ".tiff"}:
        with rasterio.open(path) as source:
            mask = source.read(1)
            if source.crs != rasterio.crs.CRS.from_string(row["crs"]) or not np.allclose(tuple(source.transform)[:6], __import__("json").loads(row["transform"]), atol=1e-6, rtol=0):
                raise ValueError(f"Mask geotransform or CRS mismatch: {path}")
    else:
        with Image.open(path) as image:
            mask = np.asarray(image.convert("L"))
    if mask.shape != valid.shape or not np.isin(mask, [0, 1]).all():
        raise ValueError(f"Ground-truth mask must be binary 0/1 and match tile size: {path}")
    mask = mask.astype(np.float32)
    if augment:
        rng = rng or random.Random()
        k = rng.randrange(4)
        before, after = np.rot90(before, k, axes=(-2, -1)), np.rot90(after, k, axes=(-2, -1))
        mask, valid = np.rot90(mask, k), np.rot90(valid, k)
        if rng.choice((False, True)):
            before, after = before[..., ::-1], after[..., ::-1]
            mask, valid = mask[..., ::-1], valid[..., ::-1]
        if rng.choice((False, True)):
            before, after = before[..., ::-1, :], after[..., ::-1, :]
            mask, valid = mask[..., ::-1, :], valid[..., ::-1, :]
    return tuple(np.ascontiguousarray(item) for item in (before, after, mask, valid))
