"""Known-raster end-to-end check using the migrated local PostGIS database."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pyproj import Transformer
import rasterio
from rasterio.transform import from_origin
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import get_sync_db_session, get_sync_session_factory
from app.main import create_app
from app.workers import analysis_tasks, evaluation_tasks, export_tasks, tasks
from app.api.v1 import analysis as analysis_api, evaluation as evaluation_api, exports as exports_api, imagery as imagery_api
from app.api.v1.auth import current_user
from app.models import AnalysisRun, CandidatePrediction, DecisionPolicy, ModelArtifact, User

pytestmark = pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="Set RUN_DB_TESTS=1 against a migrated local database")


def _write_bands(inbox: Path, name: str, changed: bool):
    folder = inbox / name
    folder.mkdir(parents=True)
    assets = {}
    for band in ("B02", "B03", "B04", "B08", "B11", "B12", "SCL"):
        resolution = 10 if band in {"B02", "B03", "B04", "B08"} else 20
        size = 100 if resolution == 10 else 50
        initial = {"B02": 500, "B03": 1000, "B04": 1000, "B08": 4000, "B11": 1000, "B12": 800, "SCL": 4}[band]
        array = np.full((size, size), initial, dtype="uint16" if band != "SCL" else "uint8")
        if changed and band == "B08":
            array[40:52, 40:52] = 1000
        path = folder / f"{band}.tif"
        with rasterio.open(path, "w", driver="GTiff", height=size, width=size, count=1, dtype=array.dtype, crs="EPSG:32643", transform=from_origin(300000, 2110000, resolution, resolution), nodata=0) as output:
            output.write(array, 1)
        assets[band] = f"{name}/{band}.tif"
    return assets


def test_ingest_analyze_review_and_export(monkeypatch):
    engine = get_sync_session_factory().kw["bind"]
    original_storage = get_settings().storage_root
    with TemporaryDirectory() as tmp, engine.connect() as connection:
        get_settings().storage_root = tmp
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
        app = create_app()
        def test_session():
            with factory() as session:
                yield session
        app.dependency_overrides[get_sync_db_session] = test_session
        with factory() as session:
            test_user = User(email="pipeline@example.org", password_hash="test-only")
            session.add(test_user)
            session.commit()
        app.dependency_overrides[current_user] = lambda: test_user
        monkeypatch.setattr(imagery_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(analysis_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(evaluation_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(exports_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(tasks, "get_sync_session_factory", lambda: factory)
        monkeypatch.setattr(analysis_tasks, "get_sync_session_factory", lambda: factory)
        monkeypatch.setattr(evaluation_tasks, "get_sync_session_factory", lambda: factory)
        monkeypatch.setattr(export_tasks, "get_sync_session_factory", lambda: factory)
        try:
            inbox = Path(tmp) / "inbox"
            first_assets = _write_bands(inbox, "before", False)
            second_assets = _write_bands(inbox, "after", True)
            to_lonlat = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform
            vertices = [(300050, 2109950), (300950, 2109950), (300950, 2109050), (300050, 2109050), (300050, 2109950)]
            geometry = {"type": "Polygon", "coordinates": [[list(to_lonlat(x, y)) for x, y in vertices]]}
            with TestClient(app) as client:
                project_id = client.post("/api/v1/projects", json={"name": "Pipeline pilot"}).json()["id"]
                aoi_response = client.post(f"/api/v1/projects/{project_id}/aois", json={"name": "Synthetic AOI", "geometry": geometry})
                assert aoi_response.status_code == 201, aoi_response.text
                aoi_id = aoi_response.json()["id"]
                investigation_id = client.post(f"/api/v1/projects/{project_id}/investigations", json={"name": "Known change", "query": "change", "aoi_id": aoi_id}).json()["id"]
                scene_ids = []
                for label, assets, date in (("before", first_assets, "2024-02-01T10:00:00Z"), ("after", second_assets, "2025-02-01T10:00:00Z")):
                    response = client.post("/api/v1/ingestions", json={"source_id": label, "acquisition_time": date, "assets": assets})
                    assert response.status_code == 202, response.text
                    tasks.ingest(response.json()["job_id"])
                    assert client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()["state"] == "completed"
                    scene_ids.append(response.json()["scene_id"])
                listed_ids = {scene["id"] for scene in client.get(f"/api/v1/scenes?project_id={project_id}&aoi_id={aoi_id}").json()}
                assert set(scene_ids).issubset(listed_ids)
                site_vertices = [(300400, 2109600), (300520, 2109600), (300520, 2109480), (300400, 2109480), (300400, 2109600)]
                site_geometry = {"type": "Polygon", "coordinates": [[list(to_lonlat(x, y)) for x, y in site_vertices]]}
                reference = {"name": "Reviewed construction", "aoi_id": aoi_id, "before_scene_id": scene_ids[0], "after_scene_id": scene_ids[1], "split": "holdout", "coverage": geometry, "labels": {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": site_geometry, "properties": {"site_id": "site-1", "change_type": "construction", "annotator": "Analyst A", "reviewer": "Analyst B"}}]}, "source": "independent synthetic review", "license": "test-only"}
                imported = client.post(f"/api/v1/projects/{project_id}/reference-sets", json=reference)
                assert imported.status_code == 201, imported.text
                assert imported.json()["locked"] and imported.json()["site_count"] == 1
                assert client.get(f"/api/v1/reference-sets/{imported.json()['id']}").json()["sites"][0]["site_id"] == "site-1"
                overlapping = client.post(f"/api/v1/projects/{project_id}/reference-sets", json={**reference, "split": "train"})
                assert overlapping.status_code == 422
                created = client.post("/api/v1/analyses", json={"investigation_id": investigation_id, "before_scene_id": scene_ids[0], "after_scene_id": scene_ids[1]})
                assert created.status_code == 202, created.text
                analysis_tasks.analyze(created.json()["job_id"])
                run_id = created.json()["analysis_id"]
                assert client.get(f"/api/v1/analyses/{run_id}").json()["status"] == "completed"
                candidates = client.get(f"/api/v1/analyses/{run_id}/candidates").json()
                assert candidates and candidates[0]["change_score"] > 0.2
                assert client.get(f"/api/v1/analyses/{run_id}/change-mask").status_code == 200
                assert client.get(f"/api/v1/analyses/{run_id}/mask-preview.png").headers["content-type"] == "image/png"
                for layer in ("before", "after", "mask"):
                    evidence = client.get(f"/api/v1/candidates/{candidates[0]['id']}/evidence.png?layer={layer}")
                    assert evidence.status_code == 200 and evidence.headers["content-type"] == "image/png"
                decision = client.post(f"/api/v1/candidates/{candidates[0]['id']}/reviews", json={"decision": "confirm", "reason": "Known change", "change_type": "construction", "expected_revision": candidates[0]["revision"]})
                assert decision.status_code == 201, decision.text
                assert decision.json()["revision"] == 1
                stale = client.post(f"/api/v1/candidates/{candidates[0]['id']}/reviews", json={"decision": "reject", "reason": "Stale decision", "expected_revision": 0})
                assert stale.status_code == 409
                assert client.get(f"/api/v1/candidates/{candidates[0]['id']}/reviews").json()[0]["decision"] == "confirm"
                rejected = client.post(f"/api/v1/candidates/{candidates[0]['id']}/reviews", json={"decision": "reject", "reason": "Evidence does not support this change", "expected_revision": 1})
                assert rejected.status_code == 201, rejected.text
                refreshed = client.get(f"/api/v1/analyses/{run_id}/candidates").json()[0]
                assert refreshed["review_status"] == "reject" and refreshed["revision"] == 2
                with factory() as session:
                    synthetic_run = session.get(AnalysisRun, run_id)
                    synthetic_run.parameters = {**synthetic_run.parameters, "policy_version": "test-policy"}
                    for kind in ("change_detector", "change_classifier"):
                        session.add(ModelArtifact(version=f"test-{kind}", kind=kind, storage_path="test-only", checksum_sha256="0" * 64, metadata_json={"test": True}, status="experimental"))
                    session.flush()
                    session.add(DecisionPolicy(version="test-policy", detector_version="test-change_detector", classifier_version="test-change_classifier", class_thresholds={name: 0.9 for name in ("construction", "clearance", "water_variation", "road_development")}, parameters={"test": True}, status="experimental"))
                    for index, candidate in enumerate(candidates):
                        session.add(CandidatePrediction(candidate_id=candidate["id"], detector_version="test-change_detector", classifier_version="test-change_classifier", policy_version="test-policy", predicted_type="construction" if index == 0 else "unknown", class_probabilities={"construction": 0.95 if index == 0 else 0.1}, decision_bucket="high_priority" if index == 0 else "suppressed", rank_score=0.95 if index == 0 else 0.1, evidence={}))
                    session.commit()
                evaluation = client.post("/api/v1/evaluations", json={"reference_set_id": imported.json()["id"], "analysis_run_id": run_id, "policy_version": "test-policy"})
                assert evaluation.status_code == 202, evaluation.text
                evaluation_tasks.evaluate(evaluation.json()["job_id"])
                report = client.get(f"/api/v1/evaluations/{evaluation.json()['evaluation_id']}").json()["report"]
                assert report["reference_split"] == "holdout" and report["release_gate_passed"] is False
                assert client.post("/api/v1/evaluations", json={"reference_set_id": imported.json()["id"], "analysis_run_id": run_id, "policy_version": "test-policy"}).status_code == 409
                export = client.get(f"/api/v1/analyses/{run_id}/export.geojson")
                assert export.status_code == 200 and len(export.json()["features"]) >= 1
                bundle_response = client.post(f"/api/v1/analyses/{run_id}/exports")
                assert bundle_response.status_code == 202, bundle_response.text
                export_tasks.export(bundle_response.json()["job_id"])
                bundle_id = bundle_response.json()["export_id"]
                bundle = client.get(f"/api/v1/exports/{bundle_id}").json()
                assert bundle["status"] == "completed" and len(bundle["checksum_sha256"]) == 64
                from io import BytesIO
                from zipfile import ZipFile
                from hashlib import sha256
                with ZipFile(BytesIO(client.get(f"/api/v1/exports/{bundle_id}/download").content)) as archive:
                    assert {"change-mask.cog.tif", "candidates.geojson", "report.pdf", "provenance.json"} == set(archive.namelist())
                    for name, item in bundle["manifest"]["members"].items():
                        assert sha256(archive.read(name)).hexdigest() == item["sha256"]
                assert client.get(f"/api/v1/analyses/{run_id}/provenance").json()["scenes"][0]["bands"]
                if os.getenv("RUN_ML_TESTS") == "1":
                    import torch
                    from app.services.change_model import RegionClassifier, SiameseUNet
                    detector, classifier = SiameseUNet(), RegionClassifier()
                    with torch.no_grad():
                        detector.output.weight.zero_()
                        detector.output.bias.fill_(4.0)
                    artifact_paths = {}
                    model_dir = Path(tmp) / "models" / "test"
                    model_dir.mkdir(parents=True)
                    for kind, model in (("detector", detector), ("classifier", classifier)):
                        path = model_dir / f"{kind}.pt"
                        torch.save(model.state_dict(), path)
                        artifact_paths[kind] = path
                    with factory() as session:
                        for kind, path in artifact_paths.items():
                            session.add(ModelArtifact(version=f"test-live-{kind}", kind=f"change_{kind}", storage_path=path.relative_to(Path(tmp)).as_posix(), checksum_sha256=sha256(path.read_bytes()).hexdigest(), metadata_json={"test_only": True}, status="experimental"))
                        session.flush()
                        session.add(DecisionPolicy(version="test-live-policy", detector_version="test-live-detector", classifier_version="test-live-classifier", class_thresholds={name: 0.5 for name in ("construction", "clearance", "water_variation", "road_development")}, parameters={"mask_threshold": 0.5, "minimum_quality": 0.0, "classifier_temperature": 1.0}, status="experimental"))
                        session.commit()
                    live = client.post("/api/v1/analyses", json={"investigation_id": investigation_id, "before_scene_id": scene_ids[0], "after_scene_id": scene_ids[1], "policy_version": "test-live-policy"})
                    assert live.status_code == 202, live.text
                    analysis_tasks.analyze_ml(live.json()["job_id"])
                    assert client.get(f"/api/v1/analyses/{live.json()['analysis_id']}").json()["status"] == "completed"
                    live_candidates = client.get(f"/api/v1/analyses/{live.json()['analysis_id']}/candidates").json()
                    assert live_candidates and all(item["policy_version"] == "test-live-policy" and item["class_probabilities"] for item in live_candidates)
        finally:
            transaction.rollback()
            get_settings().storage_root = original_storage
