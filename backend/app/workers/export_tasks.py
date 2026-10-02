"""Build portable evidence bundles with a content hash for every member."""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from rasterio.shutil import copy as raster_copy
from geoalchemy2.shape import to_shape
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.core.storage import resolve_storage_path, storage_root
from app.models import AnalysisRun, Candidate, CandidatePrediction, DecisionPolicy, ExportBundle, Job, ModelArtifact, Review, Scene, SceneAsset
from app.workers.celery_app import celery_app


def _hash(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _json_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _pdf_report(run: AnalysisRun, candidates: list[dict]) -> bytes:
    stream = BytesIO()
    page = canvas.Canvas(stream, pagesize=A4)
    page.setTitle("Surag analysis evidence report")
    page.setFont("Helvetica-Bold", 16)
    page.drawString(48, 790, "Surag analysis evidence report")
    page.setFont("Helvetica", 10)
    lines = [f"Analysis: {run.id}", f"Before scene: {run.before_scene_id}", f"After scene: {run.after_scene_id}", f"Method: {run.parameters.get('method')}", f"Candidate sites: {len(candidates)}", "Status: experimental unless a frozen holdout gate and offline acceptance pass."]
    y = 760
    for line in lines:
        page.drawString(48, y, line[:105])
        y -= 18
    for candidate in candidates:
        if y < 70:
            page.showPage()
            page.setFont("Helvetica", 10)
            y = 790
        props = candidate["properties"]
        page.drawString(48, y, f"{props['candidate_id'][:8]}  model: {props.get('predicted_type') or 'baseline'}  bucket: {props.get('decision_bucket') or 'experimental'}  analyst: {props['review_status']}"[:110])
        y -= 16
    page.save()
    return stream.getvalue()


@celery_app.task(name="surag.export")
def export(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        job.state, job.stage = "running", "collecting_evidence"
        session.commit()
        bundle_id = job.target_id
    try:
        with factory() as session:
            bundle = session.get(ExportBundle, bundle_id)
            run = session.get(AnalysisRun, bundle.analysis_run_id)
            policy_version = run.parameters.get("policy_version")
            policy = session.get(DecisionPolicy, policy_version) if policy_version else None
            models = [session.get(ModelArtifact, version) for version in (policy.detector_version, policy.classifier_version)] if policy else []
            candidates = session.scalars(select(Candidate).where(Candidate.run_id == run.id).order_by(Candidate.id)).all()
            predictions = {row.candidate_id: row for row in session.scalars(select(CandidatePrediction).where(CandidatePrediction.candidate_id.in_([item.id for item in candidates]))).all()} if candidates else {}
            features = []
            for candidate in candidates:
                prediction = predictions.get(candidate.id)
                features.append({"type": "Feature", "geometry": to_shape(candidate.geometry).__geo_interface__, "properties": {"candidate_id": candidate.id, "area_m2": candidate.area_m2, "change_score": candidate.change_score, "model_change_type": prediction.predicted_type if prediction else None, "predicted_type": prediction.predicted_type if prediction else None, "class_probabilities": prediction.class_probabilities if prediction else None, "decision_bucket": prediction.decision_bucket if prediction else None, "prediction_evidence": prediction.evidence if prediction else None, "analyst_change_type": candidate.change_type, "review_status": candidate.review_status, "review_revision": candidate.revision, "earliest_supported_observation": candidate.earliest_supported_at, "observation_evidence": candidate.observation_evidence}})
            scene_records = []
            scene_ids = {run.before_scene_id, run.after_scene_id}
            scene_ids.update(item.get("scene_id") for candidate in candidates for item in (candidate.observation_evidence or []) if item.get("scene_id"))
            for scene_id in sorted(scene_ids):
                scene = session.get(Scene, scene_id)
                assets = session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()
                scene_records.append({"scene_id": scene.id, "source_id": scene.source_id, "acquisition_time": scene.acquisition_time, "crs": scene.crs, "license": scene.manifest.get("license", "unspecified"), "bands": {asset.band: asset.checksum_sha256 for asset in assets}})
            reviews = [{"candidate_id": review.candidate_id, "decision": review.decision, "reason": review.reason, "corrected_type": review.corrected_type, "reviewer_id": review.reviewer_id, "created_at": review.created_at, "prior_revision": review.prior_revision} for review in session.scalars(select(Review).where(Review.candidate_id.in_([item.id for item in candidates])).order_by(Review.created_at)).all()] if candidates else []
            analysis_job = session.scalar(select(Job).where(Job.target_id == run.id, Job.kind.in_(["analyze", "analyze_ml"])))
            provenance = {"schema": "surag-provenance-v1", "analysis_id": run.id, "job_id": analysis_job.id if analysis_job else None, "parameters": run.parameters, "scene_records": scene_records, "models": [{"version": model.version, "kind": model.kind, "checksum_sha256": model.checksum_sha256, "metadata": model.metadata_json, "status": model.status} for model in models if model], "policy": {"version": policy.version, "thresholds": policy.class_thresholds, "parameters": policy.parameters, "status": policy.status} if policy else None, "review_snapshot": reviews, "generated_at": datetime.now(timezone.utc), "scientific_status": "experimental_pending_holdout_and_offline_acceptance"}
            mask_path = resolve_storage_path(run.result_path)
            out_dir = storage_root() / "exports"
            out_dir.mkdir(parents=True, exist_ok=True)
            cog_path = out_dir / f"{bundle.id}-change.cog.tif"
            raster_copy(mask_path, cog_path, driver="COG", compress="DEFLATE", blocksize=256, overview_resampling="nearest")
            members = {"change-mask.cog.tif": cog_path.read_bytes(), "candidates.geojson": _json_bytes({"type": "FeatureCollection", "features": features}), "report.pdf": _pdf_report(run, features)}
            provenance["members"] = {name: {"sha256": _hash(payload), "bytes": len(payload)} for name, payload in members.items()}
            members["provenance.json"] = _json_bytes(provenance)
            archive_path = out_dir / f"{bundle.id}.zip"
            with ZipFile(archive_path, "w", ZIP_DEFLATED) as archive:
                for name, payload in members.items():
                    archive.writestr(name, payload)
            bundle.storage_path = archive_path.relative_to(storage_root()).as_posix()
            bundle.checksum_sha256 = _hash(archive_path.read_bytes())
            bundle.manifest = {"members": provenance["members"], "provenance_sha256": _hash(members["provenance.json"]), "scientific_status": provenance["scientific_status"]}
            bundle.status, bundle.completed_at = "completed", datetime.now(timezone.utc)
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress = "completed", "completed", 1.0
            session.commit()
    except Exception as exc:
        with factory() as session:
            session.get(ExportBundle, bundle_id).status = "failed"
            job = session.get(Job, job_id)
            job.state, job.stage, job.error = "failed", "failed", str(exc)[:2000]
            session.commit()
        raise
