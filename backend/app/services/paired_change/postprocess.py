"""Morphology and ranked geospatial candidate export from validated inference."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from pyproj import CRS, Transformer
import rasterio
from rasterio.features import rasterize, shapes
from scipy import ndimage
from shapely import make_valid
from shapely.geometry import shape, mapping, Polygon, MultiPolygon, GeometryCollection
from shapely.ops import transform

from .dataset import read_manifest


def polygons_only(geometry):
    fixed = make_valid(geometry)
    if isinstance(fixed, Polygon):
        return [fixed] if not fixed.is_empty else []
    if isinstance(fixed, (MultiPolygon, GeometryCollection)):
        return [polygon for part in fixed.geoms for polygon in polygons_only(part)]
    return []


def candidates(manifest: Path, inference_dir: Path, output: Path, *, minimum_area_m2: float = 900,
               opening: bool = False, closing: bool = False) -> dict:
    if minimum_area_m2 < 0:
        raise ValueError("minimum_area_m2 must be nonnegative")
    info = json.loads((inference_dir / "inference.json").read_text(encoding="utf-8"))
    rows = {row["tile_id"]: row for row in read_manifest(manifest)}
    found = []
    for item in info["outputs"]:
        row = rows[item["tile_id"]]
        with rasterio.open(item["mask_tif"]) as raster:
            mask = raster.read(1).astype(bool)
            valid = raster.dataset_mask() > 0
            source_crs, affine = raster.crs, raster.transform
        with rasterio.open(item["probability_tif"]) as raster:
            score = raster.read(1)
        mask &= valid
        if opening:
            mask = ndimage.binary_opening(mask) & valid
        if closing:
            mask = ndimage.binary_closing(mask) & valid
        labels, count = ndimage.label(mask)
        sizes = np.bincount(labels.ravel())
        sizes[0] = 0
        mask = (sizes[labels] > 0) & valid
        metric_crs = source_crs if CRS.from_user_input(source_crs).is_projected and CRS.from_user_input(source_crs).axis_info[0].unit_name.lower() in ("metre", "meter") else CRS.from_epsg(6933)
        to_metric = Transformer.from_crs(source_crs, metric_crs, always_xy=True).transform
        to_wgs84 = Transformer.from_crs(source_crs, 4326, always_xy=True).transform
        for raw_geometry, value in shapes(mask.astype(np.uint8), mask=mask, transform=affine):
            if value != 1:
                continue
            for polygon in polygons_only(shape(raw_geometry)):
                area = float(transform(to_metric, polygon).area)
                if area < minimum_area_m2:
                    continue
                pixels = rasterize([(mapping(polygon), 1)], out_shape=mask.shape, transform=affine, fill=0).astype(bool) & mask
                if not pixels.any():
                    continue
                geog = transform(to_wgs84, polygon)
                center = geog.centroid
                found.append({"source_pair_id": row["source_pair_id"], "tile_id": row["tile_id"],
                              "before_year": row.get("before_year", ""), "after_year": row.get("after_year", ""),
                              "model_score_mean": float(score[pixels].mean()), "model_score_max": float(score[pixels].max()),
                              "area_m2": area, "centroid_longitude": center.x, "centroid_latitude": center.y,
                              "bbox": list(geog.bounds), "source_imagery": [row["before_geotiff"], row["after_geotiff"]],
                              "model_id": info["model_id"], "threshold": info["threshold"], "geometry": mapping(geog)})
    found.sort(key=lambda item: (-item["model_score_mean"], -item["area_m2"]))
    for index, item in enumerate(found, 1):
        item["rank"] = index
        item["candidate_id"] = f"paired-{index:06d}"
    output.mkdir(parents=True, exist_ok=True)
    features = [{"type": "Feature", "geometry": item["geometry"], "properties": {key: value for key, value in item.items() if key != "geometry"}} for item in found]
    geojson = {"type": "FeatureCollection", "features": features}
    (output / "candidates.geojson").write_text(json.dumps(geojson, indent=2) + "\n", encoding="utf-8")
    columns = ["candidate_id", "rank", "source_pair_id", "tile_id", "model_score_mean", "model_score_max", "area_m2", "centroid_longitude", "centroid_latitude", "bbox", "model_id", "threshold"]
    with (output / "candidates.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: item[key] for key in columns} for item in found)
    return {"candidate_count": len(found), "geojson": str(output / "candidates.geojson"), "csv": str(output / "candidates.csv")}
