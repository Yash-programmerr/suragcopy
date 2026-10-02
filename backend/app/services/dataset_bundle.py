"""Portable dataset ZIPs with verified, traversal-safe restoration."""
from pathlib import Path, PurePosixPath
import json
import shutil
import stat
import uuid
import zipfile
from datetime import datetime
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import shape, mapping
from sqlalchemy import select

from app.core.storage import storage_root, resolve_storage_path
from app.models import Dataset, DatasetVersion, DatasetScene, DatasetPatch, PatchObservation, TemporalPair, Observation, Scene, SceneAsset, ReferenceSet, ReferenceSite, AnnotationDraft
from app.services.dataset_utils import identity, digest_file, write_json, ensure_space


def artifact_paths(manifest):
    result = {}
    for scene in manifest["scenes"]:
        cog = scene["manifest"].get("multiband_cog")
        if cog:
            result[cog["path"]] = cog["sha256"]
            result[cog["sidecar"]] = cog["sidecar_sha256"]
        for asset in scene["assets"]:
            result[asset["path"]] = asset["sha256"]
        for derivative in scene["manifest"].get("derivatives", {}).values():
            result[derivative["path"]] = derivative["sha256"]
        thumb = scene["manifest"].get("thumbnail")
        if thumb:
            result[thumb["path"]] = thumb["sha256"]
    for observation in manifest["patch_observations"]:
        thumb = observation["details"].get("thumbnail")
        if thumb:
            result[thumb["path"]] = thumb["sha256"]
    return result


def dataset_references(session, dataset_id):
    observation_ids = set(session.scalars(select(Observation.id).where(Observation.dataset_id == dataset_id)))
    if not observation_ids:
        return []
    project_id = session.get(Dataset, dataset_id).project_id
    return session.scalars(select(ReferenceSet).where(ReferenceSet.project_id == project_id,
                                                   ReferenceSet.before_scene_id.in_(observation_ids),
                                                   ReferenceSet.after_scene_id.in_(observation_ids))).all()


