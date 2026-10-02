"""Prepare a small, offline Natural Earth basemap for the Maharashtra pilot."""

import json
import urllib.request
from pathlib import Path

from shapely.geometry import box, mapping, shape


ROOT = Path(__file__).resolve().parents[1] / "public" / "basemap"
BOUNDS = box(72.2, 16.2, 75.0, 20.0)
BASE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
DATASETS = {
    "land": "ne_10m_land.geojson",
}


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, filename in DATASETS.items():
        with urllib.request.urlopen(BASE + filename, timeout=60) as response:
            source = json.load(response)
        features = []
        for item in source["features"]:
            if item["geometry"] is None:
                continue
            geometry = shape(item["geometry"])
            if not geometry.intersects(BOUNDS):
                continue
            clipped = geometry.intersection(BOUNDS).simplify(0.00015, preserve_topology=True)
            if clipped.is_empty:
                continue
            features.append({"type": "Feature", "properties": {}, "geometry": mapping(clipped)})
        target = ROOT / f"{name}.geojson"
        target.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")), encoding="utf-8")
        print(f"{target.name}: {len(features)} features, {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
