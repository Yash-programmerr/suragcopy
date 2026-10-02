"""Idempotent catalog ingestion and durable job dispatch."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256

import rasterio
from celery.utils.log import get_task_logger
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.core.config import get_settings
from app.core.storage import staged_asset, storage_root
from app.models import Job, Scene, SceneAsset
from app.workers.celery_app import celery_app

logger = get_task_logger(__name__)


def dispatch(job_id: str, kind: str) -> None:
    celery_app.send_task(f"surag.{kind}", args=[job_id], task_id=job_id, queue="ml" if kind in {"embed", "search", "analyze_ml", "highres_detect", "paired_change_infer"} else "cpu")


@celery_app.task(name="surag.dispatch_pending")
def dispatch_pending():
    """Retry dispatch of committed jobs; reclaim workers that disappeared."""
    with get_sync_session_factory()() as session:
        stale = datetime.now(timezone.utc) - timedelta(minutes=10)
        for job in session.scalars(select(Job).where(Job.state == "running", Job.updated_at < stale)).all():
            job.state, job.stage = "queued", "recovered"
        session.commit()
        jobs = [(job.id, job.kind) for job in session.scalars(select(Job).where(Job.state == "queued")).all()]
    for job_id, kind in jobs:
        try:
            dispatch(job_id, kind)
        except Exception:
            logger.exception("Could not dispatch job %s", job_id)


def _digest(path):
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@celery_app.task(name="surag.ingest")
def ingest(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        job.state, job.stage = "running", "validating"
        job.updated_at = datetime.now(timezone.utc)
        session.commit()
        scene_id = job.target_id

    try:
        with factory() as session:
            scene = session.get(Scene, scene_id)
            assets = scene.manifest["assets"]
            ordered = ["B02", "B03", "B04", "B08", "B11", "B12", "SCL"]
            for position, band in enumerate(ordered):
                path = staged_asset(assets[band])
                with rasterio.open(path) as raster:
                    if raster.count != 1 or raster.crs is None or raster.crs.to_epsg() != 32643:
                        raise ValueError(f"{band}: expected one-band EPSG:32643 GeoTIFF")
                    resolution = round(abs(raster.res[0]))
                    expected = 10 if band in {"B02", "B03", "B04", "B08"} else 20
                    if resolution != expected:
                        raise ValueError(f"{band}: expected native {expected} m resolution, got {resolution} m")
                checksum = _digest(path)
                existing = session.scalar(select(SceneAsset).where(SceneAsset.scene_id == scene_id, SceneAsset.band == band))
                if existing:
                    existing.storage_path, existing.checksum_sha256, existing.native_resolution_m = path.relative_to(storage_root()).as_posix(), checksum, resolution
                else:
                    session.add(SceneAsset(scene_id=scene_id, band=band, storage_path=path.relative_to(storage_root()).as_posix(), checksum_sha256=checksum, native_resolution_m=resolution))
                job = session.get(Job, job_id)
                job.stage, job.progress, job.updated_at = "registering_assets", (position + 1) / len(ordered), datetime.now(timezone.utc)
                session.commit()
            scene.state = "ready"
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress, job.updated_at = "completed", "completed", 1.0, datetime.now(timezone.utc)
            if get_settings().auto_embed_scenes and not session.scalar(select(Job).where(Job.kind == "embed", Job.target_id == scene_id, Job.state.in_(["queued", "running", "completed"]))):
                embedding_job = Job(requested_by=job.requested_by, kind="embed", target_id=scene_id, state="queued", stage="queued", progress=0)
                session.add(embedding_job)
                session.flush()
                embedding_job_id = embedding_job.id
            else:
                embedding_job_id = None
            session.commit()
        if embedding_job_id:
            try:
                dispatch(embedding_job_id, "embed")
            except Exception:
                logger.exception("Could not immediately dispatch embedding job %s", embedding_job_id)
    except Exception as exc:
        logger.exception("Ingestion failed for job %s", job_id)
        with factory() as session:
            scene = session.get(Scene, scene_id)
            job = session.get(Job, job_id)
            scene.state = "failed"
            job.state, job.stage, job.error, job.updated_at = "failed", "failed", str(exc)[:2000], datetime.now(timezone.utc)
            session.commit()
