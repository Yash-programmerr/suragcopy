"""Online preparation step: stage AOI-sized Sentinel-2 L2A bands for offline use.

Example: python scripts/stage_sentinel2.py --year 2024 --bbox 73.105 19.05 73.14 19.09
Runs before offline evaluation; no application runtime uses an external API.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import Request, urlopen

import rasterio
from rasterio.windows import from_bounds, Window
from rasterio.warp import transform_bounds

from app.core.storage import storage_root

BANDS = {"B02": "blue", "B03": "green", "B04": "red", "B08": "nir", "B11": "swir16", "B12": "swir22", "SCL": "scl"}
SEARCH_URL = "https://earth-search.aws.element84.com/v1/search"


def pick_scene(year: int, bbox: list[float]):
    request = Request(SEARCH_URL, data=json.dumps({"collections": ["sentinel-2-l2a"], "bbox": bbox, "datetime": f"{year}-01-01T00:00:00Z/{year}-03-31T23:59:59Z", "limit": 100}).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        items = json.load(response)["features"]
    west, south, east, north = bbox
    eligible = [item for item in items if item["properties"].get("proj:epsg") == 32643 and item["bbox"][0] <= west and item["bbox"][1] <= south and item["bbox"][2] >= east and item["bbox"][3] >= north and all(name in item["assets"] for name in BANDS.values())]
    if not eligible:
        raise RuntimeError(f"No complete EPSG:32643 scene covers the AOI in early {year}")
    return min(eligible, key=lambda item: item["properties"].get("eo:cloud_cover", 100))


def stage(year: int, bbox: list[float]):
    item = pick_scene(year, bbox)
    directory = storage_root() / "inbox" / item["id"]
    directory.mkdir(parents=True, exist_ok=True)
    relative_assets = {}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif", GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="1"):
        for band, asset_name in BANDS.items():
            destination = directory / f"{band}.tif"
            relative_assets[band] = f"{item['id']}/{band}.tif"
            if destination.is_file():
                continue
            source_url = item["assets"][asset_name]["href"]
            print(f"Staging {band} from {item['id']}", flush=True)
            with rasterio.open(source_url) as source:
                x0, y0, x1, y1 = transform_bounds("EPSG:4326", source.crs, *bbox, densify_pts=21)
                window = from_bounds(x0, y0, x1, y1, source.transform).round_offsets().round_lengths()
                window = window.intersection(Window(0, 0, source.width, source.height))
                if window.width <= 0 or window.height <= 0:
                    raise RuntimeError(f"{band}: selected scene does not cover requested bounds")
                profile = source.profile.copy()
                profile.update(driver="GTiff", width=int(window.width), height=int(window.height), transform=source.window_transform(window), count=1, compress="deflate", tiled=True)
                temporary = destination.with_suffix(".partial.tif")
                with rasterio.open(temporary, "w", **profile) as output:
                    output.write(source.read(1, window=window), 1)
                temporary.replace(destination)
    item_bytes = json.dumps(item, sort_keys=True, separators=(",", ":")).encode()
    source_link = next((link["href"] for link in item.get("links", []) if link.get("rel") == "self" and link.get("href")), SEARCH_URL)
    manifest = {"source_id": item["id"], "acquisition_time": item["properties"]["datetime"], "assets": relative_assets, "source": source_link, "license": item.get("properties", {}).get("license") or "unspecified; verify source STAC collection terms", "stac_item_sha256": sha256(item_bytes).hexdigest()}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (directory / "stac_item.json").write_text(json.dumps(item, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--bbox", type=float, nargs=4, default=[73.105, 19.05, 73.14, 19.09])
    args = parser.parse_args()
    stage(args.year, args.bbox)
