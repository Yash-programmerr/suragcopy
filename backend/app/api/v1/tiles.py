"""Local RGB Sentinel-2 XYZ tiles for Leaflet and evidence previews."""

from io import BytesIO
from math import pi

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from geoalchemy2.shape import to_shape
import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _aoi, _project
from app.core.database import get_sync_db_session
from app.core.storage import resolve_storage_path
from app.core.errors import NotFoundError, ValidationAppError
from app.models import Scene, SceneAsset, User

router = APIRouter(tags=["imagery"])
MERCATOR_EDGE = 20_037_508.342789244


def _render(scene: Scene, session: Session, width: int, height: int, transform, crs: str):
    assets = {a.band: a for a in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene.id, SceneAsset.band.in_(["B04", "B03", "B02"]))).all()}
    if set(assets) != {"B04", "B03", "B02"}:
        raise NotFoundError("Scene RGB bands are not available.")
    rgb = np.zeros((height, width, 4), dtype=np.uint8)
    valid = np.ones((height, width), dtype=bool)
    for channel, band in enumerate(("B04", "B03", "B02")):
        raw = np.full((height, width), np.nan, dtype=np.float32)
        with rasterio.open(resolve_storage_path(assets[band].storage_path)) as source:
            scale = source.scales[0] if source.scales and source.scales[0] != 1 else (1 if np.issubdtype(np.dtype(source.dtypes[0]), np.floating) else 0.0001)
            reproject(rasterio.band(source, 1), raw, src_transform=source.transform, src_crs=source.crs, src_nodata=source.nodata if source.nodata is not None else 0, dst_transform=transform, dst_crs=crs, dst_nodata=np.nan, resampling=Resampling.bilinear)
        valid &= np.isfinite(raw)
        stretched = np.clip((np.nan_to_num(raw) * scale - 0.02) / 0.28, 0, 1) ** (1 / 2.2)
        rgb[:, :, channel] = np.round(stretched * 255).astype(np.uint8)
    rgb[:, :, 3] = valid.astype(np.uint8) * 255
    output = BytesIO()
    Image.fromarray(rgb, "RGBA").save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/scenes/{scene_id}/tiles/{z}/{x}/{y}.png")
def scene_tile(scene_id: str, z: int, x: int, y: int, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    scene = session.get(Scene, scene_id)
    if not scene or scene.state != "ready":
        raise NotFoundError("Scene not found.")
    if not (0 <= z <= 18 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValidationAppError("Invalid tile coordinates.")
    size = 2 * MERCATOR_EDGE / 2 ** z
    left, top = -MERCATOR_EDGE + x * size, MERCATOR_EDGE - y * size
    return _render(scene, session, 256, 256, from_bounds(left, top - size, left + size, top, 256, 256), "EPSG:3857")


@router.get("/scenes/{scene_id}/preview.png")
def scene_preview(scene_id: str, project_id: str, aoi_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    scene = session.get(Scene, scene_id)
    if not scene or scene.state != "ready":
        raise NotFoundError("Scene not found.")
    _project(session, project_id, user)
    aoi = _aoi(session, aoi_id, project_id)
    bounds = transform_bounds("EPSG:4326", "EPSG:32643", *to_shape(aoi.geometry).bounds)
    left, bottom, right, top = bounds
    padding = max(right - left, top - bottom) * 0.05
    return _render(scene, session, 512, 512, from_bounds(left - padding, bottom - padding, right + padding, top + padding, 512, 512), "EPSG:32643")
