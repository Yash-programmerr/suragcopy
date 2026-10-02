"""Opt-in real Sentinel-2 smoke; leaves the developer database untouched."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pyproj import Transformer
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.v1 import analysis as analysis_api, imagery as imagery_api, semantic as semantic_api
from app.api.v1.auth import current_user
from app.core.config import get_settings
from app.core.database import get_sync_db_session, get_sync_session_factory
from app.main import create_app
from app.models import AreaOfInterest, SceneEmbedding, User
from app.services.embedding_index import index_scene
from app.services.retrieval import search_tiles
from app.services.semantic import MODEL_VERSION
from app.workers import analysis_tasks, semantic_tasks, tasks

pytestmark = pytest.mark.skipif(os.getenv("RUN_REAL_SCENE_TESTS") != "1", reason="Requires locally staged real Sentinel-2 scenes")


def test_staged_scene_pair(monkeypatch):
    root = Path(get_settings().storage_root).resolve()
    manifests = sorted((root / "inbox").glob("*/manifest.json"))
    assert len(manifests) >= 2, "Stage two Sentinel-2 acquisitions first"
    data = sorted((json.loads(p.read_text()) for p in manifests if "43QCB" in p.parent.name), key=lambda row: row["acquisition_time"])
    assert len(data) >= 2, "Stage two acquisitions over the 43QCB pilot"
    engine = get_sync_session_factory().kw["bind"]
    with TemporaryDirectory() as result_dir, engine.connect() as connection:
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
        app = create_app()

        def test_session():
            with factory() as session:
                yield session

        app.dependency_overrides[get_sync_db_session] = test_session
        with factory() as session:
            test_user = User(email="real-scene-test@example.org", password_hash="test-only")
            session.add(test_user)
            session.commit()
        app.dependency_overrides[current_user] = lambda: test_user
        monkeypatch.setattr(imagery_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(analysis_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(semantic_api, "dispatch", lambda *_args: None)
        monkeypatch.setattr(tasks, "get_sync_session_factory", lambda: factory)
        monkeypatch.setattr(analysis_tasks, "get_sync_session_factory", lambda: factory)
        monkeypatch.setattr(semantic_tasks, "get_sync_session_factory", lambda: factory)
        # Keep read-only staged rasters in place; derived output is temporary.
        monkeypatch.setattr(analysis_tasks, "storage_root", lambda: Path(result_dir))
        try:
            to_lonlat = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform
            square = [(301000, 2110500), (302000, 2110500), (302000, 2109500), (301000, 2109500), (301000, 2110500)]
            geometry = {"type": "Polygon", "coordinates": [[list(to_lonlat(x, y)) for x, y in square]]}
            with TestClient(app) as client:
                project_id = client.post("/api/v1/projects", json={"name": "Real scene smoke"}).json()["id"]
                aoi = client.post(f"/api/v1/projects/{project_id}/aois", json={"name": "Maharashtra pilot", "geometry": geometry})
                assert aoi.status_code == 201, aoi.text
                investigation_id = client.post(f"/api/v1/projects/{project_id}/investigations", json={"name": "Real pair", "aoi_id": aoi.json()["id"]}).json()["id"]
                scenes = []
                for manifest in data[:2]:
                    staged = {**manifest, "source_id": f"test-{uuid4().hex}-{manifest['source_id']}"}
                    response = client.post("/api/v1/ingestions", json=staged)
                    assert response.status_code == 202, response.text
                    tasks.ingest(response.json()["job_id"])
                    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
                    assert job["state"] == "completed", job
                    scenes.append(response.json()["scene_id"])
                class TestEncoder:
                    model_version = MODEL_VERSION

                    def encode_image(self, image):
                        vector = np.zeros(512, dtype="float32")
                        vector[0] = 1
                        return vector

                    def encode_text(self, query):
                        vector = np.zeros(512, dtype="float32")
                        vector[0] = 1
                        return vector

                with factory() as session:
                    assert index_scene(session, scenes[0], TestEncoder()) > 0
                    assert index_scene(session, scenes[0], TestEncoder()) == 0
                    aoi = session.get(AreaOfInterest, aoi.json()["id"])
                    hits = session.scalars(select(SceneEmbedding).where(
                        SceneEmbedding.scene_id == scenes[0],
                        func.ST_Intersects(SceneEmbedding.footprint, aoi.geometry),
                    )).all()
                    assert hits and all(hit.embedding.shape == (512,) for hit in hits)
                    query_vector = np.zeros(512, dtype="float32")
                    query_vector[0] = 1
                    matches = search_tiles(session, aoi=aoi, vector=query_vector, model_version=MODEL_VERSION)
                    test_matches = [match for match in matches if match["scene_id"] == scenes[0]]
                    assert test_matches
                    assert all(abs(match["similarity"] - 1) < 1e-5 for match in test_matches)
                monkeypatch.setattr(semantic_tasks, "get_encoder", lambda: TestEncoder())
                search = client.post("/api/v1/searches", json={"investigation_id": investigation_id, "query": "built-up area"})
                assert search.status_code == 202, search.text
                semantic_tasks.search(search.json()["job_id"])
                search_result = client.get(f"/api/v1/searches/{search.json()['search_id']}").json()
                assert search_result["status"] == "completed" and search_result["results"]
                response = client.post("/api/v1/analyses", json={"investigation_id": investigation_id, "before_scene_id": scenes[0], "after_scene_id": scenes[1]})
                assert response.status_code == 202, response.text
                analysis_tasks.analyze(response.json()["job_id"])
                job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
                assert job["state"] == "completed", job
                run = client.get(f"/api/v1/analyses/{response.json()['analysis_id']}").json()
                assert run["status"] == "completed", run
                assert run["valid_fraction"] >= 0.8, run
                print(f"Real pair valid fraction: {run['valid_fraction']:.3f}")
                candidates = client.get(f"/api/v1/analyses/{run['id']}/candidates").json()
                print(f"Experimental candidates: {len(candidates)}")
        finally:
            transaction.rollback()
