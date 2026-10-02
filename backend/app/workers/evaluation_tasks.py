"""Run a frozen evaluation without mutating predictions or labels."""

from datetime import datetime, timezone

from geoalchemy2.shape import to_shape
from pyproj import Transformer
from shapely.ops import transform
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.models import Candidate, CandidatePrediction, EvaluationRun, Job, ReferenceSet, ReferenceSite
from app.services.evaluation import evaluate_sites
from app.workers.celery_app import celery_app

_PROJECT = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


@celery_app.task(name="surag.evaluate")
def evaluate(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        record = session.get(EvaluationRun, job.target_id)
        job.state, job.stage, job.updated_at = "running", "matching_sites", datetime.now(timezone.utc)
        record.status = "running"
        session.commit()
        evaluation_id = record.id
    try:
        with factory() as session:
            record = session.get(EvaluationRun, evaluation_id)
            reference = session.get(ReferenceSet, record.reference_set_id)
            rows = session.execute(select(CandidatePrediction, Candidate).join(Candidate, CandidatePrediction.candidate_id == Candidate.id).where(Candidate.run_id == record.analysis_run_id, CandidatePrediction.policy_version == record.policy_version)).all()
            predictions = [{"id": candidate.id, "geometry": transform(_PROJECT, to_shape(candidate.geometry)), "predicted_type": prediction.predicted_type, "decision_bucket": prediction.decision_bucket} for prediction, candidate in rows]
            sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()
            truth = [{"site_id": site.site_id, "geometry": transform(_PROJECT, to_shape(site.geometry)), "change_type": site.change_type} for site in sites]
            coverage = transform(_PROJECT, to_shape(reference.coverage))
            report = evaluate_sites(predictions, truth, coverage)
            report.update({"reference_checksum_sha256": reference.checksum_sha256, "reference_split": reference.split, "analysis_run_id": record.analysis_run_id, "policy_version": record.policy_version, "holdout_gate_passed": reference.split == "holdout" and report["release_gate_passed"], "scientific_status": "experimental_pending_offline_acceptance"})
            record.report, record.status, record.completed_at = report, "completed", datetime.now(timezone.utc)
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress, job.updated_at = "completed", "completed", 1.0, datetime.now(timezone.utc)
            session.commit()
    except Exception as exc:
        with factory() as session:
            record = session.get(EvaluationRun, evaluation_id)
            job = session.get(Job, job_id)
            record.status = "failed"
            job.state, job.stage, job.error, job.updated_at = "failed", "failed", str(exc)[:2000], datetime.now(timezone.utc)
            session.commit()
        raise
