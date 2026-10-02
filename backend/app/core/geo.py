"""Validate AOI GeoJSON against the bounded Maharashtra pilot."""

from geoalchemy2.shape import from_shape
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.ops import transform

from app.core.errors import ValidationAppError

PILOT_BOUNDS = (72.55, 18.8, 73.25, 19.35)
_TO_METERS = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def validate_aoi(geometry: dict):
    try:
        region = shape(geometry)
    except (ValueError, TypeError, KeyError) as exc:
        raise ValidationAppError("AOI must be valid GeoJSON polygon geometry.") from exc
    if not isinstance(region, (Polygon, MultiPolygon)) or region.is_empty or not region.is_valid:
        raise ValidationAppError("AOI must be a nonempty, valid Polygon or MultiPolygon.")
    min_x, min_y, max_x, max_y = region.bounds
    west, south, east, north = PILOT_BOUNDS
    if min_x < west or max_x > east or min_y < south or max_y > north:
        raise ValidationAppError("AOI is outside the current Maharashtra pilot region.")
    projected = transform(_TO_METERS, region)
    area_km2 = projected.area / 1_000_000
    if not 0 < area_km2 <= 100:
        raise ValidationAppError("AOI area must be greater than zero and at most 100 km².")
    x0, y0, x1, y1 = projected.bounds
    if (x1 - x0) * (y1 - y0) > 200_000_000:
        raise ValidationAppError("AOI bounding box is too large for local processing.")
    if isinstance(region, Polygon):
        region = MultiPolygon([region])
    return from_shape(region, srid=4326), float(area_km2), mapping(region)
