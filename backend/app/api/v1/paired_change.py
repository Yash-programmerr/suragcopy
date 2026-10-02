"""Read-only bridge from the native V1 API to the local paired-TIFF pipeline."""

from pathlib import Path
import csv
import json

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _investigation
from app.core.database import get_sync_db_session
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.storage import storage_root
from app.models import Job, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["paired-change-dataset"])


def _root() -> Path:
    return storage_root() / "paired-change"


@router.post("/investigations/{investigation_id}/paired-change/infer", status_code=202)
def start_paired_change_inference(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    root = _root()
    if not (root / "manifest.csv").is_file() or not (root / "checkpoints" / "best.pt").is_file():
        raise ValidationAppError("Verified-label training or a compatible checkpoint is required before paired-change inference")
    if (root / "inference" / "inference.json").exists() or (root / "outputs" / "candidates.geojson").exists():
        raise ConflictError("This dataset already has inference output; preserve it and use a new output directory for a new run")
    if session.scalar(select(Job).where(Job.kind == "paired_change_infer", Job.state.in_(["queued", "running"]))):
        raise ConflictError("Paired-change inference is already queued or running")
    job = Job(requested_by=user.id, kind="paired_change_infer", target_id=investigation_id,
              state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass  # Existing periodic dispatcher retries committed jobs.
    return {"job_id": job.id, "status": "queued"}


@router.get("/investigations/{investigation_id}/paired-change")
def paired_change_status(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    root = _root()
    manifest = root / "manifest.csv"
    count = 0
    if manifest.is_file():
        with manifest.open(newline="", encoding="utf-8") as stream:
            count = sum(1 for _ in csv.DictReader(stream))
    inference = root / "inference" / "inference.json"
    exported = root / "outputs" / "candidates.geojson"
    model = root / "checkpoints" / "best.pt"
    candidate_count, top_candidates = 0, []
    if exported.is_file():
        features = json.loads(exported.read_text(encoding="utf-8")).get("features", [])
        candidate_count = len(features)
        top_candidates = [feature.get("properties", {}) for feature in features[:5]]
    inference_details = json.loads(inference.read_text(encoding="utf-8")) if inference.is_file() else {}
    return {"dataset": "sentinel2-2022-2023", "prepared_tiles": count,
            "model_status": "trained_checkpoint_available" if model.is_file() else "awaiting_verified_binary_masks",
            "inference_available": inference.is_file(), "candidate_export_available": exported.is_file(),
            "manifest_available": manifest.is_file(), "candidate_count": candidate_count,
            "top_candidates": top_candidates, "model_id": inference_details.get("model_id"),
            "threshold": inference_details.get("threshold"), "verified_buildings": 0,
            "geojson_url": f"/api/v1/investigations/{investigation_id}/paired-change/candidates.geojson" if exported.is_file() else None,
            "csv_url": f"/api/v1/investigations/{investigation_id}/paired-change/candidates.csv" if exported.is_file() else None}


@router.get("/investigations/{investigation_id}/paired-change/candidates.geojson")
def paired_change_geojson(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    path = _root() / "outputs" / "candidates.geojson"
    if not path.is_file() or not (_root() / "checkpoints" / "best.pt").is_file():
        raise NotFoundError("No validated paired-change candidate export is available")
    return FileResponse(path, media_type="application/geo+json")


@router.get("/investigations/{investigation_id}/paired-change/candidates.csv")
def paired_change_csv(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    path = _root() / "outputs" / "candidates.csv"
    if not path.is_file() or not (_root() / "checkpoints" / "best.pt").is_file():
        raise NotFoundError("No validated paired-change candidate export is available")
    return FileResponse(path, media_type="text/csv")
