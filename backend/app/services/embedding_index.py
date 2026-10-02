"""Incremental, quality-filtered embeddings for local Sentinel-2 RGB tiles."""

from math import ceil

from geoalchemy2.shape import from_shape
import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window, bounds as window_bounds
from rasterio.warp import transform_bounds
from shapely.geometry import box
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Scene, SceneAsset, SceneEmbedding
from app.core.storage import resolve_storage_path
from app.services.semantic import get_encoder

TILE_SIZE = 224
VALID_SCL = (4, 5, 6)


def index_scene(session: Session, scene_id: str, encoder=None) -> int:
    scene = session.get(Scene, scene_id)
    if not scene or scene.state != "ready":
        raise ValueError("A ready scene is required for embedding indexing")
    encoder = encoder or get_encoder()
    assets = {asset.band: asset for asset in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id))}
    if not {"B02", "B03", "B04", "SCL"}.issubset(assets):
        raise ValueError("RGB and SCL assets are required")
    indexed = 0
    with rasterio.open(resolve_storage_path(assets["B04"].storage_path)) as red, \
         rasterio.open(resolve_storage_path(assets["B03"].storage_path)) as green, \
         rasterio.open(resolve_storage_path(assets["B02"].storage_path)) as blue, \
         rasterio.open(resolve_storage_path(assets["SCL"].storage_path)) as scl:
        for band in (green, blue):
            if band.crs != red.crs or band.transform != red.transform or band.width != red.width or band.height != red.height:
                raise ValueError("RGB band grids do not match")
        with WarpedVRT(scl, crs=red.crs, transform=red.transform, width=red.width, height=red.height, resampling=Resampling.nearest) as quality:
            for row in range(ceil(red.height / TILE_SIZE)):
                for col in range(ceil(red.width / TILE_SIZE)):
                    existing = session.scalar(select(SceneEmbedding).where(
                        SceneEmbedding.scene_id == scene_id,
                        SceneEmbedding.model_version == encoder.model_version,
                        SceneEmbedding.tile_row == row,
                        SceneEmbedding.tile_col == col,
                    ))
                    if existing:
                        continue
                    width = min(TILE_SIZE, red.width - col * TILE_SIZE)
                    height = min(TILE_SIZE, red.height - row * TILE_SIZE)
                    window = Window(col * TILE_SIZE, row * TILE_SIZE, width, height)
                    channels = [source.read(1, window=window) for source in (red, green, blue)]
                    valid = np.isin(quality.read(1, window=window), VALID_SCL)
                    valid &= np.logical_and.reduce([channel > 0 for channel in channels])
                    fraction = float(valid.mean())
                    if fraction < 0.8:
                        continue
                    rgb = np.stack(channels, axis=-1).astype("float32")
                    rgb = np.clip(rgb / 3000.0 * 255.0, 0, 255).astype("uint8")
                    rgb[~valid] = 0
                    image = Image.fromarray(rgb, mode="RGB")
                    embedding = encoder.encode_image(image)
                    if embedding.shape != (512,) or not np.all(np.isfinite(embedding)):
                        raise ValueError("Encoder must return a finite 512-dimensional vector")
                    bounds = transform_bounds(red.crs, "EPSG:4326", *window_bounds(window, red.transform), densify_pts=21)
                    session.add(SceneEmbedding(
                        scene_id=scene_id,
                        model_version=encoder.model_version,
                        tile_row=row,
                        tile_col=col,
                        footprint=from_shape(box(*bounds), srid=4326),
                        quality_fraction=fraction,
                        embedding=embedding,
                    ))
                    indexed += 1
            session.commit()
    return indexed
