"""Frozen, seven-band city acquisitions assembled from checked Earth Engine windows."""
from pathlib import Path

import numpy as np
import rasterio
from rasterio.shutil import copy as raster_copy
from rasterio.transform import Affine
from rasterio.windows import Window

from app.services.dataset_utils import digest_file, write_json
from app.services.raster import ALL_BANDS

VERSION = "surag-city-cog-v1"
NODATA = -9999.0


def peak_bytes(grid, observation_count, window_size=256):
    """Worst case: incompressible final COGs, assembly, chunks and one export."""
    pixels = grid["width"] * grid["height"]
    scene = pixels * len(ALL_BANDS) * 4
    chunks = scene + (window_size * window_size * len(ALL_BANDS) * 4)
    return {"per_scene_uncompressed_bytes": scene,
            "all_scenes_bytes": scene * observation_count,
            "peak_bytes": scene * observation_count + scene + chunks + 256 * 256 * 28,
            "includes": ["all final COGs", "one working city raster", "one scene of chunks", "one tile export"]}


def verify_chunk(path, window, crs, checksum=None):
    path = Path(path)
    if not path.is_file() or (checksum and digest_file(path) != checksum):
        return False
    with rasterio.open(path) as src:
        if src.count != 7 or src.dtypes[0] != "float32" or src.width != window["width"] or src.height != window["height"]:
            return False
        if src.crs != rasterio.crs.CRS.from_string(crs) or not src.transform.almost_equals(Affine(*window["transform"])):
            return False
        scl = src.read(7, masked=True)
        values = scl.compressed()
        return bool(np.all((values == NODATA) | ((values >= 0) & (values <= 11) & (values == np.floor(values)))))


def assemble(grid, chunks, target, metadata):
    """Publish only after grid, bands and checksum pass. Caller commits before cleanup."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    working = target.with_name(target.stem + ".working.tif")
    pending = target.with_name(target.stem + ".pending.tif")
    profile = dict(driver="GTiff", width=grid["width"], height=grid["height"], count=7,
                   dtype="float32", crs=grid["crs"], transform=Affine(*grid["transform"]),
                   nodata=NODATA, tiled=True, blockxsize=256, blockysize=256,
                   compress="DEFLATE", BIGTIFF="IF_SAFER", SPARSE_OK=True)
    with rasterio.open(working, "w", **profile) as dst:
        dst.descriptions = ALL_BANDS
        dst.update_tags(dataset_id=metadata["dataset_id"], grid_id=grid["id"],
                        acquisition_key=metadata["acquisition_key"], preprocessing=VERSION,
                        reflectance_units="1", scl_native_resolution_m="20")
        for item in chunks:
            window = item["window"]
            if not verify_chunk(item["path"], window, grid["crs"], item["sha256"]):
                raise ValueError("Unverified acquisition window")
            with rasterio.open(item["path"]) as src:
                dst.write(src.read(), window=Window(window["col"], window["row"], window["width"], window["height"]))
    raster_copy(working, pending, driver="COG", compress="DEFLATE", blocksize=256,
                overview_resampling="nearest", BIGTIFF="IF_SAFER")
    with rasterio.open(pending) as src:
        if src.count != 7 or src.descriptions != ALL_BANDS or src.crs != rasterio.crs.CRS.from_string(grid["crs"]) or not src.transform.almost_equals(Affine(*grid["transform"])):
            raise ValueError("Assembled COG contract mismatch")
    checksum = digest_file(pending)
    pending.replace(target)
    working.unlink(missing_ok=True)
    sidecar = target.with_suffix(".json")
    payload = {**metadata, "schema_version": VERSION, "bands": list(ALL_BANDS), "grid": grid,
               "scl_native_resolution_m": 20, "reflectance_scale_applied": 0.0001,
               "sha256": checksum, "visualization": {"rgb": ["B04", "B03", "B02"], "range": [0.02, 0.30], "gamma": 2.2}}
    write_json(sidecar, payload)
    return {"path": target, "sha256": checksum, "sidecar": sidecar,
            "sidecar_sha256": digest_file(sidecar)}


def export_tile(parent, row, col, destination, metadata):
    """A real seven-band GeoTIFF and its exact lineage, created only on demand."""
    parent, destination = Path(parent), Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with rasterio.open(parent) as src:
        window = Window(col * 224, row * 224, min(256, src.width-col*224), min(256, src.height-row*224))
        if window.width <= 0 or window.height <= 0:
            raise ValueError("Tile lies outside parent COG")
        profile = src.profile.copy()
        profile.update(driver="GTiff", width=int(window.width), height=int(window.height),
                       transform=src.window_transform(window))
        output = destination / "tile.tif"
        with rasterio.open(output, "w", **profile) as dst:
            dst.write(src.read(window=window))
            dst.descriptions = src.descriptions
            dst.update_tags(**src.tags())
    payload = {**metadata, "parent_sha256": digest_file(parent), "tile_sha256": digest_file(output),
               "tile_row": row, "tile_col": col, "transform": list(profile["transform"])[:6]}
    write_json(destination / "metadata.json", payload)
    return output
