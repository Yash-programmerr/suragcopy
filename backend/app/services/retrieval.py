"""PostGIS plus pgvector hybrid tile retrieval."""

from datetime import datetime

from geoalchemy2.shape import to_shape
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AreaOfInterest, Scene, SceneEmbedding


def search_tiles(
    session: Session,
    *,
    aoi: AreaOfInterest,
    vector: np.ndarray,
    model_version: str,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    minimum_quality: float = 0.8,
    limit: int = 50,
) -> list[dict]:
    if vector.shape != (512,) or not np.all(np.isfinite(vector)):
        raise ValueError("Search needs a finite 512-dimensional text embedding")
    if not (0 <= minimum_quality <= 1) or not (1 <= limit <= 500):
        raise ValueError("Invalid search quality or limit")
    distance = SceneEmbedding.embedding.cosine_distance(vector)
    query = (
        select(SceneEmbedding, Scene, distance.label("distance"))
        .join(Scene, Scene.id == SceneEmbedding.scene_id)
        .where(
            SceneEmbedding.model_version == model_version,
            SceneEmbedding.quality_fraction >= minimum_quality,
            Scene.state == "ready",
            func.ST_Intersects(SceneEmbedding.footprint, aoi.geometry),
        )
    )
    if start_time:
        query = query.where(Scene.acquisition_time >= start_time)
    if end_time:
        query = query.where(Scene.acquisition_time <= end_time)
    query = query.order_by(distance.asc()).limit(limit)
    return [
        {
            "embedding_id": tile.id,
            "scene_id": scene.id,
            "source_id": scene.source_id,
            "acquisition_time": scene.acquisition_time,
            "footprint": to_shape(tile.footprint).__geo_interface__,
            "tile_row": tile.tile_row,
            "tile_col": tile.tile_col,
            "quality_fraction": tile.quality_fraction,
            "similarity": 1.0 - float(dist),
            "model_version": tile.model_version,
            "experimental": True,
        }
        for tile, scene, dist in session.execute(query).all()
    ]
