"""Pure dataset contracts shared by acquisition, bundles and tests."""
import calendar
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import shutil
from zoneinfo import ZoneInfo

import numpy as np
from rasterio.transform import Affine
from rasterio.features import rasterize
from shapely.geometry import box, shape, mapping

from app.core.config import get_settings
from app.services.raster import project

COLLECTION = "COPERNICUS/S2_SR_HARMONIZED"
PREPROCESSING = {"version": "surag-s2-v2", "collection": COLLECTION, "clear_scl": [4, 5, 6],
                 "resolution_m": 10, "spectral_resampling": "bilinear", "categorical_resampling": "nearest",
                 "reflectance_scale": 1, "download_clear_min": .8, "pair_clear_min": .9,
                 "patch_size": 256, "patch_stride": 224, "cloud_dilation_m": 0}


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def identity(value):
    return sha256(canonical_bytes(value)).hexdigest()


def digest_file(path):
    value = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_bytes(canonical_bytes(value))
    temporary.replace(path)


def dates(start=None, end=None):
    end = date.fromisoformat(end) if isinstance(end, str) else end
    start = date.fromisoformat(start) if isinstance(start, str) else start
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    end = end or today
    start = start or end.replace(year=end.year - 5, day=min(end.day, calendar.monthrange(end.year - 5, end.month)[1]))
    if start > end or end > today or start < date(2017, 3, 28):
        raise ValueError("Use an ordered date range within Sentinel-2 L2A availability and no future end date")
    return {"start_date": start.isoformat(), "end_date": end.isoformat(), "end_exclusive": (end + timedelta(days=1)).isoformat()}


def valid_city(geometry):
    region = shape(geometry)
    if region.geom_type not in {"Polygon", "MultiPolygon"} or region.is_empty or not region.is_valid:
        raise ValueError("City boundary must be a valid Polygon or MultiPolygon")
    w, s, e, n = region.bounds
    if not (67 <= w < e <= 98 and 6 <= s < n <= 38):
        raise ValueError("Only India city extents are supported")
    return region


def windows(grid, geometry, size=512):
    region = project(shape(geometry), "EPSG:4326", grid["crs"])
    base = Affine(*grid["transform"])
    for row in range(0, grid["height"], size):
        for col in range(0, grid["width"], size):
            width, height = min(size, grid["width"] - col), min(size, grid["height"] - row)
            affine = base * Affine.translation(col, row)
            footprint = box(affine.c, affine.f - height * 10, affine.c + width * 10, affine.f)
            if not footprint.intersects(region):
                continue
            inside = rasterize([(region, 1)], out_shape=(height, width), transform=affine, fill=0).astype(bool)
            if inside.any():
                yield {"row": row, "col": col, "width": width, "height": height, "transform": list(affine)[:6]}, inside


def ensure_space(folder, required=0):
    settings = get_settings()
    usage = shutil.disk_usage(folder)
    reserve = max(settings.storage_reserve_gib * 1024**3, settings.storage_reserve_fraction * usage.total)
    if usage.free - required < reserve:
        raise LowDiskSpace("Insufficient storage reserve. Free space or move STORAGE_ROOT, then resume.")


class LowDiskSpace(RuntimeError):
    pass


def spatial_split(geometry):
    """Global equal-angle blocks: same geography is stable across overlapping city datasets.

    All corners must lie within a block interior (320 m geographic safety margin).
    Exact cross-split geometry checks at reference publication remain authoritative.
    """
    w, s, e, n = geometry.bounds
    size = .1
    block = (int(np.floor(w / size)), int(np.floor(s / size)))
    east_block, north_block = (int(np.floor(e / size)), int(np.floor(n / size)))
    if block != (east_block, north_block):
        return "excluded", f"{block[0]}:{block[1]}"
    # 0.004 degrees exceeds 320m within the supported latitude extent in N-S;
    # use 0.006 longitude to also cover E-W at India's northern latitudes.
    if w - block[0] * size < .006 or (block[0] + 1) * size - e < .006 or s - block[1] * size < .004 or (block[1] + 1) * size - n < .004:
        return "excluded", f"{block[0]}:{block[1]}"
    value = int(identity(["split-v1", *block])[:8], 16) % 100
    return ("train" if value < 70 else "calibration" if value < 85 else "holdout"), f"{block[0]}:{block[1]}"


def pair_candidates(rows, limit=24):
    """Bounded candidate generation: select nearest seasonal/temporal targets by bisect."""
    from bisect import bisect_left
    rows = sorted(rows, key=lambda x: (x["timestamp"], x["id"]))
    stamps = [datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")) for r in rows]
    candidates = {}
    for i, before in enumerate(rows):
        for days in (90, 180, 365, 730):
            pos = bisect_left(stamps, stamps[i] + timedelta(days=days))
            for j in (pos - 1, pos):
                if j <= i or j >= len(rows):
                    continue
                delta = (stamps[j] - stamps[i]).days
                if not 60 <= delta <= 730:
                    continue
                season = abs(stamps[j].timetuple().tm_yday - stamps[i].timetuple().tm_yday)
                season = min(season, 366 - season)
                score = (season > 45, -min(before["clear_fraction"], rows[j]["clear_fraction"]), abs(delta - days), before["id"], rows[j]["id"])
                candidates[(i, j)] = (score, before, rows[j], delta)
    return [(a, b, delta) for _, a, b, delta in sorted(candidates.values(), key=lambda r: r[0])[:limit]]
