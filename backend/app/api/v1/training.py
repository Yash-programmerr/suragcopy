"""Frozen training requests and city-scale prediction orchestration."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.v1.auth import current_user
from app.api.v1.projects import _project
from app.api.v1.datasets import owned_dataset, queue_job
from app.core.database import get_sync_db_session
from app.core.errors import ValidationAppError, NotFoundError, ConflictError
from app.models import TrainingRun, DatasetVersion, Dataset, ReferenceSet, ReferenceSite, Job, User, AnalysisBatch, Observation, Scene, DecisionPolicy, EvaluationRun
from app.services.dataset_utils import identity
from app.services.raster import scene_checksums
from app.services.evaluation import CLASSES

router = APIRouter(tags=["training"])


class TrainingInput(BaseModel):
    dataset_version_ids: list[str] = Field(min_length=1, max_length=100)
    reference_ids: list[str] = Field(min_length=1, max_length=10000)
    epochs: int = Field(default=10, ge=1, le=1000)
    seed: int = 42
    device: str = Field(default="auto", pattern="^(auto|cuda|cpu)$")


@router.post("/projects/{project_id}/training-runs", status_code=202)
def create_training(project_id: str, data: TrainingInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    versions = session.scalars(select(DatasetVersion).join(Dataset).where(Dataset.project_id == project_id, DatasetVersion.id.in_(data.dataset_version_ids))).all()
    if len(versions) != len(set(data.dataset_version_ids)):
        raise ValidationAppError("Every dataset version must belong to this project")
    if any(identity(v.manifest) != v.checksum for v in versions):
        raise ValidationAppError("A frozen dataset version checksum changed")
    scene_ids = {s["id"] for v in versions for s in v.manifest["scenes"]}
    references = session.scalars(select(ReferenceSet).where(ReferenceSet.project_id == project_id, ReferenceSet.id.in_(data.reference_ids), ReferenceSet.split == "train")).all()
    if len(references) != len(set(data.reference_ids)):
        raise ValidationAppError("Only this project's locked train reference sets may be selected")
    if any(r.before_scene_id not in scene_ids or r.after_scene_id not in scene_ids for r in references):
        raise ValidationAppError("Training references must use the frozen dataset versions")
    classes = set(session.scalars(select(ReferenceSite.change_type).where(ReferenceSite.reference_set_id.in_(data.reference_ids))))
    if not set(CLASSES).issubset(classes):
        raise ValidationAppError("Independent reviewed training references must contain all four classes")
    from app.services.reference_snapshot import label_checksums
    specification = data.model_dump() | {"project_id": project_id, "reference_checksums": {r.id: r.checksum_sha256 for r in references}, "label_checksums": label_checksums(session, references), "dataset_checksums": {v.id: v.checksum for v in versions}}
    specification["sha256"] = identity(specification)
    run = TrainingRun(project_id=project_id, specification=specification)
    session.add(run)
    session.flush()
    job = queue_job(session, user.id, "train", run.id)
    return {"training_run_id": run.id, "job_id": job.id, "status": run.state}


def owned_run(session, run_id, user):
    run = session.get(TrainingRun, run_id)
    if not run:
        raise NotFoundError("Training run not found")
    _project(session, run.project_id, user)
    return run


def training_json(session, run):
    job = session.scalar(select(Job).where(Job.target_id == run.id).order_by(Job.created_at.desc()))
    return {"id": run.id, "project_id": run.project_id, "state": run.state, "specification": run.specification, "metrics": run.metrics,
            "job": {"id": job.id, "state": job.state, "stage": job.stage, "progress": job.progress, "error": job.error} if job else None}


@router.get("/projects/{project_id}/training-runs")
def training_list(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    return [training_json(session, r) for r in session.scalars(select(TrainingRun).where(TrainingRun.project_id == project_id).order_by(TrainingRun.created_at.desc()))]


@router.get("/training-runs/{run_id}")
def training_status(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return training_json(session, owned_run(session, run_id, user))


@router.post("/training-runs/{run_id}/cancel", status_code=202)
def cancel_training(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    jobs = session.scalars(select(Job).where(Job.target_id == run.id, Job.kind == "train", Job.state.in_(["queued", "running"]))).all()
    for job in jobs:
        job.state = "cancelled"
    run.state = "cancelled"
    session.commit()
    return {"status": run.state}


@router.post("/training-runs/{run_id}/resume", status_code=202)
def resume_training(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    if run.state not in {"failed", "cancelled"}:
        raise ConflictError("Only interrupted training can resume")
    run.state = "queued"
    job = queue_job(session, user.id, "train", run.id)
    return {"job_id": job.id, "status": "queued"}


class CalibrationInput(BaseModel):
    reference_ids: list[str] = Field(min_length=1)


@router.post("/training-runs/{run_id}/calibrations", status_code=202)
def calibrate_training(run_id: str, data: CalibrationInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    if run.state != "completed":
        raise ValidationAppError("Complete training first")
    references = session.scalars(select(ReferenceSet).where(ReferenceSet.id.in_(data.reference_ids), ReferenceSet.project_id == run.project_id, ReferenceSet.split == "calibration")).all()
    if len(references) != len(set(data.reference_ids)):
        raise ValidationAppError("Select independent calibration reference sets from this project")
    if session.scalar(select(Job).where(Job.target_id == run.id, Job.kind == "calibrate", Job.state.in_(["queued", "running"]))):
        raise ConflictError("Calibration is already active")
    from app.services.reference_snapshot import label_checksums
    run.metrics = run.metrics | {"calibration_request": {"reference_ids": data.reference_ids, "reference_checksums": {r.id: r.checksum_sha256 for r in references}, "label_checksums": label_checksums(session, references)}}
    job = queue_job(session, user.id, "calibrate", run.id)
    return {"job_id": job.id, "status": "queued"}


@router.post("/training-runs/{run_id}/holdout", status_code=202)
def evaluate_holdout(run_id: str, data: CalibrationInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    policy_version = run.metrics.get("frozen_policy")
    if not policy_version or not session.get(DecisionPolicy, policy_version):
        raise ValidationAppError("Freeze the calibrated policy before holdout evaluation")
    if run.metrics.get("holdout_request") or run.metrics.get("holdout_report"):
        raise ConflictError("This run already consumed its untouched holdout; create a new training run for another evaluation")
    references = session.scalars(select(ReferenceSet).where(ReferenceSet.id.in_(data.reference_ids), ReferenceSet.project_id == run.project_id, ReferenceSet.split == "holdout")).all()
    if len(references) != len(set(data.reference_ids)):
        raise ValidationAppError("Select only this project's independent holdout references")
    from geoalchemy2.shape import to_shape
    for index, left in enumerate(references):
        for right in references[index + 1:]:
            if to_shape(left.coverage).intersects(to_shape(right.coverage)):
                raise ValidationAppError("Holdout references cannot overlap or count the same site twice")
    from app.services.reference_snapshot import label_checksums
    request = {"reference_ids": data.reference_ids, "reference_checksums": {r.id: r.checksum_sha256 for r in references}, "label_checksums": label_checksums(session, references), "policy_version": policy_version}
    run.metrics = run.metrics | {"holdout_request": request}
    job = queue_job(session, user.id, "holdout", run.id)
    return {"job_id": job.id, "status": "queued"}


@router.get("/training-runs/{run_id}/holdout")
def holdout_report(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    return {"status": "completed" if run.metrics.get("holdout_report") else "pending" if run.metrics.get("holdout_request") else "unavailable", "report": run.metrics.get("holdout_report")}


@router.post("/training-runs/{run_id}/holdout/retry", status_code=202)
def retry_holdout(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = owned_run(session, run_id, user)
    if not run.metrics.get("holdout_request") or run.metrics.get("holdout_report"):
        raise ConflictError("There is no unfinished holdout evaluation")
    current = session.scalar(select(Job).where(Job.target_id == run.id, Job.kind == "holdout").order_by(Job.created_at.desc()))
    if not current or current.state != "failed":
        raise ConflictError("Retry requires a failed holdout job")
    job = queue_job(session, user.id, "holdout", run.id)
    return {"job_id": job.id, "status": "queued"}


class BatchInput(BaseModel):
    before_observation_id: str
    after_observation_id: str
    policy_version: str | None = None


@router.post("/datasets/{dataset_id}/analysis-batches", status_code=202)
def create_batch(dataset_id: str, data: BatchInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    dataset = owned_dataset(session, dataset_id, user)
    if dataset.state != "ready":
        raise ValidationAppError("Dataset imagery must be ready")
    for sid in (data.before_observation_id, data.after_observation_id):
        obs = session.get(Observation, sid)
        if not obs or obs.dataset_id != dataset.id:
            raise ValidationAppError("Observations must belong to the selected dataset")
    if session.get(Scene, data.before_observation_id).acquisition_time >= session.get(Scene, data.after_observation_id).acquisition_time:
        raise ValidationAppError("Before observation must precede after observation")
    if data.policy_version:
        policy = session.get(DecisionPolicy, data.policy_version)
        if not policy or policy.parameters.get("project_id", dataset.project_id) != dataset.project_id:
            raise ValidationAppError("Policy is not available to this project")
    batch = AnalysisBatch(dataset_id=dataset.id, specification=data.model_dump())
    session.add(batch)
    session.flush()
    job = queue_job(session, user.id, "city_analyze", batch.id)
    return {"batch_id": batch.id, "job_id": job.id, "status": "queued"}


@router.get("/analysis-batches/{batch_id}")
def batch_status(batch_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    batch = session.get(AnalysisBatch, batch_id)
    if not batch:
        raise NotFoundError("Analysis batch not found")
    owned_dataset(session, batch.dataset_id, user)
    job = session.scalar(select(Job).where(Job.target_id == batch.id).order_by(Job.created_at.desc()))
    return {"id": batch.id, "dataset_id": batch.dataset_id, "state": batch.state, "results": batch.results, "error": job.error if job else None}


@router.post("/analysis-batches/{batch_id}/retry", status_code=202)
def retry_batch(batch_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    batch = session.get(AnalysisBatch, batch_id)
    if not batch:
        raise NotFoundError("Analysis batch not found")
    owned_dataset(session, batch.dataset_id, user)
    if batch.state != "failed":
        raise ConflictError("Only failed city predictions can retry")
    batch.state = "queued"
    job = queue_job(session, user.id, "city_analyze", batch.id)
    return {"batch_id": batch.id, "job_id": job.id, "status": "queued"}


@router.get("/analysis-batches/{batch_id}/candidates")
def batch_candidates(batch_id: str, offset: int = 0, limit: int = 50, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    if offset < 0 or not 1 <= limit <= 200:
        raise ValidationAppError("Use a nonnegative offset and 1–200 candidates per page")
    batch = session.get(AnalysisBatch, batch_id)
    if not batch:
        raise NotFoundError("Analysis batch not found")
    owned_dataset(session, batch.dataset_id, user)
    if batch.state != "completed":
        raise ValidationAppError("City prediction has not completed")
    artifact = next((a for a in batch.results["artifacts"] if a["path"].endswith("/changes.geojson")), None)
    if not artifact:
        raise NotFoundError("City candidate export not found")
    from app.core.storage import resolve_storage_path
    from app.services.dataset_utils import digest_file
    import json
    path = resolve_storage_path(artifact["path"])
    if digest_file(path) != artifact["sha256"]:
        raise ValidationAppError("City candidate checksum mismatch")
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    return {"total": len(features), "items": features[offset:offset + limit]}
