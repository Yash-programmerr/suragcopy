"""Provider-neutral, windowed physical-reflectance reader (contract v2)."""
from math import ceil, floor
import hashlib
import json

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine, from_origin
from rasterio.warp import reproject
from pyproj import Transformer
from shapely.ops import transform as shape_transform
from sqlalchemy import select

from app.core.storage import resolve_storage_path
from app.models import Scene, SceneAsset

BANDS = ("B02", "B03", "B04", "B08", "B11", "B12")
ALL_BANDS = (*BANDS, "SCL")
VALID_SCL = (4, 5, 6)


def local_crs(geometry):
    point = geometry.centroid
    return f"EPSG:{32600 + min(60, max(1, int((point.x + 180) // 6) + 1))}"


def project(geometry, source, destination):
    return shape_transform(Transformer.from_crs(source, destination, always_xy=True).transform, geometry)


def grid_spec(geometry, crs=None):
    crs = crs or local_crs(geometry)
    left, bottom, right, top = project(geometry, "EPSG:4326", crs).bounds
    left, top = floor(left / 10) * 10, ceil(top / 10) * 10
    result = {"crs": crs, "transform": [10, 0, left, 0, -10, top],
              "width": ceil((right - left) / 10), "height": ceil((top - bottom) / 10), "resolution_m": 10}
    result["id"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:24]
    return result


def analysis_grid(geometry, crs=None):
    spec = grid_spec(geometry, crs)
    if spec["width"] * spec["height"] > 2_000_000:
        raise ValueError("AOI processing grid exceeds 2 million cells; use city analysis batches")
    affine = Affine(*spec["transform"])
    dimensions = (spec["height"], spec["width"])
    inside = rasterize([(project(geometry, "EPSG:4326", spec["crs"]), 1)], out_shape=dimensions, transform=affine, fill=0).astype(bool)
    return affine, dimensions, inside


def reflectance_scale(source):
    scale = source.scales[0]
    return scale if scale != 1 else (1.0 if np.issubdtype(np.dtype(source.dtypes[0]), np.floating) else 0.0001)


def physical_values(source, values):
    return values.astype(np.float32) * reflectance_scale(source) + source.offsets[0]


def rgb_image(bands, view="rgb"):
    channels = ("B08", "B04", "B03") if view == "false_color" else ("B04", "B03", "B02")
    rgb = np.stack([bands[b] for b in channels], axis=-1)
    valid = np.all(np.isfinite(rgb), axis=-1)
    stretched = np.clip((np.nan_to_num(rgb) - 0.02) / (0.48 if view == "false_color" else 0.28), 0, 1) ** (1 / 2.2)
    return np.dstack((np.round(stretched * 255).astype("uint8"), valid.astype("uint8") * 255))


def clear_pixels(bands):
    return np.isin(bands["SCL"], VALID_SCL) & np.logical_and.reduce([np.isfinite(bands[b]) for b in BANDS])


def scene_checksums(session, scene_id):
    scene = session.get(Scene, scene_id)
    if scene is None:
        raise ValueError("Scene not found")
    members = scene.manifest.get("members")
    if members:
        return {f"{member}/{band}": digest for member in members for band, digest in scene_checksums(session, member).items()}
    if scene.manifest.get("multiband_cog"):
        return {"multiband_cog": scene.manifest["multiband_cog"]["sha256"]}
    assets = session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()
    if not set(ALL_BANDS).issubset({a.band for a in assets}):
        raise ValueError("Scene is missing required Sentinel-2 bands")
    return {a.band: a.checksum_sha256 for a in assets}


def read_scene(session, scene_id, transform, out_shape, crs="EPSG:32643", _depth=0):
    if _depth > 1:
        raise ValueError("Nested observation groups are not supported")
    scene = session.get(Scene, scene_id)
    if scene is None:
        raise ValueError("Scene not found")
    result = {b: np.zeros(out_shape, dtype="uint8") if b == "SCL" else np.full(out_shape, np.nan, dtype="float32") for b in ALL_BANDS}
    if scene.manifest.get("members"):
        occupied = np.zeros(out_shape, dtype=bool)
        for member in scene.manifest["members"]:
            values = read_scene(session, member, transform, out_shape, crs, _depth + 1)
            # Clear pixels win over cloudy overlap; ties preserve immutable source order.
            available = np.logical_and.reduce([np.isfinite(values[b]) for b in BANDS])
            choose = available & (~occupied | (clear_pixels(values) & ~clear_pixels(result)))
            for band in ALL_BANDS:
                result[band][choose] = values[band][choose]
            occupied |= available
        return result
    if scene.manifest.get("multiband_cog"):
        asset = scene.manifest["multiband_cog"]
        with rasterio.open(resolve_storage_path(asset["path"])) as source:
            if source.count != 7 or source.descriptions != ALL_BANDS:
                raise ValueError("Invalid city COG band order")
            for index, band in enumerate(ALL_BANDS, 1):
                reproject(rasterio.band(source, index), result[band], src_transform=source.transform,
                          src_crs=source.crs, src_nodata=source.nodata, dst_transform=transform,
                          dst_crs=crs, dst_nodata=0 if band == "SCL" else np.nan,
                          resampling=Resampling.nearest if band == "SCL" else Resampling.bilinear)
                if band != "SCL":
                    result[band] = physical_values(source, result[band])
        return result
    assets = {a.band: a for a in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()}
    if not set(ALL_BANDS).issubset(assets):
        raise ValueError("Scene is missing required Sentinel-2 bands")
    for band in ALL_BANDS:
        with rasterio.open(resolve_storage_path(assets[band].storage_path)) as source:
            reproject(rasterio.band(source, 1), result[band], src_transform=source.transform, src_crs=source.crs,
                      src_nodata=source.nodata, dst_transform=transform, dst_crs=crs,
                      dst_nodata=0 if band == "SCL" else np.nan,
                      resampling=Resampling.nearest if band == "SCL" else Resampling.bilinear)
            if band != "SCL":
                result[band] = physical_values(source, result[band])
    return result
