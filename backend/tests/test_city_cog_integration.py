"""Real database registration and shared reader with a deterministic GEE transport."""
import os
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine
from shapely.geometry import box, mapping
from sqlalchemy import select

from app.models import Dataset, DatasetScene, Job, Observation, Scene, PatchObservation, DatasetPatch, DownloadUnit
from app.services.raster import read_scene, ALL_BANDS
from app.services.dataset_utils import digest_file
from app.services.dataset_bundle import create_bundle, inspect_bundle
from app.workers import dataset_tasks
from tests.test_city_integration import city_env

pytestmark = pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="Requires local PostGIS")


class FakeAcquisitions:
    calls = 0
    fail_once = False
    def inventory(self, geometry, interval):
        for key, cloud in (("datatake-clear", 1), ("datatake-cloudy", 100), ("datatake-incomplete", 0)):
            for granule in ("west", "east"):
                yield {"asset_id": f"COPERNICUS/S2_SR_HARMONIZED/{key}-{granule}",
                       "timestamp": "2024-01-01T05:00:00+00:00", "observation_key": key,
                       "footprint": geometry, "cloud_pct": cloud,
                       "raw": {"id": f"{key}-{granule}"}}

    def acquisition_quality(self, asset_ids, geometry, crs, grid):
        return {"valid_fraction": 0.5 if "incomplete" in asset_ids[0] else 1.0,
                "clear_fraction": 0.0 if "cloudy" in asset_ids[0] else 1.0}

    def download_acquisition(self, asset_ids, geometry, crs, window, destination):
        type(self).calls += 1
        if type(self).fail_once and type(self).calls == 2:
            raise RuntimeError("simulated network failure")
        values = np.full((7, window["height"], window["width"]), .2, dtype="float32")
        values[3] = .4
        values[6] = 4
        with rasterio.open(destination, "w", driver="GTiff", count=7, width=window["width"],
                           height=window["height"], dtype="float32", crs=crs,
                           transform=Affine(*window["transform"]), nodata=-9999) as dst:
            dst.write(values)


def test_multiband_import_and_rejected_inventory(city_env, monkeypatch):
    client, factory, app, user, reviewer, root = city_env
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "acquisition_window", 128)
    monkeypatch.setattr(dataset_tasks, "GEEProvider", FakeAcquisitions)
    FakeAcquisitions.calls, FakeAcquisitions.fail_once = 0, True
    project = client.post("/api/v1/projects", json={"name": "COG integration"}).json()["id"]
    geometry = mapping(box(77.411, 23.211, 77.438, 23.238))
    planned = client.post(f"/api/v1/projects/{project}/dataset-plans", json={
        "city": {"name": "Bhopal fixture", "country_code": "in"}, "geometry": geometry,
        "start_date": "2023-09-29", "end_date": "2026-09-29", "format": "surag-city-cog-v1"}).json()
    dataset_tasks.plan_dataset.run(planned["job_id"])
    with factory() as session:
        dataset = session.get(Dataset, planned["dataset_id"])
        assert dataset.plan["peak_disk"]["peak_bytes"] > dataset.plan["peak_disk"]["all_scenes_bytes"]
        job = Job(requested_by=user.id, kind="dataset_import", target_id=dataset.id,
                  state="queued", stage="queued", progress=0)
        session.add(job); session.commit()
        job_id = job.id
    dataset_tasks.import_dataset.run(job_id)
    with factory() as session:
        assert session.get(Job, job_id).state == "failed"
        job = session.get(Job, job_id)
        job.state = "queued"
        session.get(Dataset, planned["dataset_id"]).state = "queued"
        session.commit()
    dataset_tasks.import_dataset.run(job_id)
    calls_after_resume = FakeAcquisitions.calls
    with factory() as session:
        session.get(Job, job_id).state = "queued"
        session.commit()
    dataset_tasks.import_dataset.run(job_id)
    assert FakeAcquisitions.calls == calls_after_resume
    with factory() as session:
        dataset = session.get(Dataset, planned["dataset_id"])
        assert dataset.state == "ready"
        unit_count = len(session.scalars(select(DownloadUnit).where(DownloadUnit.dataset_id == dataset.id, DownloadUnit.state == "verified")).all())
        assert FakeAcquisitions.calls == unit_count + 1
        sources = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset.id)).all()
        assert len(sources) == 6 and sorted(s.state for s in sources) == ["ready", "ready", "rejected", "rejected", "rejected", "rejected"]
        assert {s.metadata_json.get("rejection_reason") for s in sources if s.state == "rejected"} == {"incomplete_coverage", "insufficient_clear_valid_pixels"}
        observation = session.scalar(select(Observation).where(Observation.dataset_id == dataset.id))
        scene = session.get(Scene, observation.id)
        cog = scene.manifest["multiband_cog"]
        from app.core.storage import resolve_storage_path
        path = resolve_storage_path(cog["path"])
        assert digest_file(path) == cog["sha256"]
        with rasterio.open(path) as src:
            assert src.descriptions == ALL_BANDS
            grid = dataset.request["grid"]
            values = read_scene(session, scene.id, Affine(*grid["transform"]), (256, 256), grid["crs"])
            assert np.nanmedian(values["B08"]) == pytest.approx(.4)
            assert np.median(values["SCL"]) == 4
        bundle = create_bundle(session, dataset.id)
        manifest, _ = inspect_bundle(bundle)
        assert manifest["scenes"][0]["manifest"]["multiband_cog"]["sha256"] == cog["sha256"]
        tile = session.scalar(select(PatchObservation).join(DatasetPatch).where(DatasetPatch.dataset_id == dataset.id))
        response = client.get(f"/api/v1/datasets/{dataset.id}/tiles/{tile.id}/export")
        assert response.status_code == 200, response.text[:200] if response.status_code != 200 else ""
        with ZipFile(BytesIO(response.content)) as archive:
            assert set(archive.namelist()) == {"tile.tif", "metadata.json"}
            import json
            details = json.loads(archive.read("metadata.json"))
            assert details["parent_sha256"] == cog["sha256"]
            assert details["source_asset_ids"] == scene.manifest["source_asset_ids"]
