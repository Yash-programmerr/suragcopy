"""Queue and read frozen, site-level reference evaluations."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.analysis import _run
from app.api.v1.projects import _project
from app.core.database import get_sync_db_session
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models import Candidate, CandidatePrediction, DecisionPolicy, EvaluationRun, Job, ReferenceSet, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["evaluation"])


class EvaluationInput(BaseModel):
    reference_set_id: str
    analysis_run_id: str
    policy_version: str


@router.get("/decision-policies")
def list_decision_policies(user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    rows = session.scalars(select(DecisionPolicy).order_by(DecisionPolicy.created_at.desc())).all()
    return [{"version": row.version, "detector_version": row.detector_version, "classifier_version": row.classifier_version, "class_thresholds": row.class_thresholds, "status": row.status, "created_at": row.created_at} for row in rows]


@router.post("/evaluations", status_code=202)
def create_evaluation(data: EvaluationInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    reference = session.get(ReferenceSet, data.reference_set_id)
    if not reference:
        raise NotFoundError("Reference set not found")
    _project(session, reference.project_id, user)
    run = _run(session, data.analysis_run_id, user)
    policy = session.get(DecisionPolicy, data.policy_version)
    if not policy or run.status != "completed":
        raise ValidationAppError("A completed analysis and registered policy are required")
    if run.parameters.get("policy_version") != policy.version:
        raise ValidationAppError("Analysis must have run with the exact frozen policy being evaluated")
    if run.before_scene_id != reference.before_scene_id or run.after_scene_id != reference.after_scene_id:
        raise ValidationAppError("Analysis must use the exact reference scene pair")
    existing = session.scalar(select(EvaluationRun).where(EvaluationRun.reference_set_id == reference.id, EvaluationRun.policy_version == policy.version))
    if existing and reference.split == "holdout":
        raise ConflictError("This holdout has already been evaluated against this frozen policy")
    if existing and existing.analysis_run_id == run.id:
        raise ConflictError("This analysis/policy/reference evaluation already exists")
    total = session.query(Candidate).filter(Candidate.run_id == run.id).count()
    predicted = session.query(CandidatePrediction).join(Candidate).filter(Candidate.run_id == run.id, CandidatePrediction.policy_version == policy.version).count()
    if total != predicted:
        raise ValidationAppError("Every candidate needs a frozen prediction for this policy")
    record = EvaluationRun(reference_set_id=reference.id, analysis_run_id=run.id, policy_version=policy.version, status="queued")
    session.add(record)
    session.flush()
    job = Job(requested_by=user.id, kind="evaluate", target_id=record.id, state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"evaluation_id": record.id, "job_id": job.id, "status": record.status}


@router.get("/evaluations/{evaluation_id}")
def get_evaluation(evaluation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    record = session.get(EvaluationRun, evaluation_id)
    if not record:
        raise NotFoundError("Evaluation not found")
    reference = session.get(ReferenceSet, record.reference_set_id)
    _project(session, reference.project_id, user)
    return {"id": record.id, "reference_set_id": record.reference_set_id, "analysis_run_id": record.analysis_run_id, "policy_version": record.policy_version, "status": record.status, "report": record.report, "created_at": record.created_at, "completed_at": record.completed_at}
