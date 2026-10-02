"""Offline, bounded-memory Sentinel-2 spectral change analysis."""

from datetime import datetime, timezone
from math import ceil, floor
from pathlib import Path

import numpy as np
from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
import rasterio
from rasterio.errors import RasterioIOError
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import reproject
from shapely.geometry import MultiPolygon
from shapely.ops import transform as shape_transform
from sqlalchemy import func, select

from app.core.database import get_sync_session_factory
from app.core.storage import resolve_storage_path, storage_root
from app.core.errors import ValidationAppError
from app.models import AnalysisRun, AreaOfInterest, Candidate, CandidatePrediction, DecisionPolicy, Investigation, Job, Scene, SceneAsset
from app.services.change import change_candidates, spectral_indices
from app.workers.celery_app import celery_app

_METERS = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform
_DEGREES = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform


def _grid(aoi):
    projected = shape_transform(_METERS, aoi)
    x0, y0, x1, y1 = projected.bounds
    left, top = floor(x0 / 10) * 10, ceil(y1 / 10) * 10
    width, height = ceil((x1 - left) / 10), ceil((top - y0) / 10)
    if width * height > 2_000_000:
        raise ValueError("AOI processing grid exceeds 2 million cells")
    transform = from_origin(left, top, 10, 10)
    inside = rasterize([(projected.__geo_interface__, 1)], out_shape=(height, width), transform=transform, fill=0).astype(bool)
    return transform, (height, width), inside


def _read_scene(session, scene_id, transform, out_shape):
    assets = {asset.band: asset for asset in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()}
    if set(assets) != {"B02", "B03", "B04", "B08", "B11", "B12", "SCL"}:
        raise ValueError("Scene is missing required Sentinel-2 bands")
    result = {}
    for band, asset in assets.items():
        is_scl = band == "SCL"
        target = np.zeros(out_shape, dtype=np.uint8) if is_scl else np.full(out_shape, np.nan, dtype=np.float32)
        with rasterio.open(resolve_storage_path(asset.storage_path)) as source:
            scale = source.scales[0] if source.scales and source.scales[0] != 1 else (1 if np.issubdtype(np.dtype(source.dtypes[0]), np.floating) else 0.0001)
            reproject(
                source=rasterio.band(source, 1), destination=target,
                src_transform=source.transform, src_crs=source.crs,
                src_nodata=source.nodata if source.nodata is not None else 0,
                dst_transform=transform, dst_crs="EPSG:32643",
                dst_nodata=0 if is_scl else np.nan,
                resampling=Resampling.nearest if is_scl else Resampling.bilinear,
            )
        result[band] = target if is_scl else target * scale
    return result


