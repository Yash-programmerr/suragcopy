"""Stage real OpenStreetMap features for the offline Mumbai pilot map.

Run while online. The generated GeoJSON is bundled with the frontend and never
calls Overpass at runtime. Source: OpenStreetMap contributors, ODbL 1.0.
"""

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "public" / "basemap"
# The current pilot map viewport; all coordinates are WGS84.
BBOX = "18.8,72.55,19.35,73.25"
# Additional staged-scene neighborhoods (43QCA and 43QDU).
OTHER_BBOXES = ("18.44,73.77,18.64,73.97", "16.62,74.12,16.82,74.32")
ENDPOINT = "https://overpass-api.de/api/interpreter"
QUERIES = {
    "roads": f'''[out:json][timeout:180];way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"]({BBOX});out geom;''',
    "waterways": f'''[out:json][timeout:120];way["waterway"~"^(river|canal|stream)$"]({BBOX});out geom;''',
    "roads-other": '''[out:json][timeout:120];(''' + "".join(f'''way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"]({bbox});''' for bbox in OTHER_BBOXES) + ''');out geom;''',
    "waterways-other": '''[out:json][timeout:120];(''' + "".join(f'''way["waterway"~"^(river|canal|stream)$"]({bbox});''' for bbox in OTHER_BBOXES) + ''');out geom;''',
}


def fetch(query: str) -> dict:
    request = urllib.request.Request(
        ENDPOINT,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": "SURAG/0.1 (offline geodata staging)"},
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        return json.load(response)


def rounded_line(element: dict) -> list[list[float]]:
    return [[round(point["lon"], 5), round(point["lat"], 5)] for point in element.get("geometry", [])]


def features(name: str, elements: list[dict]) -> list[dict]:
    output = []
    for element in elements:
        tags = element.get("tags", {})
        if name == "places":
            geometry = {"type": "Point", "coordinates": [round(element["lon"], 5), round(element["lat"], 5)]}
        else:
            coordinates = rounded_line(element)
            if len(coordinates) < 2:
                continue
            is_polygon = name == "water_areas" and len(coordinates) >= 4 and coordinates[0] == coordinates[-1]
            geometry = {"type": "Polygon", "coordinates": [coordinates]} if is_polygon else {"type": "LineString", "coordinates": coordinates}
        output.append({
            "type": "Feature",
            "id": f"{element['type']}/{element['id']}",
            "properties": {"class": tags.get("highway") or tags.get("waterway") or tags.get("natural") or tags.get("place"), "name": tags.get("name")},
            "geometry": geometry,
        })
    return output


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, query in QUERIES.items():
        target = ROOT / f"osm-{name}.geojson"
        if target.exists():
            print(f"{name}: using existing {target.stat().st_size:,}-byte file", flush=True)
            continue
        data = fetch(query)
        rows = features(name.split("-")[0], data["elements"])
        target.write_text(json.dumps({"type": "FeatureCollection", "features": rows}, separators=(",", ":")), encoding="utf-8")
        print(f"{name}: {len(rows)} features, {target.stat().st_size:,} bytes", flush=True)
    (ROOT / "osm-source.json").write_text(json.dumps({
        "source": "© OpenStreetMap contributors",
        "license": "Open Database License 1.0",
        "source_url": "https://www.openstreetmap.org/copyright",
        "query_endpoint": ENDPOINT,
        "bboxes_south_west_north_east": [BBOX, *OTHER_BBOXES],
        "prepared_at": datetime.now(timezone.utc).isoformat(),
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
