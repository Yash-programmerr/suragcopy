"""Asynchronous local tile indexing and semantic retrieval."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _investigation
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError
from app.models import AreaOfInterest, Investigation, Job, Project, Scene, SceneEmbedding, SearchRun, User
from app.services.semantic import MODEL_VERSION
from app.workers.tasks import dispatch

router = APIRouter(tags=["semantic-search"])


class SearchInput(BaseModel):
    investigation_id: str
    query: str = Field(min_length=3, max_length=1000)
    start_time: datetime | None = None
    end_time: datetime | None = None
    minimum_quality: float = Field(default=0.8, ge=0, le=1)
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("start_time", "end_time")
    @classmethod
    def timezone_required(cls, value: datetime | None):
        if value is not None and value.utcoffset() is None:
            raise ValueError("Search dates must include a timezone")
        return value


def _search_run(session: Session, run_id: str, user: User) -> SearchRun:
    run = session.scalar(select(SearchRun).join(Investigation).join(Project).where(SearchRun.id == run_id, Project.owner_id == user.id))
    if not run:
        raise NotFoundError("Search not found")
    return run


@router.post("/scenes/{scene_id}/embeddings", status_code=202)
def index_scene(scene_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    scene = session.get(Scene, scene_id)
    if not scene or scene.state != "ready":
        raise NotFoundError("Ready scene not found")
    active = session.scalar(select(Job).where(Job.kind == "embed", Job.target_id == scene_id, Job.state.in_(["queued", "running"])))
    if active:
        return {"job_id": active.id, "scene_id": scene_id, "status": active.state}
    job = Job(requested_by=user.id, kind="embed", target_id=scene_id, state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"job_id": job.id, "scene_id": scene_id, "status": job.state}


@router.get("/scenes/{scene_id}/embeddings")
def embedding_status(scene_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    scene = session.get(Scene, scene_id)
    if not scene:
        raise NotFoundError("Scene not found")
    count = session.scalar(select(func.count()).select_from(SceneEmbedding).where(SceneEmbedding.scene_id == scene_id, SceneEmbedding.model_version == MODEL_VERSION))
    return {"scene_id": scene_id, "model_version": MODEL_VERSION, "indexed_tiles": count}


@router.post("/searches", status_code=202)
def create_search(data: SearchInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    investigation = _investigation(session, data.investigation_id, user)
    if not investigation.aoi_id:
        raise ValidationAppError("Save an AOI before searching")
    if data.start_time and data.end_time and data.start_time > data.end_time:
        raise ValidationAppError("Search start date must precede end date")
    aoi = session.get(AreaOfInterest, investigation.aoi_id)
    indexed = session.scalar(select(func.count()).select_from(SceneEmbedding).where(
        SceneEmbedding.model_version == MODEL_VERSION,
        SceneEmbedding.quality_fraction >= data.minimum_quality,
        func.ST_Intersects(SceneEmbedding.footprint, aoi.geometry),
    ))
    if not indexed:
        raise ValidationAppError("No indexed imagery intersects this AOI; index a scene first")
    filters = {"start_time": data.start_time.isoformat() if data.start_time else None, "end_time": data.end_time.isoformat() if data.end_time else None, "minimum_quality": data.minimum_quality, "limit": data.limit}
    run = SearchRun(investigation_id=investigation.id, query=data.query.strip(), filters=filters, model_version=MODEL_VERSION, status="queued")
    session.add(run)
    session.flush()
    job = Job(requested_by=user.id, kind="search", target_id=run.id, state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"search_id": run.id, "job_id": job.id, "status": job.state}


@router.get("/searches/{run_id}")
def get_search(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _search_run(session, run_id, user)
    return {"id": run.id, "investigation_id": run.investigation_id, "query": run.query, "filters": run.filters, "model_version": run.model_version, "status": run.status, "results": run.results, "created_at": run.created_at, "completed_at": run.completed_at}
