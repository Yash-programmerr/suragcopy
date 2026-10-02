"""Project-owned datasets and asynchronous acquisition controls."""
from datetime import date
from pathlib import Path
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _project
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError, ConflictError
from app.core.storage import storage_root, resolve_storage_path
from app.models import Dataset, DatasetVersion, DatasetScene, DatasetPatch, PatchObservation, TemporalPair, Observation, Job, User, Scene, Project, ProjectReviewer, ReferenceSet, ReferenceSite, AnalysisBatch
from app.services.dataset_utils import dates, identity, PREPROCESSING, valid_city, ensure_space
from app.services.raster import grid_spec
from app.workers.tasks import dispatch

router = APIRouter(tags=["datasets"])


def owned_dataset(session, dataset_id, user, review=False):
    row = session.get(Dataset, dataset_id)
    if not row:
        raise NotFoundError("Dataset not found")
    project = session.get(Project, row.project_id)
    if project.owner_id != user.id and not (review and session.get(ProjectReviewer, (row.project_id, user.id))):
        raise NotFoundError("Dataset not found")
    return row


def queue_job(session, user_id, kind, target_id):
    job = Job(requested_by=user_id, kind=kind, target_id=target_id, state="queued", stage="queued", progress=0)
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, kind)
    except Exception:
        pass  # Existing periodic dispatcher picks up the committed job.
    return job


def serialize(session, dataset):
    job = session.scalar(select(Job).where(Job.target_id == dataset.id).order_by(Job.created_at.desc()))
    versions = session.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id).order_by(DatasetVersion.created_at.desc())).all()
    from app.services.dataset_bundle import dataset_references
    references = dataset_references(session, dataset.id)
    classes = set(session.scalars(select(ReferenceSite.change_type).where(ReferenceSite.reference_set_id.in_([r.id for r in references if r.split == "train"]))).all()) if references else set()
    local_scenes = session.scalar(select(func.count()).select_from(DatasetScene).where(DatasetScene.dataset_id == dataset.id, DatasetScene.state == "ready")) or 0
    summary = dataset.summary | {"scenes": local_scenes, "training_ready": {"construction", "clearance", "water_variation", "road_development"}.issubset(classes), "reviewed_reference_sets": len(references)}
    return {"id": dataset.id, "project_id": dataset.project_id, "name": dataset.name, "state": dataset.state, "request": dataset.request, "plan": dataset.plan, "summary": summary,
            "version_id": versions[0].id if versions else None,
            "job": {"id": job.id, "kind": job.kind, "state": job.state, "stage": job.stage, "progress": job.progress, "error": job.error} if job else None}


class CitySearch(BaseModel):
    city: str = Field(min_length=2, max_length=200)


@router.post("/cities/resolve")
def resolve_city(data: CitySearch, user: User = Depends(current_user)):
    from app.services.gee_provider import Geocoder
    try:
        return Geocoder().resolve(data.city)
    except Exception as exc:
        raise ValidationAppError(f"City search unavailable: {type(exc).__name__}. Check network and Redis connection.") from exc


class PlanInput(BaseModel):
    city: dict[str, Any]
    geometry: dict[str, Any]
    start_date: date | None = None
    end_date: date | None = None
    format: Literal["legacy", "surag-city-cog-v1"] = "legacy"


