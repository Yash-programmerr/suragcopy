"""Resumable online acquisition; canonical scene registration is also used offline."""
from datetime import datetime, timezone
from pathlib import Path
import json
import uuid
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

import numpy as np
from PIL import Image
import rasterio
from rasterio.shutil import copy as raster_copy
from rasterio.transform import Affine, from_bounds
from rasterio.windows import Window
from rasterio.features import rasterize
from geoalchemy2.shape import from_shape
from shapely.geometry import shape, mapping, box
from shapely.ops import unary_union
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.core.config import get_settings
from app.core.storage import storage_root, resolve_storage_path
from app.models import (Dataset, DatasetVersion, DatasetScene, DownloadUnit, Scene, SceneAsset, Observation,
                        DatasetPatch, PatchObservation, TemporalPair, Job)
from app.services.dataset_utils import (identity, write_json, digest_file, windows, ensure_space, LowDiskSpace,
                                      PREPROCESSING, spatial_split, pair_candidates)
from app.services.raster import ALL_BANDS, BANDS, grid_spec, project, read_scene, clear_pixels, rgb_image
from app.services.gee_provider import GEEProvider, WindowTooLarge
from app.services.city_cog import VERSION as CITY_COG_VERSION, peak_bytes, verify_chunk, assemble
from app.services.job_control import lease, progress, check_job, JobStopped
from app.workers.celery_app import celery_app


def folder(dataset_id):
    path = storage_root() / "datasets" / dataset_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def finish(job_id, dataset_id, state, error=None):
    with get_sync_session_factory()() as session:
        job, dataset = session.get(Job, job_id), session.get(Dataset, dataset_id)
        if job.state in {"cancelled", "paused"} and state not in {"cancelled", "paused"}:
            return
        dataset.state = state
        job.state = "completed" if state in {"planned", "ready"} else state
        job.stage, job.error, job.updated_at = state, error, datetime.now(timezone.utc)
        if job.state == "completed":
            job.progress = 1
        session.commit()


@celery_app.task(name="surag.dataset_plan")
def plan_dataset(job_id):
    with lease(job_id, "acquisition") as acquired:
        if not acquired:
            return
        with get_sync_session_factory()() as session:
            dataset = session.get(Dataset, session.get(Job, job_id).target_id)
            dataset_id, request = dataset.id, dataset.request
        try:
            provider = GEEProvider()
            counts = {}
            for position, metadata in enumerate(provider.inventory(request["geometry"], request["interval"])):
                check_job(job_id)
                with get_sync_session_factory()() as session:
                    existing = session.scalar(select(DatasetScene).where(DatasetScene.dataset_id == dataset_id, DatasetScene.asset_id == metadata["asset_id"]))
                    if not existing:
                        session.add(DatasetScene(dataset_id=dataset_id, asset_id=metadata["asset_id"], observation_key=metadata["observation_key"], metadata_json=metadata))
                        session.commit()
                month = metadata["timestamp"][:7]
                counts[month] = counts.get(month, 0) + 1
                progress(job_id, "inventory", min(.85, .05 + position / (position + 100)))
            with get_sync_session_factory()() as session:
                dataset = session.get(Dataset, dataset_id)
                sources = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset_id)).all()
                grid = request["grid"]
                city_cog = request.get("format") == CITY_COG_VERSION
                estimate = peak_bytes(grid, len({s.observation_key for s in sources})) if city_cog else None
                estimated = estimate["peak_bytes"] if city_cog else grid["width"] * grid["height"] * max(1, len(sources)) * 40
                dataset.plan = {"source_count": len(sources), "observation_count": len({s.observation_key for s in sources}),
                                "inventory_by_month": counts, "estimated_uncompressed_bytes": estimated,
                                "peak_disk": estimate,
                                "estimate_note": ("Conservative seven-band COG peak including final scenes, one working raster and temporary windows; an optional bundle needs additional space." if city_cog else "Conservative full-grid estimate including indices, masks and temporary assembly; compression and local cloud coverage vary. Bundle needs additional space."),
                                "grid": grid, "request_hash": identity(request), "preprocessing": request["preprocessing"]}
                write_json(folder(dataset_id) / "request.json", request)
                session.commit()
            finish(job_id, dataset_id, "planned")
        except JobStopped:
            return
        except Exception as exc:
            finish(job_id, dataset_id, "failed", str(exc)[:1500])