@celery_app.task(name="surag.analyze")
def analyze(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        job.state, job.stage, job.updated_at = "running", "loading_data", datetime.now(timezone.utc)
        session.commit()
        run_id = job.target_id

    try:
        with factory() as session:
            run = session.get(AnalysisRun, run_id)
            investigation = session.get(Investigation, run.investigation_id)
            aoi = to_shape(session.get(AreaOfInterest, investigation.aoi_id).geometry)
            grid_transform, out_shape, inside = _grid(aoi)
            before = _read_scene(session, run.before_scene_id, grid_transform, out_shape)
            after = _read_scene(session, run.after_scene_id, grid_transform, out_shape)
            valid = inside & np.isin(before["SCL"], [4, 5, 6]) & np.isin(after["SCL"], [4, 5, 6])
            for bands in (before, after):
                for band in ("B02", "B03", "B04", "B08", "B11", "B12"):
                    valid &= np.isfinite(bands[band])
            fraction = float(valid.sum() / max(1, inside.sum()))
            run.valid_fraction = fraction
            job = session.get(Job, job_id)
            job.stage, job.progress, job.updated_at = "preprocessing", 0.45, datetime.now(timezone.utc)
            session.commit()

            if fraction < 0.80:
                run.status = "insufficient_evidence"
                job.state, job.stage, job.progress, job.updated_at = "completed", "insufficient_evidence", 1.0, datetime.now(timezone.utc)
                investigation.status = "ready"
                session.commit()
                return

            policy = session.get(DecisionPolicy, run.parameters["policy_version"]) if run.parameters.get("policy_version") else None
            if policy:
                from app.services.change_inference import infer_candidates
                job.stage, job.progress, job.updated_at = "ai_analysis", 0.6, datetime.now(timezone.utc)
                session.commit()
                mask, regions, _scores, model_predictions = infer_candidates(session, before, after, valid, grid_transform, policy)
            else:
                mask, regions, _scores = change_candidates(before, after, valid, grid_transform, threshold=run.parameters.get("threshold", 0.20), minimum_pixels=9)
                model_predictions = None
            result_dir = storage_root() / "results" / run.id
            result_dir.mkdir(parents=True, exist_ok=True)
            result_path = result_dir / "change_mask.tif"
            temporary = result_dir / "change_mask.tmp.tif"
            with rasterio.open(temporary, "w", driver="GTiff", height=out_shape[0], width=out_shape[1], count=1, dtype="uint8", crs="EPSG:32643", transform=grid_transform, nodata=0, compress="deflate", tiled=True, blockxsize=256, blockysize=256) as output:
                output.write(mask, 1)
            temporary.replace(result_path)

            selected_regions = regions[:500] if policy else sorted(regions, key=lambda row: row[1], reverse=True)[:500]
            region_ids = rasterize(
                [(region.__geo_interface__, index + 1) for index, (region, _) in enumerate(selected_regions)],
                out_shape=out_shape, transform=grid_transform, fill=0, dtype="int32",
            ) if selected_regions else np.zeros(out_shape, dtype=np.int32)
            region_pixels = np.bincount(region_ids.ravel(), minlength=len(selected_regions) + 1)
            observations = [[] for _ in selected_regions]
            earliest = [None for _ in selected_regions]
            before_scene = session.get(Scene, run.before_scene_id)
            after_scene = session.get(Scene, run.after_scene_id)
            scenes = session.scalars(select(Scene).where(
                Scene.state == "ready",
                Scene.acquisition_time > before_scene.acquisition_time,
                Scene.acquisition_time <= after_scene.acquisition_time,
                func.ST_Intersects(Scene.footprint, session.get(AreaOfInterest, investigation.aoi_id).geometry),
            ).order_by(Scene.acquisition_time, Scene.id)).all()
            before_indices = spectral_indices(before)
            for scene in scenes:
                try:
                    observed = after if scene.id == after_scene.id else _read_scene(session, scene.id, grid_transform, out_shape)
                except (ValidationAppError, RasterioIOError, FileNotFoundError):
                    for evidence in observations:
                        evidence.append({"scene_id": scene.id, "acquisition_time": scene.acquisition_time.isoformat(), "supported": False, "unavailable": True})
                    continue
                observed_valid = inside & np.isin(before["SCL"], [4, 5, 6]) & np.isin(observed["SCL"], [4, 5, 6])
                for bands in (before, observed):
                    for band in ("B02", "B03", "B04", "B08", "B11", "B12"):
                        observed_valid &= np.isfinite(bands[band])
                current_indices = spectral_indices(observed)
                score_grid = np.maximum.reduce([np.abs(left - right) for left, right in zip(before_indices, current_indices)])
                valid_pixels = np.bincount(region_ids[observed_valid], minlength=len(selected_regions) + 1)
                changed_pixels = np.bincount(region_ids[observed_valid & (score_grid >= run.parameters["threshold"])], minlength=len(selected_regions) + 1)
                for index in range(len(selected_regions)):
                    coverage = float(valid_pixels[index + 1] / max(1, region_pixels[index + 1]))
                    changed_fraction = float(changed_pixels[index + 1] / max(1, valid_pixels[index + 1]))
                    supported = coverage >= 0.80 and changed_fraction >= 0.70
                    observations[index].append({"scene_id": scene.id, "acquisition_time": scene.acquisition_time.isoformat(), "coverage": coverage, "changed_fraction": changed_fraction, "supported": supported})
                    if supported and earliest[index] is None:
                        earliest[index] = scene.acquisition_time
            for index, (region, score) in enumerate(selected_regions):
                lonlat = shape_transform(_DEGREES, region)
                if lonlat.geom_type == "Polygon":
                    lonlat = MultiPolygon([lonlat])
                candidate = Candidate(run_id=run.id, geometry=from_shape(lonlat, srid=4326), area_m2=float(region.area), change_score=score, earliest_supported_at=earliest[index], observation_evidence=observations[index], change_type="unknown", review_status="unreviewed")
                session.add(candidate)
                if policy:
                    from app.services.change_inference import decide
                    session.flush()
                    prediction = model_predictions[index]
                    point = region.representative_point()
                    row, col = rasterio.transform.rowcol(grid_transform, point.x, point.y)
                    quality_window = valid[max(0, row - 32):min(valid.shape[0], row + 32), max(0, col - 32):min(valid.shape[1], col + 32)]
                    local_quality = float(quality_window.mean()) if quality_window.size else 0.0
                    bucket, rank_score = decide(prediction, policy, temporal_supported=earliest[index] is not None, quality_fraction=local_quality)
                    session.add(CandidatePrediction(candidate_id=candidate.id, detector_version=policy.detector_version, classifier_version=policy.classifier_version, policy_version=policy.version, predicted_type=prediction["predicted_type"], class_probabilities=prediction["class_probabilities"], decision_bucket=bucket, rank_score=rank_score, evidence={"detector_score": prediction["detector_score"], "scene_pair_valid_fraction": fraction, "local_quality_fraction": local_quality, "earliest_supported_at": earliest[index].isoformat() if earliest[index] else None, "quality_excluded": local_quality < float(policy.parameters.get("minimum_quality", 0.8)), "temporal_excluded": earliest[index] is None}))
            run.result_path, run.status = str(result_path), "completed"
            investigation.status = "completed"
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress, job.updated_at = "completed", "completed", 1.0, datetime.now(timezone.utc)
            session.commit()
    except Exception as exc:
        with factory() as session:
            run = session.get(AnalysisRun, run_id)
            job = session.get(Job, job_id)
            run.status = "failed"
            job.state, job.stage, job.error, job.updated_at = "failed", "failed", str(exc)[:2000], datetime.now(timezone.utc)
            session.commit()
        raise


@celery_app.task(name="surag.analyze_ml")
def analyze_ml(job_id: str):
    """Run model inference on the isolated ML queue using the shared pipeline."""
    return analyze.run(job_id)