@router.post("/projects/{project_id}/dataset-plans", status_code=202)
def create_plan(project_id: str, data: PlanInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    from app.core.config import get_settings
    if not get_settings().gee_project:
        raise ValidationAppError("GEE_SETUP_REQUIRED: set GEE_PROJECT and start the authenticated acquisition worker before planning a city import")
    try:
        region, interval = valid_city(data.geometry), dates(data.start_date, data.end_date)
        if data.city.get("country_code") != "in":
            raise ValueError("Select an India city search result")
    except (ValueError, KeyError, TypeError) as exc:
        raise ValidationAppError(str(exc)) from exc
    grid = grid_spec(region)
    preprocessing = PREPROCESSING | {"version": data.format, "tiff_bands": ["B02", "B03", "B04", "B08", "B11", "B12", "SCL"]} if data.format != "legacy" else PREPROCESSING
    request = {"city": data.city, "geometry": data.geometry, "interval": interval, "grid": grid, "preprocessing": preprocessing,
               "format": data.format}
    row = Dataset(project_id=project_id, name=str(data.city.get("name", "India city"))[:200], request=request, state="planning")
    session.add(row)
    session.flush()
    job = queue_job(session, user.id, "dataset_plan", row.id)
    return {"dataset_id": row.id, "job_id": job.id, "status": "queued"}


class ImportInput(BaseModel):
    dataset_id: str
    plan_hash: str


@router.post("/projects/{project_id}/datasets/import-gee", status_code=202)
def start_import(project_id: str, data: ImportInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    dataset = owned_dataset(session, data.dataset_id, user)
    if dataset.project_id != project_id or dataset.state != "planned" or dataset.plan.get("request_hash") != data.plan_hash:
        raise ConflictError("Import requires the current completed dataset plan")
    if dataset.plan.get("source_count", 0) == 0:
        raise ValidationAppError("No source scenes exist in this interval")
    competing = session.scalar(select(Job).where(Job.kind == "dataset_import", Job.state.in_(["queued", "running"]), Job.target_id != dataset.id))
    if competing:
        raise ConflictError("Another city import is active; pause or finish it first")
    root = storage_root()
    root.mkdir(parents=True, exist_ok=True)
    try:
        ensure_space(root, (dataset.plan.get("peak_disk") or {}).get("peak_bytes", 0))
    except RuntimeError as exc:
        raise ValidationAppError(str(exc)) from exc
    dataset.state = "queued"
    job = queue_job(session, user.id, "dataset_import", dataset.id)
    return {"dataset_id": dataset.id, "job_id": job.id, "status": "queued"}


@router.get("/projects/{project_id}/datasets")
def list_datasets(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    return [serialize(session, d) for d in session.scalars(select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.created_at.desc())).all()]


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return serialize(session, owned_dataset(session, dataset_id, user, review=True))


@router.post("/datasets/{dataset_id}/pause", status_code=202)
@router.post("/datasets/{dataset_id}/resume", status_code=202)
@router.post("/datasets/{dataset_id}/retry", status_code=202)
@router.post("/datasets/{dataset_id}/cancel", status_code=202)
@router.post("/datasets/{dataset_id}/bundles", status_code=202)
def dataset_action(dataset_id: str, request: Request, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    action = request.url.path.rsplit("/", 1)[-1]
    dataset = owned_dataset(session, dataset_id, user)
    if action == "bundles":
        if dataset.state != "ready":
            raise ValidationAppError("Complete the dataset before exporting")
        job = queue_job(session, user.id, "dataset_bundle", dataset.id)
        return {"job_id": job.id, "status": job.state}
    job = session.scalar(select(Job).where(Job.target_id == dataset.id, Job.kind.in_(["dataset_plan", "dataset_import"])).order_by(Job.created_at.desc()).with_for_update())
    if not job:
        raise NotFoundError("Acquisition job not found")
    if action in {"pause", "cancel"}:
        if job.state not in {"queued", "running", "paused", "failed"}:
            raise ConflictError("This acquisition is already finished")
        job.state = dataset.state = "paused" if action == "pause" else "cancelled"
        session.commit()
    else:
        if job.state not in {"paused", "failed", "cancelled", "partial"}:
            raise ConflictError("Only paused or interrupted acquisitions can resume")
        if job.kind == "dataset_import" and session.scalar(select(Job).where(Job.kind == "dataset_import", Job.state.in_(["queued", "running"]), Job.id != job.id)):
            raise ConflictError("Another city import is active; pause or finish it first")
        job.state, job.error, dataset.state = "queued", None, "queued"
        session.commit()
        try:
            dispatch(job.id, job.kind)
        except Exception:
            pass
    return {"job_id": job.id, "status": job.state}


@router.get("/datasets/{dataset_id}/manifest")
def manifest(dataset_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user)
    version = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.created_at.desc()))
    if not version:
        raise NotFoundError("No frozen dataset version yet")
    return {"version_id": version.id, "sha256": version.checksum, "manifest": version.manifest}


@router.get("/datasets/{dataset_id}/scenes")
def scenes(dataset_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    query = select(DatasetScene).where(DatasetScene.dataset_id == dataset_id)
    rows = session.scalars(query.order_by(DatasetScene.asset_id).offset(offset).limit(limit)).all()
    return {"total": session.scalar(select(func.count()).select_from(query.subquery())), "items": [{"id": r.id, "asset_id": r.asset_id, "scene_id": r.scene_id, "state": r.state, "metadata": r.metadata_json} for r in rows]}


@router.get("/datasets/{dataset_id}/observations")
def observations(dataset_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    return [{"id": s.id, "acquisition_time": s.acquisition_time, "manifest": s.manifest} for s in session.scalars(select(Scene).join(Observation, Observation.id == Scene.id).where(Observation.dataset_id == dataset_id).order_by(Scene.acquisition_time))]


@router.get("/datasets/{dataset_id}/tiles/{tile_id}/export")
def export_selected_tile(dataset_id: str, tile_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    """Return one selected tile and lineage together without persisting tile copies."""
    owned_dataset(session, dataset_id, user, review=True)
    tile = session.get(PatchObservation, tile_id)
    if not tile or session.get(DatasetPatch, tile.patch_id).dataset_id != dataset_id:
        raise NotFoundError("Tile not found in this dataset")
    scene = session.get(Scene, tile.observation_id)
    cog = scene.manifest.get("multiband_cog")
    if not cog:
        raise ValidationAppError("Selected tile has no city COG parent")
    from app.services.city_cog import export_tile
    from app.services.dataset_utils import digest_file
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile, ZIP_STORED
    from io import BytesIO
    parent = resolve_storage_path(cog["path"])
    if digest_file(parent) != cog["sha256"] or digest_file(resolve_storage_path(cog["sidecar"])) != cog["sidecar_sha256"]:
        raise ValidationAppError("Parent COG or sidecar checksum mismatch")
    with TemporaryDirectory(dir=storage_root()) as temporary:
        details = tile.details
        version = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.created_at.desc()))
        parent_metadata = json.loads(resolve_storage_path(cog["sidecar"]).read_text(encoding="utf-8"))
        export_tile(parent, details["window"][1] // 224, details["window"][0] // 224, temporary,
                    {"tile_id": tile.id, "dataset_id": dataset_id, "observation_id": scene.id,
                     "acquisition_time": scene.acquisition_time.isoformat(), "source_asset_ids": scene.manifest["source_asset_ids"],
                     "clear_valid_fraction": details.get("clear_valid_fraction", details["clear_fraction"]), "footprint": details["footprint"],
                     "dataset_version_id": version.id if version else None,
                     "dataset_version_sha256": version.checksum if version else None,
                     "parent_metadata": parent_metadata})
        buffer = BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
            archive.write(Path(temporary) / "tile.tif", "tile.tif")
            archive.write(Path(temporary) / "metadata.json", "metadata.json")
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="tile-{tile_id[:12]}.zip"'})


@router.get("/datasets/{dataset_id}/patches")
def patches(dataset_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    query = select(DatasetPatch).where(DatasetPatch.dataset_id == dataset_id)
    return {"total": session.scalar(select(func.count()).select_from(query.subquery())), "items": [{"id": p.id, "split": p.split, **p.details} for p in session.scalars(query.order_by(DatasetPatch.id).offset(offset).limit(limit))]}


@router.get("/datasets/{dataset_id}/pairs")
def pairs(dataset_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    query = select(TemporalPair).where(TemporalPair.dataset_id == dataset_id)
    return {"total": session.scalar(select(func.count()).select_from(query.subquery())), "items": [{"id": p.id, "patch_id": p.patch_id, "before_id": p.before_id, "after_id": p.after_id, "patch": session.get(DatasetPatch, p.patch_id).details, **p.details} for p in session.scalars(query.order_by(TemporalPair.id).offset(offset).limit(limit))]}


@router.get("/datasets/{dataset_id}/artifacts")
def artifact(dataset_id: str, path: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    dataset = owned_dataset(session, dataset_id, user, review=True)
    resolved = resolve_storage_path(path)
    if not resolved.is_relative_to((storage_root() / "datasets" / dataset_id).resolve()):
        raise NotFoundError("Artifact not in this dataset")
    from app.services.dataset_bundle import artifact_paths
    version = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.created_at.desc()))
    allowed = artifact_paths(version.manifest) if version else {}
    owner = session.get(Project, dataset.project_id).owner_id == user.id
    if not owner:
        allowed = {name: digest for name, digest in allowed.items() if "/thumbnails/" in name or "/patch-thumbnails/" in name}
    else:
        for batch in session.scalars(select(AnalysisBatch).where(AnalysisBatch.dataset_id == dataset_id)):
            allowed.update({item["path"]: item["sha256"] for item in batch.results.get("artifacts", [])})
    relative = resolved.relative_to(storage_root().resolve()).as_posix()
    if relative not in allowed or not resolved.is_file():
        raise NotFoundError("Artifact is not published by this dataset")
    from app.services.dataset_utils import digest_file
    if digest_file(resolved) != allowed[relative]:
        raise ValidationAppError("Published dataset artifact checksum mismatch")
    return FileResponse(resolved)


@router.get("/datasets/{dataset_id}/bundle")
def bundle_download(dataset_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user)
    path = storage_root() / "datasets" / dataset_id / "bundle.zip"
    if not path.is_file():
        raise NotFoundError("Bundle has not completed")
    return FileResponse(path, filename=f"surag-{dataset_id}.zip", media_type="application/zip")


@router.post("/projects/{project_id}/datasets/import-bundle", status_code=202)
async def upload_bundle(project_id: str, request: Request, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    import uuid
    upload_id = str(uuid.uuid4())
    folder = storage_root() / "bundle-inbox"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{upload_id}.zip"
    total = 0
    try:
        with path.with_suffix(".part").open("wb") as output:
            async for chunk in request.stream():
                total += len(chunk)
                ensure_space(folder, len(chunk))
                output.write(chunk)
        path.with_suffix(".part").replace(path)
    except Exception:
        path.with_suffix(".part").unlink(missing_ok=True)
        raise
    from app.services.dataset_utils import write_json
    write_json(folder / f"{upload_id}.json", {"project_id": project_id, "path": path.relative_to(storage_root()).as_posix()})
    job = queue_job(session, user.id, "dataset_restore", upload_id)
    return {"job_id": job.id, "status": "queued"}


@router.get("/datasets/{dataset_id}/pairs/{pair_id}")
def pair_detail(dataset_id: str, pair_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    pair = session.get(TemporalPair, pair_id)
    if not pair or pair.dataset_id != dataset_id:
        raise NotFoundError("Pair not found")
    return {"id": pair.id, "patch_id": pair.patch_id, "before_id": pair.before_id, "after_id": pair.after_id, "patch": session.get(DatasetPatch, pair.patch_id).details, **pair.details}


class CustomPairInput(BaseModel):
    before_observation_id: str
    after_observation_id: str


@router.post("/datasets/{dataset_id}/patches/{patch_id}/pairs", status_code=201)
def create_custom_pair(dataset_id: str, patch_id: str, data: CustomPairInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    dataset = owned_dataset(session, dataset_id, user)
    patch = session.get(DatasetPatch, patch_id)
    if not patch or patch.dataset_id != dataset.id or patch.split == "excluded":
        raise ValidationAppError("Choose an eligible patch in this dataset")
    if patch.details.get("aoi_fraction", 0) < .9:
        raise ValidationAppError("Patch city coverage is below the frozen threshold")
    observations = [session.get(Observation, sid) for sid in (data.before_observation_id, data.after_observation_id)]
    if any(o is None or o.dataset_id != dataset.id for o in observations):
        raise ValidationAppError("Both dates must be observations in this dataset")
    before, after = (session.get(Scene, o.id) for o in observations)
    if before.acquisition_time >= after.acquisition_time:
        raise ValidationAppError("Choose a chronologically ordered pair")
    from app.services.raster import read_scene, clear_pixels, project
    from rasterio.transform import Affine
    from rasterio.features import rasterize
    from shapely.geometry import shape
    import numpy as np
    grid = dataset.request["grid"]
    transform = Affine(*patch.details["transform"])
    inside = rasterize([(project(shape(dataset.request["geometry"]), "EPSG:4326", grid["crs"]), 1)], out_shape=(256, 256), transform=transform).astype(bool)
    values = [read_scene(session, o.id, transform, (256, 256), grid["crs"]) for o in observations]
    joint = float((inside & clear_pixels(values[0]) & clear_pixels(values[1])).mean())
    if joint < .9:
        raise ValidationAppError("Pair has insufficient jointly clear and valid pixels; choose different dates")
    pair_id = identity([patch_id, before.id, after.id])
    pair = session.get(TemporalPair, pair_id)
    if not pair:
        pair = TemporalPair(id=pair_id, dataset_id=dataset_id, patch_id=patch_id, before_id=before.id, after_id=after.id,
                            details={"delta_days": (after.acquisition_time - before.acquisition_time).days, "joint_clear_fraction": joint, "label_source": "user_selected", "split": patch.split})
        session.add(pair)
        session.commit()
        from app.workers.dataset_tasks import freeze_dataset
        freeze_dataset(session, dataset)
    return {"id": pair.id, "patch_id": pair.patch_id, "before_id": pair.before_id, "after_id": pair.after_id, "patch": patch.details, **pair.details}
