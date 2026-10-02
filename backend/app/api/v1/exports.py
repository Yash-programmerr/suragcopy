"""Create and retrieve immutable snapshots of analysis evidence."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.analysis import _run
from app.api.v1.auth import current_user
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError
from app.core.storage import resolve_storage_path
from app.models import ExportBundle, Job, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["exports"])


@router.post("/analyses/{run_id}/exports", status_code=202)
def create_export(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    if run.status != "completed" or not run.result_path:
        raise ValidationAppError("A completed analysis with a change mask is required")
    bundle = ExportBundle(analysis_run_id=run.id, status="queued")
    session.add(bundle)
    session.flush()
    job = Job(requested_by=user.id, kind="export", target_id=bundle.id, state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"export_id": bundle.id, "job_id": job.id, "status": bundle.status}


@router.get("/exports/{export_id}")
def get_export(export_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    bundle = session.get(ExportBundle, export_id)
    if not bundle:
        raise NotFoundError("Export not found")
    _run(session, bundle.analysis_run_id, user)
    return {"id": bundle.id, "analysis_run_id": bundle.analysis_run_id, "status": bundle.status, "checksum_sha256": bundle.checksum_sha256, "manifest": bundle.manifest, "created_at": bundle.created_at, "completed_at": bundle.completed_at}


@router.get("/exports/{export_id}/download")
def download_export(export_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    bundle = session.get(ExportBundle, export_id)
    if not bundle:
        raise NotFoundError("Export not found")
    _run(session, bundle.analysis_run_id, user)
    if bundle.status != "completed" or not bundle.storage_path:
        raise ValidationAppError("Export bundle is not ready")
    return FileResponse(resolve_storage_path(bundle.storage_path), media_type="application/zip", filename=f"surag-analysis-{bundle.analysis_run_id}.zip")