def unit_download(provider, dataset, source, window, inside, job_id):
    unit_id = identity([source.asset_id, dataset.id, dataset.request["grid"]["id"], window, PREPROCESSING])
    path = folder(dataset.id) / "chunks" / source.id / f"{unit_id}.tif"
    with get_sync_session_factory()() as session:
        unit = session.get(DownloadUnit, unit_id)
        if unit and unit.state == "rejected":
            return
        if unit and unit.state == "verified" and path.exists() and digest_file(path) == unit.details.get("sha256"):
            return
        if not unit:
            unit = DownloadUnit(id=unit_id, dataset_id=dataset.id, source_id=source.id, details={"window": window})
            session.add(unit)
            session.commit()
    check_job(job_id)
    ensure_space(folder(dataset.id), 16 * 1024**2)
    try:
        if hasattr(provider, "quality"):
            coverage_shape = shape(source.metadata_json["footprint"]).intersection(shape(dataset.request["geometry"]))
            bounds = Affine(*window["transform"])
            window_geo = project(box(bounds.c, bounds.f - window["height"] * 10, bounds.c + window["width"] * 10, bounds.f), dataset.request["grid"]["crs"], "EPSG:4326")
            window_geo = coverage_shape.intersection(window_geo)
            estimates = provider.quality(source.asset_id, mapping(window_geo), dataset.request["grid"]["crs"], window)
            if estimates["clear_fraction"] < .8:
                with get_sync_session_factory()() as session:
                    unit = session.get(DownloadUnit, unit_id)
                    unit.state = "rejected"
                    unit.details = {"window": window, **estimates, "reason": "insufficient_clear_valid_pixels_preflight"}
                    session.commit()
                return
        provider.download(source.asset_id, dataset.request["geometry"], dataset.request["grid"]["crs"], window, path)
    except WindowTooLarge:
        if max(window["width"], window["height"]) <= 64:
            raise
        size = max(32, max(window["width"], window["height"]) // 2)
        for row in range(0, window["height"], size):
            for col in range(0, window["width"], size):
                width, height = min(size, window["width"] - col), min(size, window["height"] - row)
                subset = inside[row:row + height, col:col + width]
                if subset.any():
                    sub = {"row": window["row"] + row, "col": window["col"] + col, "width": width, "height": height,
                           "transform": list(Affine(*window["transform"]) * Affine.translation(col, row))[:6]}
                    unit_download(provider, dataset, source, sub, subset, job_id)
        with get_sync_session_factory()() as session:
            unit = session.get(DownloadUnit, unit_id)
            unit.state = "subdivided"
            session.commit()
        return
    with rasterio.open(path) as raster:
        data = raster.read(masked=True)
        finite = np.all(~np.ma.getmaskarray(data[:6]) & np.isfinite(data[:6].filled(np.nan)) & (data[:6].filled(-9999) != -9999), axis=0)
        valid = inside & finite
        clear = valid & np.isin(data[6].filled(0), [4, 5, 6])
        # Cloudiness is measured within geometrically covered AOI pixels, not only observed pixels.
        coverage_shape = shape(source.metadata_json["footprint"]).intersection(shape(dataset.request["geometry"]))
        covered = rasterize([(project(coverage_shape, "EPSG:4326", dataset.request["grid"]["crs"]), 1)], out_shape=inside.shape, transform=Affine(*window["transform"]), fill=0).astype(bool) & inside
        valid &= covered
        clear &= covered
        fraction = float(clear.sum() / max(1, covered.sum()))
        details = {"window": window, "clear_fraction": fraction, "valid_fraction": float(valid.sum() / max(1, covered.sum())),
                   "coverage_fraction": float(covered.sum() / max(1, inside.sum())), "path": path.relative_to(storage_root()).as_posix(), "sha256": digest_file(path)}
    state = "verified" if covered.any() and fraction >= .8 else "rejected"
    with get_sync_session_factory()() as session:
        unit = session.get(DownloadUnit, unit_id)
        unit.state, unit.details = state, details | ({"reason": "insufficient_clear_valid_pixels"} if state == "rejected" else {})
        session.commit()
    if state == "rejected":
        path.unlink(missing_ok=True)


def download_source_windows(provider, dataset, source, job_id):
    intersection = shape(source.metadata_json["footprint"]).intersection(shape(dataset.request["geometry"]))
    if intersection.is_empty:
        return
    grid = dataset.request["grid"]
    def relevant():
        for window, inside in windows(grid, dataset.request["geometry"], get_settings().acquisition_window):
            affine = Affine(*window["transform"])
            footprint = project(box(affine.c, affine.f - window["height"] * 10, affine.c + window["width"] * 10, affine.f), grid["crs"], "EPSG:4326")
            if footprint.intersects(intersection):
                yield window, inside
    units = iter(relevant())
    count = get_settings().acquisition_concurrency
    with ThreadPoolExecutor(max_workers=count, thread_name_prefix="gee-window") as pool:
        pending = set()
        for _ in range(count):
            item = next(units, None)
            if item:
                pending.add(pool.submit(unit_download, provider, dataset, source, *item, job_id))
        while pending:
            finished, pending = wait(pending, return_when=FIRST_COMPLETED)
            for task in finished:
                task.result()
                item = next(units, None)
                if item:
                    pending.add(pool.submit(unit_download, provider, dataset, source, *item, job_id))


def register_source(session, dataset, source):
    units = session.scalars(select(DownloadUnit).where(DownloadUnit.source_id == source.id, DownloadUnit.state == "verified").order_by(DownloadUnit.id)).all()
    if not units:
        source.state = "rejected"
        session.commit()
        return
    if source.scene_id:
        existing = session.get(Scene, source.scene_id)
        if existing and existing.state == "ready":
            thumb = existing.manifest.get("thumbnail", {}).get("path")
            if not thumb or not resolve_storage_path(thumb).is_file():
                thumbnail(session, dataset, existing)
            return
    grid = dataset.request["grid"]
    target = folder(dataset.id) / "scenes" / source.id
    # COG assembly briefly keeps a working raster and final raster side by side.
    # Reserve that peak before publishing a scene, not just before each chunk.
    ensure_space(folder(dataset.id), 2 * grid["width"] * grid["height"] * 25)
    target.mkdir(parents=True, exist_ok=True)
    paths = {}
    for index, band in enumerate(ALL_BANDS):
        temporary, cog = target / f"{band}.working.tif", target / f"{band}.tif"
        dtype, nodata = ("uint8", 0) if band == "SCL" else ("float32", -9999)
        with rasterio.open(temporary, "w", driver="GTiff", width=grid["width"], height=grid["height"], count=1, dtype=dtype,
                           crs=grid["crs"], transform=Affine(*grid["transform"]), nodata=nodata, tiled=True, blockxsize=256, blockysize=256,
                           compress="deflate", BIGTIFF="IF_SAFER", SPARSE_OK=True) as output:
            for unit in units:
                window = unit.details["window"]
                with rasterio.open(resolve_storage_path(unit.details["path"])) as chunk:
                    raw = chunk.read(index + 1, masked=True).filled(nodata)
                    values = np.where(np.isin(raw, range(12)), raw, 0).astype(dtype) if band == "SCL" else raw.astype(dtype)
                output.write(values, 1, window=Window(window["col"], window["row"], window["width"], window["height"]))
        raster_copy(temporary, cog, driver="COG", compress="DEFLATE", blocksize=256, overview_resampling="nearest" if band == "SCL" else "average", BIGTIFF="IF_SAFER")
        temporary.unlink()
        paths[band] = cog.relative_to(storage_root()).as_posix()
    from app.services.dataset_derivatives import derivatives
    derived = derivatives(paths, target)
    scene = Scene(id=source.scene_id or str(uuid.uuid4()), source_id=f"gee:{dataset.id}:{identity(source.asset_id)[:32]}", project_id=dataset.project_id,
                  acquisition_time=datetime.fromisoformat(source.metadata_json["timestamp"]), footprint=from_shape(shape(source.metadata_json["footprint"]).intersection(shape(dataset.request["geometry"])), srid=4326),
                  crs=grid["crs"], state="ready", manifest={"source_granule": True, "source_asset_id": source.asset_id, "dataset_id": dataset.id, "grid": grid, "schema_version": 2, "processing": PREPROCESSING, "assets": paths, "derivatives": derived, "source": "Google Earth Engine", "license": "Copernicus Sentinel terms"})
    session.add(scene)
    session.flush()
    for band, path in paths.items():
        session.add(SceneAsset(scene_id=scene.id, band=band, storage_path=path, checksum_sha256=digest_file(resolve_storage_path(path)), native_resolution_m=20 if band in {"SCL", "B11", "B12"} else 10,
                               stored_resolution_m=10, dtype="uint8" if band == "SCL" else "float32", scale=1, offset=0, grid_id=grid["id"]))
    source.scene_id, source.state = scene.id, "ready"
    session.commit()
    thumbnail(session, dataset, scene)


def thumbnail(session, dataset, scene):
    grid = dataset.request["grid"]
    affine = Affine(*grid["transform"])
    scale = 512 / max(grid["width"], grid["height"])
    width, height = max(1, round(grid["width"] * scale)), max(1, round(grid["height"] * scale))
    transform = affine * Affine.scale(grid["width"] / width, grid["height"] / height)
    image = rgb_image(read_scene(session, scene.id, transform, (height, width), grid["crs"]))
    path = folder(dataset.id) / "thumbnails" / f"{scene.id}.png"
    path.parent.mkdir(exist_ok=True)
    Image.fromarray(image).save(path)
    scene.manifest = scene.manifest | {"thumbnail": {"path": path.relative_to(storage_root()).as_posix(), "sha256": digest_file(path), "bands": ["B04", "B03", "B02"], "range": [.02, .3], "gamma": 2.2}}
    session.commit()


def register_observations(session, dataset):
    from geoalchemy2.shape import to_shape
    rows = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset.id, DatasetScene.state == "ready").order_by(DatasetScene.asset_id)).all()
    groups = {}
    for row in rows:
        groups.setdefault(row.observation_key, []).append(row)
    for key, sources in groups.items():
        existing = session.scalar(select(Observation).where(Observation.dataset_id == dataset.id, Observation.key == key))
        if existing:
            scene = session.get(Scene, existing.id)
            thumb = scene.manifest.get("thumbnail", {}).get("path")
            if not thumb or not resolve_storage_path(thumb).is_file():
                thumbnail(session, dataset, scene)
            continue
        members = [session.get(Scene, row.scene_id) for row in sources]
        scene = Scene(source_id=f"observation:{dataset.id}:{identity(key)[:24]}", project_id=dataset.project_id,
                      acquisition_time=min(member.acquisition_time for member in members), crs=dataset.request["grid"]["crs"],
                      footprint=from_shape(unary_union([to_shape(s.footprint) for s in members]), srid=4326), state="ready",
                      manifest={"schema_version": 2, "dataset_id": dataset.id, "grid": dataset.request["grid"], "members": [s.id for s in members], "source_asset_ids": [r.asset_id for r in sources], "mosaic_policy": "first-valid-clear-wins-asset-id-order", "processing": PREPROCESSING})
        session.add(scene)
        session.flush()
        session.add(Observation(id=scene.id, dataset_id=dataset.id, key=key))
        session.commit()
        thumbnail(session, dataset, scene)


