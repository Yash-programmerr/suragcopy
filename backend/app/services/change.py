"""Experimental spectral-change baseline; scores are not probabilities."""

import numpy as np
from rasterio.features import rasterize, shapes
from shapely.geometry import shape


def index(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    return np.divide(numerator, denominator, out=np.zeros_like(numerator, dtype=np.float32), where=np.abs(denominator) > 1e-6)


def spectral_indices(bands: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    red, green, nir, swir = (bands[key] for key in ("B04", "B03", "B08", "B11"))
    return (index(nir - red, nir + red), index(green - nir, green + nir), index(swir - nir, swir + nir))


def change_candidates(before: dict[str, np.ndarray], after: dict[str, np.ndarray], valid: np.ndarray, transform, threshold: float = 0.20, minimum_pixels: int = 9):
    before_indices, after_indices = spectral_indices(before), spectral_indices(after)
    score = np.maximum.reduce([np.abs(left - right) for left, right in zip(before_indices, after_indices)])
    score[~valid] = 0
    raw = (score >= threshold) & valid
    regions = []
    for geometry, value in shapes(raw.astype(np.uint8), mask=raw, transform=transform):
        if value != 1:
            continue
        region = shape(geometry)
        if region.area >= minimum_pixels * abs(transform.a * transform.e):
            region_mask = rasterize([(geometry, 1)], out_shape=score.shape, transform=transform, fill=0).astype(bool)
            regions.append((region, float(score[region_mask].mean())))
    clean_mask = rasterize([(region.__geo_interface__, 1) for region, _ in regions], out_shape=score.shape, transform=transform, fill=0, dtype="uint8") if regions else np.zeros(score.shape, dtype=np.uint8)
    return clean_mask, regions, score
