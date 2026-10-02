"""Exercise the running API, Redis worker, and real staged imagery; clean up test records."""

from pathlib import Path
import os
import time
from uuid import uuid4

from argon2 import PasswordHasher
from pyproj import Transformer
import httpx
from sqlalchemy import delete

from app.core.database import get_sync_session_factory
from app.models import AnalysisRun, Investigation, Job, Project, Scene, User


def main() -> None:
    api = os.environ.get("SURAG_SMOKE_API", "http://127.0.0.1:8000/api/v1")
    tag = uuid4().hex[:12]
    email, password = f"packaged-smoke-{tag}@example.org", f"smoke-{tag}-password"
    with get_sync_session_factory()() as db:
        user = User(email=email, password_hash=PasswordHasher().hash(password))
        db.add(user)
        db.commit()
        user_id = user.id
    project_id = None
    scene_ids: list[str] = []
    job_ids: list[str] = []
    result_file = None
    try:
        client = httpx.Client()

        def call(method: str, path: str, **kwargs):
            response = client.request(method, api + path, timeout=15, **kwargs)
            response.raise_for_status()
            return response.json()

        call("POST", "/auth/login", json={"email": email, "password": password})
        project_id = call("POST", "/projects", json={"name": "Packaged smoke"})["id"]
        transform = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform
        square = [(301000, 2110500), (302000, 2110500), (302000, 2109500), (301000, 2109500), (301000, 2110500)]
        geometry = {"type": "Polygon", "coordinates": [[list(transform(x, y)) for x, y in square]]}
        aoi_id = call("POST", f"/projects/{project_id}/aois", json={"name": "Pilot", "geometry": geometry})["id"]
        investigation_id = call("POST", f"/projects/{project_id}/investigations", json={"name": "Real imagery", "aoi_id": aoi_id})["id"]

        def wait(job_id: str):
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                job = call("GET", f"/jobs/{job_id}")
                if job["state"] == "completed":
                    return job
                if job["state"] == "failed":
                    raise RuntimeError(f"{job_id}: {job['error']}")
                time.sleep(1)
            raise TimeoutError(f"Job {job_id} timed out")

        storage = Path(os.environ.get("SURAG_SMOKE_STORAGE", "../storage"))
        manifests = sorted((storage / "inbox").glob("*/manifest.json"))
        if len(manifests) < 3:
            raise RuntimeError("Stage three real Sentinel-2 acquisitions first")
        import json
        data = sorted((json.loads(path.read_text()) for path in manifests if "43QCB" in path.parent.name), key=lambda row: row["acquisition_time"])
        if len(data) < 3:
            raise RuntimeError("Stage three genuine acquisitions over the 43QCB pilot")
        selected = [data[0], data[1], data[-1]]
        for index, manifest in enumerate(selected):
            manifest["source_id"] = f"packaged-smoke-{tag}-{index}-{manifest['source_id']}"
            response = call("POST", "/ingestions", json=manifest)
            scene_ids.append(response["scene_id"])
            job_ids.append(response["job_id"])
            wait(response["job_id"])
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if all(call("GET", f"/scenes/{scene_id}/embeddings")["indexed_tiles"] > 0 for scene_id in scene_ids):
                break
            time.sleep(1)
        else:
            raise TimeoutError("Automatic incremental embedding did not finish")
        response = call("POST", "/analyses", json={"investigation_id": investigation_id, "before_scene_id": scene_ids[0], "after_scene_id": scene_ids[2]})
        job_ids.append(response["job_id"])
        wait(response["job_id"])
        run = call("GET", f"/analyses/{response['analysis_id']}")
        candidates = call("GET", f"/analyses/{run['id']}/candidates")
        assert run["status"] == "completed" and run["valid_fraction"] >= 0.8
        assert candidates and all(row["observation_evidence"] for row in candidates)
        assert all(any(evidence["scene_id"] == scene_ids[1] for evidence in row["observation_evidence"]) for row in candidates)
        provenance = call("GET", f"/analyses/{run['id']}/provenance")
        assert len(provenance["candidate_observations"]) == len(candidates)
        assert any(scene["scene_id"] == scene_ids[1] for scene in provenance["scenes"])
        assert client.get(api + f"/analyses/{run['id']}/change-mask", timeout=15).status_code == 200
        result_file = storage / "results" / run["id"] / "change_mask.tif"
        search = call("POST", "/searches", json={"investigation_id": investigation_id, "query": "newly built structures near a river"})
        job_ids.append(search["job_id"])
        wait(search["job_id"])
        retrieved = call("GET", f"/searches/{search['search_id']}")
        assert retrieved["status"] == "completed" and retrieved["results"]
        ranked = call("GET", f"/analyses/{run['id']}/candidates?search_id={search['search_id']}")
        assert len(ranked) == len(candidates) and any(row["semantic_similarity"] is not None for row in ranked)
        assert all(row["rank_method"] == "experimental-reciprocal-rank-v1" for row in ranked)
        reviewed = call("POST", f"/candidates/{candidates[0]['id']}/reviews", json={"decision": "needs_more_info", "reason": "Packaged offline workflow check", "expected_revision": candidates[0]["revision"]})
        assert reviewed["revision"] == candidates[0]["revision"] + 1
        bundle = call("POST", f"/analyses/{run['id']}/exports")
        job_ids.append(bundle["job_id"])
        wait(bundle["job_id"])
        exported = call("GET", f"/exports/{bundle['export_id']}")
        assert exported["status"] == "completed" and len(exported["checksum_sha256"]) == 64
        assert client.get(api + f"/exports/{bundle['export_id']}/download", timeout=30).status_code == 200
        print(f"Packaged workflow passed: valid_fraction={run['valid_fraction']:.3f}, candidates={len(candidates)}, semantic_hits={len(retrieved['results'])}, ranked={len(ranked)}")
    finally:
        with get_sync_session_factory()() as db:
            from app.models import ExportBundle
            if project_id:
                run_ids = [row.id for row in db.query(AnalysisRun).join(Investigation).filter(Investigation.project_id == project_id).all()]
                if run_ids:
                    db.execute(delete(ExportBundle).where(ExportBundle.analysis_run_id.in_(run_ids)))
            if project_id:
                project = db.get(Project, project_id)
                if project:
                    db.delete(project)
                    db.flush()
            db.execute(delete(Job).where(Job.requested_by == user_id))
            for scene_id in scene_ids:
                scene = db.get(Scene, scene_id)
                if scene:
                    db.delete(scene)
            user = db.get(User, user_id)
            if user:
                db.delete(user)
            db.commit()
        if result_file and result_file.is_file():
            result_file.unlink()
            result_file.parent.rmdir()


if __name__ == "__main__":
    main()
