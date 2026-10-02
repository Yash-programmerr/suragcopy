"""Only this adapter imports Earth Engine. Local inference never needs credentials."""
import time
import random
from pathlib import Path
from datetime import datetime, timezone
from typing import Protocol
import httpx
import numpy as np
import rasterio
from rasterio.transform import Affine
from shapely.geometry import Polygon, shape, mapping

from app.core.config import get_settings
from app.core.storage import storage_root
from app.services.dataset_utils import COLLECTION, identity, write_json
from app.services.raster import project

GEE_BANDS = ["B2", "B3", "B4", "B8", "B11", "B12"]


def normalize_footprint(geometry):
    """Earth Engine metadata may encode an image footprint as a GeoJSON LinearRing."""
    kind = geometry.get("type")
    if kind == "LinearRing":
        return {"type": "Polygon", "coordinates": [geometry["coordinates"]]}
    if kind in {"Polygon", "MultiPolygon"}:
        return geometry
    raise ValueError(f"Unsupported Earth Engine footprint geometry: {kind}")


def quality_region(geometry, crs, window):
    """Limit a GEE aggregation to the exact requested ground window."""
    affine = Affine(*window["transform"])
    corners = [affine * point for point in ((0, 0), (window["width"], 0),
                                            (window["width"], window["height"]), (0, window["height"]))]
    footprint = project(Polygon(corners), crs, "EPSG:4326")
    return mapping(shape(geometry).intersection(footprint))


class WindowTooLarge(RuntimeError):
    """Retry the same work with smaller, grid-aligned windows."""


class ImageryProvider(Protocol):
    def inventory(self, geometry, interval): ...
    def download(self, asset_id, geometry, crs, window, destination): ...


class Geocoder:
    def resolve(self, city):
        import redis
        settings = get_settings()
        cache = storage_root() / "geocoder" / (identity([city.strip().casefold(), "in", "place-type-v2"]) + ".json")
        if cache.exists():
            import json
            return json.loads(cache.read_text(encoding="utf-8"))
        client = redis.Redis.from_url(settings.redis_url)
        with client.lock("surag:nominatim", timeout=45, blocking_timeout=45):
            previous = float(client.get("surag:nominatim:last") or 0)
            time.sleep(max(0, previous + 1.05 - time.time()))
            client.set("surag:nominatim:last", str(time.time()))
            response = httpx.get(settings.geocoder_url, params={"q": city, "format": "geojson", "countrycodes": "in", "polygon_geojson": 1, "addressdetails": 1, "limit": 5}, headers={"User-Agent": settings.geocoder_user_agent}, timeout=30)
            response.raise_for_status()
        payload = response.json()
        results = []
        from shapely.geometry import box, mapping
        for feature in payload.get("features", []):
            if feature.get("properties", {}).get("address", {}).get("country_code") != "in":
                continue
            polygon = feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}
            geometry = feature["geometry"] if polygon else mapping(box(*feature["bbox"]))
            results.append({"id": str(feature["properties"].get("place_id")), "name": feature["properties"]["display_name"], "geometry": geometry,
                            "aoi_source": "polygon" if polygon else "bounding_box", "country_code": "in", "query": city,
                            "feature_type": feature["properties"].get("addresstype") or feature["properties"].get("type") or "place",
                            "provider": "nominatim", "license": "ODbL; © OpenStreetMap contributors", "raw": feature})
        write_json(cache, results)
        return results


