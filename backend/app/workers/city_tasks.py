"""Bounded city prediction, with context halos and merged seam geometry."""
from datetime import datetime, timezone
import json
from pathlib import Path
import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window
from rasterio.warp import reproject
from rasterio.enums import Resampling
from rasterio.shutil import copy as raster_copy
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import shape, mapping, box, MultiPolygon
from shapely.ops import unary_union
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import Dataset, AnalysisBatch, Job, AreaOfInterest, Investigation, AnalysisRun, Candidate, CandidatePrediction
from app.services.dataset_utils import windows, write_json, digest_file
from app.services.raster import project, read_scene, clear_pixels
from app.services.job_control import lease, progress
from app.workers.celery_app import celery_app


def project_core_mask(source, window):
    pixels = np.full((window["height"], window["width"]), 255, dtype="uint8")
    # Analysis files encode unchanged ground as 0, even though their legacy
    # GeoTIFF nodata tag is 0. Ignore that tag for the city merge.
    reproject(rasterio.band(source, 1), pixels, src_transform=source.transform, src_crs=source.crs,
              src_nodata=255, dst_transform=Affine(*window["transform"]), dst_crs=source.crs,
              dst_nodata=255, resampling=Resampling.nearest)
    return pixels


@celery_app.task(name="surag.city_analyze")
def city_analyze(job_id):
    with lease(job_id) as acquired:
        if not acquired: return
        try:
            from app.workers.analysis_tasks import analyze
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                batch = session.get(AnalysisBatch, job.target_id)
                dataset = session.get(Dataset, batch.dataset_id)
                grid, geometry, spec = dataset.request["grid"], dataset.request["geometry"], batch.specification
                root = storage_root() / "datasets" / dataset.id / "analyses" / batch.id
                root.mkdir(parents=True, exist_ok=True)
                batch.state = "running"
                children = list(batch.results.get("children", []))
                session.commit()
                core_windows = list(windows(grid, geometry, 896))
                for position, (window, inside) in enumerate(core_windows):
                    progress(job_id, "city_blocks", position / len(core_windows) * .85)
                    if position < len(children):
                        child = children[position]
                    else:
                        affine = Affine(*window["transform"])
                        core = box(affine.c, affine.f - window["height"] * 10, affine.c + window["width"] * 10, affine.f)
                        core_geo = project(core, grid["crs"], "EPSG:4326").intersection(shape(geometry))
                        if core_geo.geom_type == "Polygon": core_geo = MultiPolygon([core_geo])
                        aoi = AreaOfInterest(project_id=dataset.project_id, name=f"City block {position + 1}", geometry=from_shape(core_geo, srid=4326), area_km2=project(core_geo, "EPSG:4326", grid["crs"]).area / 1e6)
                        session.add(aoi); session.flush()
                        investigation = Investigation(project_id=dataset.project_id, aoi_id=aoi.id, name=f"{dataset.name[:100]} block {position + 1}", status="running", query="City change detection")
                        session.add(investigation); session.flush()
                        parameters = {"threshold": .2, "minimum_pixels": 1, "grid_crs": grid["crs"], "processing_geometry": mapping(project(core.buffer(1280), grid["crs"], "EPSG:4326")), "method": "siamese-unet-v1" if spec.get("policy_version") else "spectral-baseline-v1", "batch_id": batch.id}
                        if spec.get("policy_version"):
                            from app.models import DecisionPolicy
                            policy = session.get(DecisionPolicy, spec["policy_version"])
                            parameters.update(policy_version=policy.version, model_version=policy.detector_version, classifier_version=policy.classifier_version)
                        run = AnalysisRun(investigation_id=investigation.id, before_scene_id=spec["before_observation_id"], after_scene_id=spec["after_observation_id"], query="City change detection", parameters=parameters, status="queued")
                        session.add(run); session.flush()
                        child_job = Job(requested_by=job.requested_by, kind="analyze_ml" if spec.get("policy_version") else "analyze", target_id=run.id, state="queued", stage="queued", progress=0)
                        session.add(child_job); session.flush()
                        child = {"run_id": run.id, "job_id": child_job.id, "investigation_id": investigation.id, "window": window}
                        children.append(child)
                        batch.results = {"children": children}
                        session.commit()
                    child_job = session.get(Job, child["job_id"])
                    child_run = session.get(AnalysisRun, child["run_id"])
                    if child_run.status not in {"completed", "insufficient_evidence"}:
                        if child_job.state == "failed":
                            child_job.state = "queued"; session.commit()
                        analyze.run(child["job_id"])
                        session.expire_all()
                        child_run = session.get(AnalysisRun, child["run_id"])
                        if child_run.status not in {"completed", "insufficient_evidence"}:
                            raise RuntimeError(f"City child analysis {child_run.id} did not complete; retry preserves completed blocks")
                progress(job_id, "merge_city", .9)
                working = root / "mask.working.tif"
                with rasterio.open(working, "w", driver="GTiff", count=1, dtype="uint8", width=grid["width"], height=grid["height"], crs=grid["crs"], transform=Affine(*grid["transform"]), nodata=255, tiled=True, compress="deflate", BIGTIFF="IF_SAFER") as output:
                    for child in children:
                        row = session.get(AnalysisRun, child["run_id"])
                        window = child["window"]
                        pixels = np.full((window["height"], window["width"]), 255, dtype="uint8")
                        if row.status == "completed":
                            with rasterio.open(row.result_path) as source:
                                pixels = project_core_mask(source, window)
                            left = read_scene(session, spec["before_observation_id"], Affine(*window["transform"]), pixels.shape, grid["crs"])
                            right = read_scene(session, spec["after_observation_id"], Affine(*window["transform"]), pixels.shape, grid["crs"])
                            pixels[~(clear_pixels(left) & clear_pixels(right))] = 255
                        from rasterio.features import rasterize
                        inside = rasterize([(project(shape(geometry), "EPSG:4326", grid["crs"]), 1)], out_shape=pixels.shape, transform=Affine(*window["transform"]), fill=0).astype(bool)
                        pixels[~inside] = 255
                        output.write(pixels, 1, window=Window(window["col"], window["row"], window["width"], window["height"]))
                mask = root / "change-mask.tif"
                raster_copy(working, mask, driver="COG", compress="DEFLATE", overview_resampling="nearest", BIGTIFF="IF_SAFER")
                working.unlink()
                with rasterio.open(mask) as city_mask:
                    valid_pixels = sum(int(np.count_nonzero(city_mask.read(1, window=window) != 255)) for _, window in city_mask.block_windows(1))
                rows = session.scalars(select(Candidate).where(Candidate.run_id.in_([c["run_id"] for c in children]))).all()
                # Merge connected changes across block seams without silently truncating candidates.
                geometries = [project(to_shape(c.geometry), "EPSG:4326", grid["crs"]) for c in rows]
                merged = unary_union(geometries)
                polygons = list(merged.geoms) if hasattr(merged, "geoms") else ([merged] if not merged.is_empty else [])
                features = []
                for index, polygon in enumerate(polygons):
                    if polygon.area < 900:
                        continue
                    members = [c for c, geom in zip(rows, geometries) if geom.intersection(polygon).area > 0]
                    predictions = session.scalars(select(CandidatePrediction).where(CandidatePrediction.candidate_id.in_([c.id for c in members]))).all()
                    names = {p.predicted_type for p in predictions}
                    features.append({"type": "Feature", "geometry": mapping(project(polygon, grid["crs"], "EPSG:4326")), "properties": {"id": f"{batch.id}:{index}", "area_m2": polygon.area,
                        "predicted_type": next(iter(names)) if len(names) == 1 else "unknown", "classification_agreement": len(names) == 1,
                        "child_candidate_ids": [c.id for c in members], "child_run_ids": sorted({c.run_id for c in members}), "experimental": True, "policy_version": spec.get("policy_version")}})
                geojson = root / "changes.geojson"
                write_json(geojson, {"type": "FeatureCollection", "features": features})
                batch = session.get(AnalysisBatch, batch.id)
                batch.state = "completed"
                batch.results = {"children": children, "candidate_count": len(features), "valid_area_km2": valid_pixels * .0001, "insufficient_blocks": sum(session.get(AnalysisRun, c["run_id"]).status == "insufficient_evidence" for c in children), "artifacts": [{"path": p.relative_to(storage_root()).as_posix(), "sha256": digest_file(p)} for p in (mask, geojson)], "provenance": {"dataset_id": dataset.id, "observations": spec, "grid": grid, "halo_pixels": 128}}
                write_json(root / "provenance.json", batch.results)
                job = session.get(Job, job_id)
                job.state, job.stage, job.progress = "completed", "city_complete", 1
                session.commit()
        except Exception as exc:
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                session.get(AnalysisBatch, job.target_id).state = "failed"
                job.state, job.error = "failed", str(exc)[:1500]
                session.commit()