def make_patches(session, dataset, job_id):
    grid = dataset.request["grid"]
    region = project(shape(dataset.request["geometry"]), "EPSG:4326", grid["crs"])
    base = Affine(*grid["transform"])
    observations = session.scalars(select(Scene).join(Observation, Observation.id == Scene.id).where(Observation.dataset_id == dataset.id).order_by(Scene.acquisition_time)).all()
    for row in range(0, grid["height"], 224):
        check_job(job_id)
        for col in range(0, grid["width"], 224):
            affine = base * Affine.translation(col, row)
            inside = rasterize([(region, 1)], out_shape=(256, 256), transform=affine, fill=0).astype(bool)
            if not inside.any():
                continue
            patch_id = identity([dataset.id, grid["id"], row, col])
            patch = session.get(DatasetPatch, patch_id)
            footprint = project(box(affine.c, affine.f - 2560, affine.c + 2560, affine.f), grid["crs"], "EPSG:4326")
            if patch is None:
                split, block = spatial_split(footprint)
                patch = DatasetPatch(id=patch_id, dataset_id=dataset.id, split=split, details={"row": row, "col": col, "transform": list(affine)[:6], "footprint": mapping(footprint), "aoi_fraction": float(inside.mean()), "block": block})
                session.add(patch)
                session.commit()
            eligible, masks = [], {}
            for observation in observations:
                po_id = identity([patch_id, observation.id])
                values = read_scene(session, observation.id, affine, (256, 256), grid["crs"])
                clear = clear_pixels(values) & inside
                fraction = float(clear.mean())
                details = {"timestamp": observation.acquisition_time.isoformat(), "clear_fraction": fraction, "grid_id": grid["id"], "window": [col, row, 256, 256]}
                cog = observation.manifest.get("multiband_cog")
                if cog:
                    tile_width, tile_height = min(256, grid["width"] - col), min(256, grid["height"] - row)
                    actual_footprint = project(box(affine.c, affine.f - tile_height * 10, affine.c + tile_width * 10, affine.f), grid["crs"], "EPSG:4326")
                    details.update(tile_id=po_id, footprint=mapping(actual_footprint), transform=patch.details["transform"],
                                   width=tile_width, height=tile_height,
                                   clear_valid_fraction=float(clear[:tile_height, :tile_width].mean()),
                                   dataset_version_key=dataset.plan["request_hash"],
                                   parent_tiff=cog["path"], parent_sha256=cog["sha256"],
                                   source_asset_ids=observation.manifest["source_asset_ids"], embedding_status="pending")
                thumb_path = folder(dataset.id) / "patch-thumbnails" / f"{po_id}.png"
                if not cog:
                    thumb_path.parent.mkdir(exist_ok=True)
                    if not thumb_path.exists():
                        Image.fromarray(rgb_image(values)).save(thumb_path)
                    details["thumbnail"] = {"path": thumb_path.relative_to(storage_root()).as_posix(), "sha256": digest_file(thumb_path)}
                if not session.get(PatchObservation, po_id):
                    session.add(PatchObservation(id=po_id, patch_id=patch_id, observation_id=observation.id, details=details))
                if fraction >= .9 and inside.mean() >= .9 and patch.split != "excluded":
                    eligible.append(details | {"id": observation.id})
                    masks[observation.id] = np.packbits(clear)
            session.commit()
            for before, after, delta in pair_candidates(eligible):
                joint = float(np.unpackbits(masks[before["id"]] & masks[after["id"]]).mean())
                if joint < .9:
                    continue
                pair_id = identity([patch_id, before["id"], after["id"]])
                if not session.get(TemporalPair, pair_id):
                    session.add(TemporalPair(id=pair_id, dataset_id=dataset.id, patch_id=patch_id, before_id=before["id"], after_id=after["id"], details={"delta_days": delta, "joint_clear_fraction": joint, "label_source": "unlabelled", "split": patch.split}))
            session.commit()


