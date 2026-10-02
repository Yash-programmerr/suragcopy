"""Catalog staged Sentinel-2 scenes and expose durable job progress."""

from datetime import datetime, timezone
import json

from fastapi import APIRouter, Depends
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, Field, field_validator
import rasterio
from rasterio.warp import transform_bounds
from shapely.geometry import box
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.api.v1.auth import ConflictError, current_user
from app.api.v1.projects import _aoi, _project
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError
from app.core.storage import staged_asset, storage_root
from app.models import AreaOfInterest, Job, Scene, SceneAsset, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["imagery", "jobs"])
REQUIRED_BANDS = ("B02", "B03", "B04", "B08", "B11", "B12", "SCL")


class SceneInput(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    acquisition_time: datetime
    assets: dict[str, str]
    source: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=200)
    stac_item_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @field_validator("acquisition_time")
    @classmethod
    def timezone_required(cls, value: datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Acquisition time must include a timezone.")
        return value


def _scene_json(scene: Scene):
    return {"id": scene.id, "source_id": scene.source_id, "acquisition_time": scene.acquisition_time, "crs": scene.crs, "footprint": to_shape(scene.footprint).__geo_interface__, "state": scene.state, "created_at": scene.created_at}


def _job_json(job: Job):
    return {"id": job.id, "kind": job.kind, "target_id": job.target_id, "state": job.state, "stage": job.stage, "progress": job.progress, "error": job.error, "created_at": job.created_at, "updated_at": job.updated_at}


@router.get("/ingestions/staged")
def list_staged(user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    inbox = storage_root() / "inbox"
    if not inbox.exists():
        return []
    staged = []
    for path in sorted(inbox.glob("*/manifest.json")):
        if path.stat().st_size > 64_000:
            continue
        try:
            data = SceneInput.model_validate(json.loads(path.read_text()))
        except (ValueError, OSError):
            continue
        existing = session.scalar(select(Scene).where(Scene.source_id == data.source_id))
        staged.append({"source_id": data.source_id, "acquisition_time": data.acquisition_time, "assets": data.assets, "source": data.source, "license": data.license, "stac_item_sha256": data.stac_item_sha256, "scene_id": existing.id if existing else None, "state": existing.state if existing else "staged"})
    return staged


@router.post("/ingestions", status_code=202)
def create_ingestion(data: SceneInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    if set(data.assets) != set(REQUIRED_BANDS):
        raise ValidationAppError("Specify B02, B03, B04, B08, B11, B12 and SCL assets.")
    existing = session.scalar(select(Scene).where(Scene.source_id == data.source_id))
    if existing:
        raise ConflictError("Scene source ID is already registered.")
    paths = {band: staged_asset(name) for band, name in data.assets.items()}
    with rasterio.open(paths["B02"]) as source:
        if source.crs is None or source.crs.to_epsg() != 32643:
            raise ValidationAppError("Pilot imagery must use EPSG:32643 georeferencing.")
        bounds = transform_bounds(source.crs, "EPSG:4326", *source.bounds, densify_pts=21)
        footprint = from_shape(box(*bounds), srid=4326)
        crs = "EPSG:32643"
    scene = Scene(source_id=data.source_id, acquisition_time=data.acquisition_time.astimezone(timezone.utc), footprint=footprint, crs=crs, state="queued", manifest={"assets": data.assets, "source": data.source, "license": data.license, "stac_item_sha256": data.stac_item_sha256})
    session.add(scene)
    session.flush()
    job = Job(requested_by=user.id, kind="ingest", target_id=scene.id, state="queued", stage="queued", progress=0.0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        # The periodic dispatcher will pick up this committed job.
        pass
    return {"scene_id": scene.id, "job_id": job.id, "status": job.state}


@router.get("/scenes")
def list_scenes(project_id: str | None = None, aoi_id: str | None = None, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    query = select(Scene).where(Scene.state == "ready")
    if aoi_id:
        if not project_id:
            raise ValidationAppError("project_id is required with aoi_id.")
        _project(session, project_id, user)
        aoi = _aoi(session, aoi_id, project_id)
        query = query.where(func.ST_Intersects(Scene.footprint, aoi.geometry))
    return [_scene_json(row) for row in session.scalars(query.order_by(Scene.acquisition_time.desc())).all()]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    job = session.scalar(select(Job).where(Job.id == job_id, Job.requested_by == user.id))
    if not job:
        raise NotFoundError("Job not found.")
    return _job_json(job)


@router.post("/scenes/{scene_id}/retry", status_code=202)
def retry_scene(scene_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    scene = session.get(Scene, scene_id)
    if not scene:
        raise NotFoundError("Scene not found.")
    if scene.state != "failed":
        raise ValidationAppError("Only failed ingestion can be retried.")
    scene.state = "queued"
    job = Job(requested_by=user.id, kind="ingest", target_id=scene.id, state="queued", stage="queued", progress=0.0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"scene_id": scene.id, "job_id": job.id, "status": job.state}
