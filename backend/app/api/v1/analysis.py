"""Run creation, real candidates, review decisions and basic exports."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from io import BytesIO

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse, Response
from geoalchemy2.shape import to_shape
from shapely.geometry import shape
import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds
from shapely.ops import transform as shape_transform
from pyproj import Transformer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, update
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _investigation
from app.core.database import get_sync_db_session
from app.core.storage import resolve_storage_path
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models import AnalysisRun, AreaOfInterest, Candidate, CandidatePrediction, DecisionPolicy, Investigation, Job, ModelArtifact, Project, Review, Scene, SceneAsset, SearchRun, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["analysis"])


class AnalysisInput(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    investigation_id: str
    before_scene_id: str
    after_scene_id: str
    query: str = Field(default="", max_length=2000)
    threshold: float = Field(default=0.20, ge=0.01, le=1.0)
    model_version: str | None = None
    policy_version: str | None = None


class ReviewInput(BaseModel):
    decision: str
    reason: str = Field(default="", max_length=2000)
    change_type: str | None = None
    expected_revision: int = Field(ge=0)


def _run(session: Session, run_id: str, user: User) -> AnalysisRun:
    run = session.scalar(select(AnalysisRun).join(Investigation).join(Project).where(AnalysisRun.id == run_id, Project.owner_id == user.id))
    if not run:
        raise NotFoundError("Analysis not found.")
    return run


def _run_json(run: AnalysisRun):
    return {"id": run.id, "investigation_id": run.investigation_id, "before_scene_id": run.before_scene_id, "after_scene_id": run.after_scene_id, "query": run.query, "parameters": run.parameters, "status": run.status, "valid_fraction": run.valid_fraction, "created_at": run.created_at}


def _candidate_json(row: Candidate):
    return {"id": row.id, "run_id": row.run_id, "geometry": to_shape(row.geometry).__geo_interface__, "area_m2": row.area_m2, "change_score": row.change_score, "earliest_supported_at": row.earliest_supported_at, "observation_evidence": row.observation_evidence, "change_type": row.change_type, "review_status": row.review_status, "revision": row.revision, "created_at": row.created_at, "experimental": True}


@router.post("/analyses", status_code=202)
def create_analysis(data: AnalysisInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    investigation = _investigation(session, data.investigation_id, user)
    if not investigation.aoi_id:
        raise ValidationAppError("Save an area of interest before analysis.")
    if data.before_scene_id == data.after_scene_id:
        raise ValidationAppError("Choose two different acquisitions.")
    before, after = session.get(Scene, data.before_scene_id), session.get(Scene, data.after_scene_id)
    if not before or not after or before.state != "ready" or after.state != "ready":
        raise ValidationAppError("Both selected scenes must be ingested and ready.")
    if before.acquisition_time >= after.acquisition_time:
        raise ValidationAppError("Before imagery must precede after imagery.")
    aoi = session.get(AreaOfInterest, investigation.aoi_id)
    for scene in (before, after):
        if not session.scalar(select(func.ST_Intersects(scene.footprint, aoi.geometry))):
            raise ValidationAppError("Both scenes must intersect the investigation AOI.")
    if data.model_version and not data.policy_version:
        raise ValidationAppError("Model inference requires a frozen decision policy.")
    policy = session.get(DecisionPolicy, data.policy_version) if data.policy_version else None
    if data.policy_version and not policy:
        raise ValidationAppError("Requested decision policy is not registered.")
    if policy and data.model_version and data.model_version != policy.detector_version:
        raise ValidationAppError("Model version does not match the selected policy.")
    parameters = {"threshold": data.threshold, "minimum_pixels": 9, "method": "siamese-unet-v1" if policy else "spectral-baseline-v1"}
    if policy:
        parameters.update({"model_version": policy.detector_version, "classifier_version": policy.classifier_version, "policy_version": policy.version})
    run = AnalysisRun(investigation_id=investigation.id, before_scene_id=before.id, after_scene_id=after.id, query=data.query.strip() or investigation.query, parameters=parameters, status="queued")
    session.add(run)
    session.flush()
    job = Job(requested_by=user.id, kind="analyze_ml" if policy else "analyze", target_id=run.id, state="queued", stage="queued", progress=0.0)
    session.add(job)
    investigation.status = "running"
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass
    return {"analysis_id": run.id, "job_id": job.id, "status": job.state}


@router.get("/investigations/{investigation_id}/analyses")
def list_analyses(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    return [_run_json(row) for row in session.scalars(select(AnalysisRun).where(AnalysisRun.investigation_id == investigation_id).order_by(AnalysisRun.created_at.desc())).all()]


@router.get("/analyses/{run_id}")
def get_analysis(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return _run_json(_run(session, run_id, user))


@router.get("/analyses/{run_id}/candidates")
def list_candidates(run_id: str, search_id: str | None = None, reranker_version: str | None = None, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    rows = session.scalars(select(Candidate).where(Candidate.run_id == run_id).order_by(Candidate.change_score.desc()).limit(500)).all()
    candidates = [_candidate_json(row) for row in rows]
    if run.parameters.get("policy_version"):
        predictions = {prediction.candidate_id: prediction for prediction in session.scalars(select(CandidatePrediction).where(CandidatePrediction.policy_version == run.parameters["policy_version"], CandidatePrediction.candidate_id.in_([row.id for row in rows]))).all()}
        for candidate in candidates:
            prediction = predictions.get(candidate["id"])
            if prediction:
                candidate.update({"predicted_type": prediction.predicted_type, "class_probabilities": prediction.class_probabilities, "decision_bucket": prediction.decision_bucket, "rank_score": prediction.rank_score, "policy_version": prediction.policy_version, "model_version": prediction.detector_version, "prediction_evidence": prediction.evidence})
        candidates.sort(key=lambda row: ({"high_priority": 2, "uncertain": 1, "suppressed": 0}.get(row.get("decision_bucket"), 0), row.get("rank_score", 0)), reverse=True)
    if reranker_version:
        artifact = session.get(ModelArtifact, reranker_version)
        if not artifact or artifact.kind != "feedback_reranker":
            raise ValidationAppError("Requested feedback reranker is not registered")
        path = resolve_storage_path(artifact.storage_path)
        if sha256(path.read_bytes()).hexdigest() != artifact.checksum_sha256:
            raise ValidationAppError("Feedback reranker checksum mismatch")
        weights = artifact.metadata_json["class_multipliers"]
        for candidate in candidates:
            candidate["reranker_version"] = reranker_version
            candidate["feedback_rank_score"] = candidate.get("rank_score", candidate["change_score"]) * float(weights.get(candidate.get("predicted_type"), 0.5))
        candidates.sort(key=lambda row: ({"high_priority": 2, "uncertain": 1, "suppressed": 0}.get(row.get("decision_bucket"), 0), row["feedback_rank_score"]), reverse=True)
    if search_id is None:
        return candidates
    search = session.get(SearchRun, search_id)
    if not search or search.investigation_id != run.investigation_id:
        raise NotFoundError("Search not found for this investigation.")
    if search.status != "completed":
        raise ValidationAppError("Search must complete before ranking candidates.")
    # Tile similarity and spectral change are uncalibrated; combine their ranks,
    # never interpret this reciprocal-rank score as a probability.
    hits = [hit for hit in (search.results or []) if hit["scene_id"] == run.after_scene_id]
    tile_shapes = [(hit, shape(hit["footprint"])) for hit in hits]
    for change_rank, candidate in enumerate(candidates, start=1):
        geometry = shape(candidate["geometry"])
        matches = [(rank, hit) for rank, (hit, footprint) in enumerate(tile_shapes, start=1) if geometry.intersects(footprint)]
        best = min(matches, key=lambda item: item[0]) if matches else None
        candidate["semantic_similarity"] = best[1]["similarity"] if best else None
        candidate["semantic_embedding_id"] = best[1]["embedding_id"] if best else None
        if run.parameters.get("policy_version"):
            candidate["semantic_rank_bonus"] = (1 / (60 + best[0])) if best else 0
            candidate["rank_method"] = "frozen-policy-plus-semantic-order-v1"
        else:
            candidate["rank_score"] = 1 / (60 + change_rank) + (1 / (60 + best[0]) if best else 0)
            candidate["rank_method"] = "experimental-reciprocal-rank-v1"
    if run.parameters.get("policy_version"):
        return sorted(candidates, key=lambda row: ({"high_priority": 2, "uncertain": 1, "suppressed": 0}.get(row.get("decision_bucket"), 0), row.get("feedback_rank_score", row.get("rank_score", 0)) + row.get("semantic_rank_bonus", 0)), reverse=True)
    return sorted(candidates, key=lambda candidate: candidate["rank_score"], reverse=True)


@router.post("/candidates/{candidate_id}/reviews", status_code=201)
def review_candidate(candidate_id: str, data: ReviewInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    candidate = session.get(Candidate, candidate_id)
    if not candidate:
        raise NotFoundError("Candidate not found.")
    run = _run(session, candidate.run_id, user)
    if data.decision not in {"confirm", "reject", "needs_more_info"}:
        raise ValidationAppError("Review decision must be confirm, reject or needs_more_info.")
    if data.change_type and data.change_type not in {"construction", "clearance", "water_variation", "road_development", "unknown"}:
        raise ValidationAppError("Unsupported analyst change type.")
    reason = data.reason.strip()
    if (data.decision in {"reject", "needs_more_info"} or (data.change_type and data.change_type != candidate.change_type)) and not reason:
        raise ValidationAppError("A reason is required for rejection, more information, or class correction.")
    job = session.scalar(select(Job).where(Job.kind.in_(["analyze", "analyze_ml"]), Job.target_id == run.id))
    changed = session.execute(update(Candidate).where(Candidate.id == candidate_id, Candidate.revision == data.expected_revision).values(review_status=data.decision, change_type=data.change_type or candidate.change_type, revision=data.expected_revision + 1)).rowcount
    if changed != 1:
        session.rollback()
        raise ConflictError("Candidate was reviewed by someone else. Refresh it before deciding.")
    decision = Review(candidate_id=candidate.id, reviewer_id=user.id, decision=data.decision, reason=reason, corrected_type=data.change_type, prior_revision=data.expected_revision, job_id=job.id, model_version=run.parameters["method"])
    session.add(decision)
    session.commit()
    return {"id": decision.id, "candidate_id": candidate.id, "decision": decision.decision, "reason": decision.reason, "change_type": data.change_type or candidate.change_type, "revision": data.expected_revision + 1, "reviewer_id": user.id, "created_at": decision.created_at}


@router.get("/candidates/{candidate_id}/reviews")
def review_history(candidate_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    candidate = session.get(Candidate, candidate_id)
    if not candidate:
        raise NotFoundError("Candidate not found.")
    _run(session, candidate.run_id, user)
    return [{"id": row.id, "decision": row.decision, "reason": row.reason, "corrected_type": row.corrected_type, "prior_revision": row.prior_revision, "reviewer_id": row.reviewer_id, "model_version": row.model_version, "job_id": row.job_id, "created_at": row.created_at} for row in session.scalars(select(Review).where(Review.candidate_id == candidate_id).order_by(Review.created_at)).all()]


@router.get("/analyses/{run_id}/provenance")
def provenance(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    candidates = session.scalars(select(Candidate).where(Candidate.run_id == run.id)).all()
    observation_ids = {evidence["scene_id"] for candidate in candidates for evidence in (candidate.observation_evidence or [])}
    scene_records = []
    for scene_id in sorted({run.before_scene_id, run.after_scene_id, *observation_ids}):
        scene = session.get(Scene, scene_id)
        if not scene:
            scene_records.append({"scene_id": scene_id, "unavailable": True})
            continue
        assets = session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()
        scene_records.append({"scene_id": scene.id, "source_id": scene.source_id, "acquisition_time": scene.acquisition_time, "crs": scene.crs, "footprint": to_shape(scene.footprint).__geo_interface__, "bands": [{"band": asset.band, "checksum_sha256": asset.checksum_sha256, "native_resolution_m": asset.native_resolution_m} for asset in assets]})
    job = session.scalar(select(Job).where(Job.kind.in_(["analyze", "analyze_ml"]), Job.target_id == run.id))
    policy = session.get(DecisionPolicy, run.parameters["policy_version"]) if run.parameters.get("policy_version") else None
    model_artifacts = [session.get(ModelArtifact, version) for version in (policy.detector_version, policy.classifier_version)] if policy else []
    predictions = session.scalars(select(CandidatePrediction).where(CandidatePrediction.candidate_id.in_([candidate.id for candidate in candidates]))).all() if candidates else []
    return {"analysis_id": run.id, "job_id": job.id if job else None, "method": run.parameters["method"], "parameters": run.parameters, "scenes": scene_records, "valid_fraction": run.valid_fraction, "observation_policy": {"quality_classes": [4, 5, 6], "minimum_coverage": 0.80, "minimum_changed_fraction": 0.70, "date_meaning": "earliest available supported observation, not event date"}, "candidate_observations": [{"candidate_id": candidate.id, "earliest_supported_at": candidate.earliest_supported_at, "evidence": candidate.observation_evidence} for candidate in candidates], "model_artifacts": [{"version": model.version, "kind": model.kind, "checksum_sha256": model.checksum_sha256, "metadata": model.metadata_json, "status": model.status} for model in model_artifacts if model], "policy": {"version": policy.version, "class_thresholds": policy.class_thresholds, "parameters": policy.parameters, "status": policy.status} if policy else None, "predictions": [{"candidate_id": prediction.candidate_id, "predicted_type": prediction.predicted_type, "class_probabilities": prediction.class_probabilities, "decision_bucket": prediction.decision_bucket, "evidence": prediction.evidence} for prediction in predictions], "experimental": True}


@router.get("/analyses/{run_id}/change-mask")
def download_mask(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    if not run.result_path or not Path(run.result_path).is_file():
        raise NotFoundError("Change mask is not available.")
    return FileResponse(run.result_path, media_type="image/tiff", filename=f"surag-change-{run.id}.tif")


@router.get("/analyses/{run_id}/mask-preview.png")
def mask_preview(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    if not run.result_path or not Path(run.result_path).is_file():
        raise NotFoundError("Change mask is not available.")
    investigation = session.get(Investigation, run.investigation_id)
    aoi = session.get(AreaOfInterest, investigation.aoi_id)
    left, bottom, right, top = transform_bounds("EPSG:4326", "EPSG:32643", *to_shape(aoi.geometry).bounds)
    padding = max(right - left, top - bottom) * 0.05
    target = np.zeros((512, 512), dtype=np.uint8)
    with rasterio.open(run.result_path) as source:
        reproject(rasterio.band(source, 1), target, src_transform=source.transform, src_crs=source.crs, src_nodata=source.nodata, dst_transform=from_bounds(left - padding, bottom - padding, right + padding, top + padding, 512, 512), dst_crs="EPSG:32643", dst_nodata=0, resampling=Resampling.nearest)
    rgba = np.zeros((512, 512, 4), dtype=np.uint8)
    rgba[target > 0] = (235, 72, 105, 180)
    output = BytesIO()
    Image.fromarray(rgba, "RGBA").save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/candidates/{candidate_id}/evidence.png")
def candidate_evidence(candidate_id: str, layer: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    candidate = session.get(Candidate, candidate_id)
    if not candidate:
        raise NotFoundError("Candidate not found")
    run = _run(session, candidate.run_id, user)
    if layer not in {"before", "after", "mask"}:
        raise ValidationAppError("Evidence layer must be before, after, or mask")
    projected = shape_transform(Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform, to_shape(candidate.geometry))
    left, bottom, right, top = projected.bounds
    size = max(right - left, top - bottom, 320)
    cx, cy = (left + right) / 2, (bottom + top) / 2
    bounds = (cx - size * 0.75, cy - size * 0.75, cx + size * 0.75, cy + size * 0.75)
    grid = from_bounds(*bounds, 512, 512)
    if layer != "mask":
        from app.api.v1.tiles import _render
        scene = session.get(Scene, run.before_scene_id if layer == "before" else run.after_scene_id)
        return _render(scene, session, 512, 512, grid, "EPSG:32643")
    if not run.result_path or not Path(run.result_path).is_file():
        raise NotFoundError("Change mask is not available")
    target = np.zeros((512, 512), dtype=np.uint8)
    with rasterio.open(run.result_path) as source:
        reproject(rasterio.band(source, 1), target, src_transform=source.transform, src_crs=source.crs, src_nodata=source.nodata, dst_transform=grid, dst_crs="EPSG:32643", dst_nodata=0, resampling=Resampling.nearest)
    rgba = np.zeros((512, 512, 4), dtype=np.uint8)
    rgba[target > 0] = (235, 72, 105, 180)
    output = BytesIO()
    Image.fromarray(rgba, "RGBA").save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/analyses/{run_id}/export.geojson")
def export_geojson(run_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    run = _run(session, run_id, user)
    candidates = session.scalars(select(Candidate).where(Candidate.run_id == run_id)).all()
    features = [{"type": "Feature", "geometry": to_shape(candidate.geometry).__geo_interface__, "properties": {"candidate_id": candidate.id, "area_m2": candidate.area_m2, "change_score": candidate.change_score, "change_type": candidate.change_type, "review_status": candidate.review_status, "experimental": True}} for candidate in candidates]
    return JSONResponse({"type": "FeatureCollection", "features": features, "surag": {"analysis_id": run.id, "before_scene_id": run.before_scene_id, "after_scene_id": run.after_scene_id, "parameters": run.parameters}}, headers={"Content-Disposition": f'attachment; filename="surag-results-{run.id}.geojson"'})