def freeze_dataset(session, dataset):
    from geoalchemy2.shape import to_shape
    sources = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset.id)).all()
    observations = session.scalars(select(Observation).where(Observation.dataset_id == dataset.id)).all()
    scenes = [session.get(Scene, sid) for sid in dict.fromkeys([*[s.scene_id for s in sources if s.scene_id], *[o.id for o in observations]])]
    manifest = {"schema_version": "surag-dataset-2", "dataset_id": dataset.id, "request": dataset.request, "plan": dataset.plan,
                "inventory": [{"id": s.id, "asset_id": s.asset_id, "scene_id": s.scene_id, "observation_key": s.observation_key, "state": s.state, "metadata": s.metadata_json} for s in sources],
                "observations": [{"id": o.id, "key": o.key} for o in observations],
                "scenes": [{"id": s.id, "source_id": s.source_id, "acquisition_time": s.acquisition_time.isoformat(), "footprint": mapping(to_shape(s.footprint)), "crs": s.crs, "manifest": s.manifest,
                            "assets": [{"band": a.band, "path": a.storage_path, "sha256": a.checksum_sha256, "native_resolution_m": a.native_resolution_m, "stored_resolution_m": a.stored_resolution_m, "dtype": a.dtype, "scale": a.scale, "offset": a.offset, "grid_id": a.grid_id} for a in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == s.id))]} for s in scenes],
                "patches": [{"id": p.id, "split": p.split, "details": p.details} for p in session.scalars(select(DatasetPatch).where(DatasetPatch.dataset_id == dataset.id))],
                "patch_observations": [{"id": p.id, "patch_id": p.patch_id, "observation_id": p.observation_id, "details": p.details} for p in session.scalars(select(PatchObservation).join(DatasetPatch).where(DatasetPatch.dataset_id == dataset.id))],
                "pairs": [{"id": p.id, "patch_id": p.patch_id, "before_id": p.before_id, "after_id": p.after_id, "details": p.details} for p in session.scalars(select(TemporalPair).where(TemporalPair.dataset_id == dataset.id))],
                "licensing": {"imagery": "Copernicus Sentinel terms", "boundary": dataset.request["city"].get("license", "user supplied")},
                "provenance": {"preprocessing": PREPROCESSING, "provider": "Google Earth Engine", "model_inputs": list(BANDS), "scientific_status": "unlabelled"}}
    digest = identity(manifest)
    if not session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id, DatasetVersion.checksum == digest)):
        session.add(DatasetVersion(dataset_id=dataset.id, manifest=manifest, checksum=digest))
    write_json(folder(dataset.id) / "manifest.json", manifest)
    dataset.summary = {"scenes": sum(s.state == "ready" for s in sources), "rejected": sum(s.state == "rejected" for s in sources), "observations": len(observations), "patches": len(manifest["patches"]), "pairs": len(manifest["pairs"]), "imagery_ready": bool(observations), "annotation_pending": True, "training_ready": False,
                       "split_counts": {split: sum(p["split"] == split for p in manifest["patches"]) for split in ("train", "calibration", "holdout", "excluded")}}
    session.commit()