def create_bundle(session, dataset_id, check=lambda: None):
    dataset = session.get(Dataset, dataset_id)
    version = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.created_at.desc()))
    if not version:
        raise ValueError("No frozen dataset version")
    manifest = dict(version.manifest)
    references = dataset_references(session, dataset_id)
    manifest["reviewed_references"] = [{"name": r.name, "before_scene_id": r.before_scene_id, "after_scene_id": r.after_scene_id, "split": r.split, "coverage": mapping(to_shape(r.coverage)), "source": r.source, "license": r.license, "annotation_protocol": r.annotation_protocol,
        "labels": {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": mapping(to_shape(s.geometry)), "properties": {"site_id": s.site_id, "change_type": s.change_type, "annotator": s.annotator, "reviewer": s.reviewer}} for s in session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == r.id))]}} for r in references]
    paths = artifact_paths(manifest)
    target = storage_root() / "datasets" / dataset_id
    estimated = sum(resolve_storage_path(p).stat().st_size for p in paths)
    ensure_space(target, estimated)
    manifest_path = target / "bundle-manifest.json"
    write_json(manifest_path, manifest)
    partial, final = target / "bundle.zip.part", target / "bundle.zip"
    hashes = {"manifest.json": digest_file(manifest_path)}
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        archive.write(manifest_path, "manifest.json")
        for relative, digest in sorted(paths.items()):
            check()
            path = resolve_storage_path(relative)
            if digest_file(path) != digest:
                raise ValueError(f"Asset checksum mismatch: {relative}")
            archive.write(path, relative)
            hashes[relative] = digest
        archive.writestr("checksums.sha256", "".join(f"{digest}  {name}\n" for name, digest in sorted(hashes.items())))
    partial.replace(final)
    (target / "bundle.zip.sha256").write_text(digest_file(final) + "  bundle.zip\n")
    return final


def inspect_bundle(path):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [item.filename for item in entries]
        if len(names) != len(set(names)) or len(names) > 2_000_000:
            raise ValueError("Duplicate or excessive archive entries")
        for item in entries:
            name = PurePosixPath(item.filename)
            if name.is_absolute() or ".." in name.parts or "\\" in item.filename or ":" in item.filename or stat.S_ISLNK(item.external_attr >> 16) or item.is_dir():
                raise ValueError("Unsafe archive entry")
        if not {"manifest.json", "checksums.sha256"}.issubset(names):
            raise ValueError("Bundle requires manifest and checksums")
        if archive.getinfo("manifest.json").file_size > 256 * 1024**2 or archive.getinfo("checksums.sha256").file_size > 256 * 1024**2:
            raise ValueError("Bundle metadata is too large")
        hashes = {}
        for line in archive.read("checksums.sha256").decode("utf-8").splitlines():
            digest, name = line.split("  ", 1)
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or name in hashes:
                raise ValueError("Invalid checksum index")
            hashes[name] = digest
        if set(hashes) != set(names) - {"checksums.sha256"}:
            raise ValueError("Checksum index does not cover the archive exactly")
        from hashlib import sha256
        for name, expected in hashes.items():
            value = sha256()
            with archive.open(name) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    value.update(chunk)
            if value.hexdigest() != expected:
                raise ValueError(f"Checksum mismatch: {name}")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("schema_version") != "surag-dataset-2":
            raise ValueError("Unsupported dataset schema")
        dataset_id = str(uuid.UUID(manifest["dataset_id"]))
        required = artifact_paths(manifest)
        for name, digest in required.items():
            if not name.startswith(f"datasets/{dataset_id}/") or hashes.get(name) != digest:
                raise ValueError("Manifest asset path or hash mismatch")
        if set(names) != {*required, "manifest.json", "checksums.sha256"}:
            raise ValueError("Archive contains undeclared artifacts")
        scene_ids = {s["id"] for s in manifest["scenes"]}
        if len(scene_ids) != len(manifest["scenes"]):
            raise ValueError("Duplicate scene identities")
        source_ids = {s["id"] for s in manifest["scenes"] if not s["manifest"].get("members")}
        observation_ids = {o["id"] for o in manifest["observations"]}
        patch_ids = {p["id"] for p in manifest["patches"]}
        if not observation_ids.issubset(scene_ids):
            raise ValueError("Invalid observation identity")
        for pair in manifest["pairs"]:
            if pair["patch_id"] not in patch_ids or not {pair["before_id"], pair["after_id"]}.issubset(observation_ids):
                raise ValueError("Pair references entities outside the bundle")
        for row in manifest["patch_observations"]:
            if row["patch_id"] not in patch_ids or row["observation_id"] not in observation_ids:
                raise ValueError("Invalid patch observation")
        for scene in manifest["scenes"]:
            if not set(scene["manifest"].get("members", [])).issubset(source_ids):
                raise ValueError("Observation refers to a scene outside the bundle")
            if not scene["manifest"].get("members") and not scene["manifest"].get("multiband_cog"):
                from app.services.raster import ALL_BANDS
                if {a["band"] for a in scene["assets"]} != set(ALL_BANDS):
                    raise ValueError("Bundled source must contain exactly six bands and SCL")
            for path in scene["manifest"].get("assets", {}).values():
                if path not in required:
                    raise ValueError("Scene manifest contains an undeclared asset")
        return manifest, sum(i.file_size for i in entries)


def restore_bundle(session, path, project_id, user):
    manifest, size = inspect_bundle(path)
    dataset_id = manifest["dataset_id"]
    if session.get(Dataset, dataset_id):
        raise ValueError("This dataset identity is already registered; use its existing version")
    from app.services.dataset_utils import valid_city
    valid_city(manifest["request"]["geometry"])
    if manifest["request"]["preprocessing"].get("collection") != "COPERNICUS/S2_SR_HARMONIZED":
        raise ValueError("Only harmonized Sentinel-2 L2A datasets are supported")
    for scene in manifest["scenes"]:
        if session.get(Scene, scene["id"]):
            raise ValueError("Bundle scene identity conflicts with a registered scene")
    ensure_space(storage_root(), size)
    with zipfile.ZipFile(path) as archive:
        for relative in artifact_paths(manifest):
            destination = storage_root() / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(relative) as source, destination.with_suffix(destination.suffix + ".part").open("wb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            destination.with_suffix(destination.suffix + ".part").replace(destination)
    # Raster validation is independent of archive hashes (a valid hash can describe an invalid TIFF).
    import rasterio
    from rasterio.transform import Affine
    grid = manifest["request"]["grid"]
    for row in manifest["scenes"]:
        for asset in row["assets"]:
            with rasterio.open(resolve_storage_path(asset["path"])) as raster:
                if raster.count != 1 or raster.width != grid["width"] or raster.height != grid["height"] or raster.crs.to_string() != grid["crs"] or not raster.transform.almost_equals(Affine(*grid["transform"])):
                    raise ValueError("Bundled raster grid mismatch")
    dataset = Dataset(id=dataset_id, project_id=project_id, name=manifest["request"]["city"].get("name", "Imported city")[:200], request=manifest["request"], plan=manifest["plan"], state="ready")
    session.add(dataset)
    session.flush()
    for row in manifest["scenes"]:
        session.add(Scene(id=row["id"], source_id=row["source_id"], project_id=project_id, acquisition_time=datetime.fromisoformat(row["acquisition_time"]), footprint=from_shape(shape(row["footprint"]), srid=4326), crs=row["crs"], state="ready", manifest=row["manifest"]))
    session.flush()
    for row in manifest["scenes"]:
        for asset in row["assets"]:
            session.add(SceneAsset(scene_id=row["id"], band=asset["band"], storage_path=asset["path"], checksum_sha256=asset["sha256"], native_resolution_m=asset["native_resolution_m"], stored_resolution_m=asset.get("stored_resolution_m", 10), dtype=asset.get("dtype"), scale=asset.get("scale", 1), offset=asset.get("offset", 0), grid_id=grid["id"]))
    for row in manifest["inventory"]:
        session.add(DatasetScene(id=row["id"], dataset_id=dataset_id, asset_id=row["asset_id"], scene_id=row["scene_id"], observation_key=row["observation_key"], state=row["state"], metadata_json=row["metadata"]))
    for row in manifest["observations"]:
        session.add(Observation(id=row["id"], dataset_id=dataset_id, key=row["key"]))
    for row in manifest["patches"]:
        session.add(DatasetPatch(dataset_id=dataset_id, **row))
    session.flush()
    for row in manifest["patch_observations"]:
        session.add(PatchObservation(**row))
    for row in manifest["pairs"]:
        session.add(TemporalPair(dataset_id=dataset_id, **row))
    session.add(DatasetVersion(dataset_id=dataset_id, manifest=manifest, checksum=identity(manifest)))
    dataset.summary = {"imagery_ready": bool(manifest["observations"]), "observations": len(manifest["observations"]), "scenes": len(manifest["scenes"]), "patches": len(manifest["patches"]), "pairs": len(manifest["pairs"]), "annotation_pending": True, "training_ready": False}
    write_json(storage_root() / "datasets" / dataset_id / "manifest.json", manifest)
    session.commit()
    # Preserve reviewed label evidence; publication goes through the same geographic and identity validation.
    for reference in manifest.get("reviewed_references", []):
        from app.api.v1.projects import create_aoi, AOIInput
        from app.api.v1.reference import import_reference_set, ReferenceImport
        aoi = create_aoi(project_id, AOIInput(name=reference["name"][:160], geometry=reference["coverage"]), user, session)
        import_reference_set(project_id, ReferenceImport(aoi_id=aoi["id"], **reference), user, session)
    return dataset_id