class GEEProvider:
    def __init__(self):
        settings = get_settings()
        if not settings.gee_enabled or not settings.gee_project:
            raise RuntimeError("GEE_SETUP_REQUIRED: set GEE_ENABLED=true and GEE_PROJECT, then mount authenticated Google credentials on the acquisition worker.")
        try:
            import ee
            import google.auth
            credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine", "https://www.googleapis.com/auth/cloud-platform"])
            ee.Initialize(credentials, project=settings.gee_project)
            ee.data.setDeadline(180000)
        except Exception as exc:
            raise RuntimeError("GEE_AUTH_REQUIRED: configure Application Default Credentials and Earth Engine access for GEE_PROJECT.") from exc
        self.ee = ee

    def inventory(self, geometry, interval):
        ee = self.ee
        collection = ee.ImageCollection(COLLECTION).filterBounds(ee.Geometry(geometry)).filterDate(interval["start_date"], interval["end_exclusive"]).sort("system:index")
        total = collection.size().getInfo()
        for offset in range(0, total, 100):
            for info in collection.toList(100, offset).getInfo():
                properties = info["properties"]
                info["id"] = info.get("id") or f"{COLLECTION}/{properties['system:index']}"
                # Some metadata snapshots expose the footprint only as a property.
                info["geometry"] = normalize_footprint(properties.get("system:footprint") or ee.Image(info["id"]).geometry().getInfo())
                timestamp = datetime.fromtimestamp(properties["system:time_start"] / 1000, timezone.utc).isoformat()
                yield {"asset_id": info["id"], "timestamp": timestamp,
                       "observation_key": properties.get("DATATAKE_IDENTIFIER") or f"{properties.get('SPACECRAFT_NAME')}:{timestamp}:{properties.get('SENSING_ORBIT_NUMBER')}",
                       "raw": info, "footprint": info["geometry"], "cloud_pct": properties.get("CLOUDY_PIXEL_PERCENTAGE")}

    def _acquisition_stack(self, asset_ids, geometry):
        """Clear pixels win in overlap; all bands come from the same granule."""
        ee = self.ee
        images = []
        for asset_id in sorted(asset_ids):
            source = ee.Image(asset_id)
            valid = source.select(GEE_BANDS).mask().reduce(ee.Reducer.min()).gt(0)
            scl = source.select("SCL")
            clear = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6))
            spectral = source.select(GEE_BANDS).multiply(.0001).resample("bilinear").toFloat()
            values = spectral.addBands(scl.toFloat()).updateMask(valid)
            images.append(values.addBands(clear.multiply(1000).add(1).rename("selection")))
        return ee.ImageCollection.fromImages(images).qualityMosaic("selection").select(GEE_BANDS + ["SCL"]).clip(ee.Geometry(geometry)).unmask(-9999, False)

    def acquisition_quality(self, asset_ids, geometry, crs, grid):
        ee = self.ee
        image = self._acquisition_stack(asset_ids, geometry)
        valid = image.select("SCL").gte(0)
        clear = valid.And(image.select("SCL").eq(4).Or(image.select("SCL").eq(5)).Or(image.select("SCL").eq(6)))
        request = valid.rename("valid").addBands(clear.rename("clear")).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=ee.Geometry(geometry), crs=crs,
            crsTransform=grid["transform"], maxPixels=4 * grid["width"] * grid["height"] + 2048)
        for attempt in range(3):
            try:
                result = request.getInfo()
                break
            except Exception as exc:
                if attempt == 2 or not any(word in str(exc).lower() for word in ("429", "503", "deadline", "timeout", "temporarily")):
                    raise RuntimeError("GEE acquisition quality request failed; retain inventory and resume later") from None
                time.sleep(min(30, 2**attempt + random.random()))
        return {"valid_fraction": float(result.get("valid") or 0), "clear_fraction": float(result.get("clear") or 0)}

    def download_acquisition(self, asset_ids, geometry, crs, window, destination):
        # Reuse the bounded, retrying transport by supplying a computed stack.
        self._download_stack(self._acquisition_stack(asset_ids, geometry), crs, window, destination)

    def download(self, asset_id, geometry, crs, window, destination):
        ee = self.ee
        source = ee.Image(asset_id)
        spectral = source.select(GEE_BANDS).multiply(.0001).resample("bilinear").toFloat()
        # SCL stays categorical; float storage here only makes the temporary transport stack homogeneous.
        stack = spectral.addBands(source.select("SCL").toFloat()).clip(ee.Geometry(geometry)).unmask(-9999, False)
        self._download_stack(stack, crs, window, destination)

    def _download_stack(self, stack, crs, window, destination):
        parameters = {"crs": crs, "crs_transform": window["transform"], "dimensions": [window["width"], window["height"]], "format": "GEO_TIFF"}
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(".part")
        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                # Request a fresh URL on each attempt, including expired download URLs.
                try:
                    url = stack.getDownloadURL(parameters)
                except Exception as exc:
                    message = str(exc).lower()
                    if any(word in message for word in ("memory limit", "request size", "too large", "pixel grid")):
                        raise WindowTooLarge("GEE window exceeds request or memory limit") from None
                    if any(word in message for word in ("429", "too many requests", "temporarily", "503", "502", "deadline", "timed out", "timeout")) and attempt < max_attempts - 1:
                        time.sleep(min(30, 2**attempt + random.random()))
                        continue
                    if any(word in message for word in ("deadline", "timed out", "timeout")):
                        raise RuntimeError("GEE download interrupted while creating URL") from None
                    raise RuntimeError("GEE request failed: verify project access and quota in Google Cloud") from None
                with httpx.stream("GET", url, timeout=httpx.Timeout(90, connect=20), follow_redirects=True) as response:
                    response.raise_for_status()
                    with partial.open("wb") as output:
                        for chunk in response.iter_bytes(1024 * 1024):
                            output.write(chunk)
                with rasterio.open(partial) as raster:
                    if raster.count != 7 or raster.width != window["width"] or raster.height != window["height"] or raster.crs != rasterio.crs.CRS.from_string(crs) or not raster.transform.almost_equals(Affine(*window["transform"]), precision=1e-7):
                        raise ValueError("GEE raster does not match requested band/grid contract")
                partial.replace(destination)
                return
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in {403, 429, 500, 502, 503, 504} or attempt == max_attempts - 1:
                    raise RuntimeError(f"GEE download failed (HTTP {exc.response.status_code}); no URL or credential persisted") from None
            except (httpx.TransportError, OSError):
                if attempt == max_attempts - 1:
                    raise RuntimeError("GEE download interrupted after three attempts") from None
            time.sleep(min(30, 2**attempt + random.random()))

    def quality(self, asset_id, geometry, crs, window):
        """Count clear and jointly valid pixels on the frozen city grid before egress."""
        ee = self.ee
        region = quality_region(geometry, crs, window)
        if shape(region).is_empty:
            return {"valid_fraction": 0.0, "clear_fraction": 0.0}
        source = ee.Image(asset_id)
        valid = source.select(GEE_BANDS).mask().reduce(ee.Reducer.min()).gt(0)
        scl = source.select("SCL")
        clear = valid.And(scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6)))
        metrics = valid.rename("valid").addBands(clear.rename("clear")).unmask(0)
        try:
            # The two-band reducer counts both valid and clear samples against maxPixels.
            limit = 4 * window["width"] * window["height"] + 2048
            result = metrics.reduceRegion(reducer=ee.Reducer.mean(), geometry=ee.Geometry(region), crs=crs,
                                          crsTransform=window["transform"], maxPixels=limit).getInfo()
        except Exception as exc:
            message = str(exc).lower()
            if any(word in message for word in ("memory limit", "too many pixels", "too large", "pixel grid")):
                raise WindowTooLarge("GEE quality window exceeds memory limit") from None
            raise RuntimeError("GEE quality request failed: verify project access and quota") from None
        return {"valid_fraction": float(result.get("valid") or 0), "clear_fraction": float(result.get("clear") or 0)}