@celery_app.task(name="surag.dataset_import")
def import_dataset(job_id):
    with lease(job_id, "acquisition") as acquired:
        if not acquired:
            return
        with get_sync_session_factory()() as session:
            dataset = session.get(Dataset, session.get(Job, job_id).target_id)
            dataset_id = dataset.id
        try:
            provider = GEEProvider()
            if dataset.request.get("format") == CITY_COG_VERSION:
                import_city_cogs(job_id, dataset_id, provider)
                return
            with get_sync_session_factory()() as session:
                dataset = session.get(Dataset, dataset_id)
                sources = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset.id).order_by(DatasetScene.asset_id)).all()
                for position, source in enumerate(sources):
                    check_job(job_id)
                    if source.state not in {"ready", "rejected"}:
                        download_source_windows(provider, dataset, source, job_id)
                        register_source(session, dataset, source)
                    elif source.state == "ready":
                        register_source(session, dataset, source)
                    progress(job_id, "download", .05 + .65 * (position + 1) / max(1, len(sources)))
                register_observations(session, dataset)
                progress(job_id, "patches", .75)
                make_patches(session, dataset, job_id)
                progress(job_id, "manifest", .95)
                freeze_dataset(session, dataset)
                available = dataset.summary["imagery_ready"]
            finish(job_id, dataset_id, "ready" if available else "partial", None if available else "No usable imagery. Inventory and rejection reasons have been retained.")
        except JobStopped:
            return
        except LowDiskSpace as exc:
            finish(job_id, dataset_id, "paused", str(exc))
        except Exception as exc:
            finish(job_id, dataset_id, "failed", str(exc)[:1500])


def import_city_cogs(job_id, dataset_id, provider, max_new=None, only_keys=None):
    """Resume from checked windows; keep every rejected source in the inventory."""
    with get_sync_session_factory()() as session:
        dataset = session.get(Dataset, dataset_id)
        estimate = dataset.plan["peak_disk"]["peak_bytes"]
        ensure_space(folder(dataset_id), estimate)
        sources = session.scalars(select(DatasetScene).where(DatasetScene.dataset_id == dataset_id).order_by(DatasetScene.asset_id)).all()
        groups = {}
        for source in sources:
            groups.setdefault(source.observation_key, []).append(source)
        if only_keys is not None:
            groups = {key: value for key, value in groups.items() if key in only_keys}
        grid, geometry = dataset.request["grid"], dataset.request["geometry"]
        def clean_committed_chunks(source_id):
            for unit in session.scalars(select(DownloadUnit).where(DownloadUnit.dataset_id == dataset_id,
                                                                   DownloadUnit.source_id == source_id)):
                chunk_path = folder(dataset_id) / "chunks" / unit.id[:2] / f"{unit.id}.tif"
                chunk_path.unlink(missing_ok=True)
                chunk_path.with_suffix(".part").unlink(missing_ok=True)
        def checked_window(window, inside, key, asset_ids, source_id):
            unit_id = identity([dataset_id, grid["id"], key, asset_ids, window, CITY_COG_VERSION])
            path = folder(dataset_id) / "chunks" / unit_id[:2] / f"{unit_id}.tif"
            unit = session.get(DownloadUnit, unit_id)
            if unit and unit.state == "verified" and verify_chunk(path, window, grid["crs"], unit.details.get("sha256")):
                return [{"window": window, "path": str(path), "sha256": unit.details["sha256"]}]
            def subdivide():
                if max(window["width"], window["height"]) <= 64:
                    raise WindowTooLarge("GEE could not serve a 64-pixel city window")
                size = max(32, max(window["width"], window["height"]) // 2)
                pieces = []
                for row in range(0, window["height"], size):
                    for col in range(0, window["width"], size):
                        height, width = min(size, window["height"] - row), min(size, window["width"] - col)
                        subset = inside[row:row + height, col:col + width]
                        if not subset.any():
                            continue
                        child = {"row": window["row"] + row, "col": window["col"] + col,
                                 "width": width, "height": height,
                                 "transform": list(Affine(*window["transform"]) * Affine.translation(col, row))[:6]}
                        pieces.extend(checked_window(child, subset, key, asset_ids, source_id))
                return pieces
            if unit and unit.state == "subdivided":
                return subdivide()
            check_job(job_id)
            ensure_space(folder(dataset_id), grid["width"] * grid["height"] * 7 * 4 * 2)
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                provider.download_acquisition(asset_ids, geometry, grid["crs"], window, path)
            except (WindowTooLarge, RuntimeError) as exc:
                if isinstance(exc, RuntimeError) and not isinstance(exc, WindowTooLarge) and "interrupted" not in str(exc).lower():
                    raise
                if unit:
                    unit.state, unit.details = "subdivided", {"window": window, "reason": str(exc)[:200]}
                else:
                    session.add(DownloadUnit(id=unit_id, dataset_id=dataset_id, source_id=source_id,
                                             state="subdivided", details={"window": window, "reason": str(exc)[:200]}))
                session.commit()
                return subdivide()
            if not verify_chunk(path, window, grid["crs"]):
                raise ValueError("GEE window band, SCL or grid mismatch")
            details = {"window": window, "sha256": digest_file(path), "asset_ids": asset_ids}
            if unit:
                unit.state, unit.details = "verified", details
            else:
                session.add(DownloadUnit(id=unit_id, dataset_id=dataset_id, source_id=source_id, state="verified", details=details))
            session.commit()
            return [{"window": window, "path": str(path), "sha256": details["sha256"]}]
        completed_new = 0
        for position, (key, members) in enumerate(sorted(groups.items())):
            check_job(job_id)
            existing = session.scalar(select(Observation).where(Observation.dataset_id == dataset_id, Observation.key == key))
            if existing:
                scene = session.get(Scene, existing.id)
                cog = scene.manifest.get("multiband_cog")
                same_contract = (scene.manifest.get("grid", {}).get("id") == grid["id"]
                                 and scene.manifest.get("source_asset_ids") == [s.asset_id for s in members]
                                 and scene.manifest.get("processing") == dataset.request["preprocessing"])
                if cog and same_contract and digest_file(resolve_storage_path(cog["path"])) == cog["sha256"]:
                    clean_committed_chunks(members[0].id)
                    thumb = scene.manifest.get("thumbnail", {}).get("path")
                    if not thumb or not resolve_storage_path(thumb).is_file():
                        thumbnail(session, dataset, scene)
                    continue
                raise ValueError("Published COG checksum mismatch; preserve source and investigate")
            asset_ids = [s.asset_id for s in members]
            quality = provider.acquisition_quality(asset_ids, geometry, grid["crs"], grid)
            if quality["valid_fraction"] < .995 or quality["clear_fraction"] < .8:
                for source in members:
                    source.state = "rejected"
                    source.metadata_json = source.metadata_json | {"quality": quality, "rejection_reason": "incomplete_coverage" if quality["valid_fraction"] < .995 else "insufficient_clear_valid_pixels"}
                session.commit()
                continue
            chunks = []
            for window, inside in windows(grid, geometry, get_settings().acquisition_window):
                if not inside.any():
                    continue
                chunks.extend(checked_window(window, inside, key, asset_ids, members[0].id))
            metadata = {"dataset_id": dataset_id, "acquisition_key": key, "timestamp": min(s.metadata_json["timestamp"] for s in members),
                        "source_asset_ids": asset_ids, "source_metadata": [s.metadata_json["raw"] for s in members],
                        "quality": quality, "aoi": geometry}
            cog = assemble(grid, chunks, folder(dataset_id) / "acquisitions" / f"{identity([key, asset_ids])}.tif", metadata)
            scene = Scene(source_id=f"city-cog:{dataset_id}:{identity(key)[:24]}", project_id=dataset.project_id,
                          acquisition_time=datetime.fromisoformat(metadata["timestamp"]),
                          footprint=from_shape(shape(geometry), srid=4326), crs=grid["crs"], state="ready",
                          manifest={"schema_version": 3, "dataset_id": dataset_id, "grid": grid,
                                    "multiband_cog": {"path": cog["path"].relative_to(storage_root()).as_posix(), "sha256": cog["sha256"],
                                                       "sidecar": cog["sidecar"].relative_to(storage_root()).as_posix(), "sidecar_sha256": cog["sidecar_sha256"]},
                                    "source_asset_ids": asset_ids, "quality": quality, "processing": dataset.request["preprocessing"]})
            session.add(scene); session.flush()
            session.add(Observation(id=scene.id, dataset_id=dataset_id, key=key))
            for source in members:
                source.scene_id, source.state = scene.id, "ready"
                source.metadata_json = source.metadata_json | {"quality": quality}
            session.commit()
            # Delete chunks only after the database points to a checksum-verified COG.
            clean_committed_chunks(members[0].id)
            thumbnail(session, dataset, scene)
            completed_new += 1
            progress(job_id, "download", .05 + .70 * (position + 1) / len(groups))
            if max_new is not None and completed_new >= max_new:
                return
        progress(job_id, "tiles", .8)
        make_patches(session, dataset, job_id)
        freeze_dataset(session, dataset)
        finish(job_id, dataset_id, "ready" if dataset.summary["imagery_ready"] else "partial")


@celery_app.task(name="surag.dataset_bundle")
def bundle_dataset(job_id):
    with lease(job_id) as acquired:
        if not acquired: return
        try:
            from app.services.dataset_bundle import create_bundle
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                create_bundle(session, job.target_id, check=lambda: check_job(job_id))
                job.state, job.stage, job.progress = "completed", "bundle_ready", 1
                session.commit()
        except Exception as exc:
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                job.state, job.error = "failed", str(exc)[:1500]
                session.commit()


@celery_app.task(name="surag.dataset_restore")
def restore_dataset(job_id):
    with lease(job_id) as acquired:
        if not acquired: return
        try:
            from app.services.dataset_bundle import restore_bundle
            from app.models import User
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                spec = json.loads((storage_root() / "bundle-inbox" / f"{job.target_id}.json").read_text())
                dataset_id = restore_bundle(session, resolve_storage_path(spec["path"]), spec["project_id"], session.get(User, job.requested_by))
                job.target_id = dataset_id
                job.state, job.stage, job.progress = "completed", "restored", 1
                session.commit()
        except Exception as exc:
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                job.state, job.error = "failed", str(exc)[:1500]
                session.commit()
