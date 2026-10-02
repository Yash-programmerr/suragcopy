"""Import immutable, independently reviewed Sentinel-2 reference sites."""

from datetime import datetime
from hashlib import sha256
import json
from typing import Any

from fastapi import APIRouter, Depends
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, Field, field_validator
from shapely.geometry import MultiPolygon, shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _aoi, _project
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError
from app.models import ReferenceSet, ReferenceSite, Scene, SceneAsset, User

router = APIRouter(tags=["reference-data"])
CLASSES = {"construction", "clearance", "water_variation", "road_development", "unknown"}


class ReferenceImport(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    aoi_id: str
    before_scene_id: str
    after_scene_id: str
    split: str
    coverage: dict[str, Any]
    labels: dict[str, Any]
    source: str = Field(min_length=1, max_length=1000)
    license: str = Field(min_length=1, max_length=200)
    annotation_protocol: str = Field(default="sentinel2-site-v1", min_length=1, max_length=80)

    @field_validator("split")
    @classmethod
    def known_split(cls, value: str) -> str:
        if value not in {"train", "calibration", "holdout"}:
            raise ValueError("Split must be train, calibration, or holdout")
        return value


def _polygon(data: dict, label: str):
    if data.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValidationAppError(f"{label} must be Polygon or MultiPolygon")
    try:
        geometry = shape(data)
    except (TypeError, ValueError, KeyError) as exc:
        raise ValidationAppError(f"{label} has invalid coordinates") from exc
    if geometry.is_empty or not geometry.is_valid or geometry.area <= 0:
        raise ValidationAppError(f"{label} must be a valid nonempty polygon")
    return MultiPolygon([geometry]) if geometry.geom_type == "Polygon" else geometry


def _scene_checksums(session: Session, scene_id: str) -> dict[str, str]:
    assets = session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)).all()
    bands = {asset.band: asset.checksum_sha256 for asset in assets}
    if set(bands) != {"B02", "B03", "B04", "B08", "B11", "B12", "SCL"}:
        raise ValidationAppError("Both reference scenes must contain all seven local bands")
    return bands


@router.post("/projects/{project_id}/reference-sets", status_code=201)
def import_reference_set(project_id: str, data: ReferenceImport, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    aoi = _aoi(session, data.aoi_id, project_id)
    before, after = session.get(Scene, data.before_scene_id), session.get(Scene, data.after_scene_id)
    if not before or not after or before.state != "ready" or after.state != "ready" or before.acquisition_time >= after.acquisition_time:
        raise ValidationAppError("Reference scenes must be ready and in chronological order")
    coverage = _polygon(data.coverage, "Reviewed coverage")
    if not to_shape(aoi.geometry).covers(coverage):
        raise ValidationAppError("Reviewed coverage must stay inside the project AOI")
    if not to_shape(before.footprint).covers(coverage) or not to_shape(after.footprint).covers(coverage):
        raise ValidationAppError("Both scenes must cover the entire reviewed area")
    for existing in session.scalars(select(ReferenceSet).where(ReferenceSet.split != data.split)).all():
        if to_shape(existing.coverage).intersection(coverage).area > 0:
            raise ValidationAppError("Geographically overlapping reference areas cannot cross dataset splits")
    if data.labels.get("type") != "FeatureCollection" or not isinstance(data.labels.get("features"), list):
        raise ValidationAppError("Labels must be a GeoJSON FeatureCollection")
    if data.labels.get("crs"):
        raise ValidationAppError("Supply GeoJSON in EPSG:4326 without a custom CRS declaration")
    sites = []
    site_ids = set()
    for feature in data.labels["features"]:
        properties = feature.get("properties") or {}
        site_id = str(properties.get("site_id", "")).strip()
        change_type = properties.get("change_type")
        annotator = str(properties.get("annotator", "")).strip()
        reviewer = str(properties.get("reviewer", "")).strip()
        if not site_id or len(site_id) > 120 or site_id in site_ids or change_type not in CLASSES:
            raise ValidationAppError("Every label needs a unique site_id and supported change_type")
        if not annotator or not reviewer or annotator.casefold() == reviewer.casefold():
            raise ValidationAppError("Every site needs a distinct annotator and independent reviewer")
        geometry = _polygon(feature.get("geometry") or {}, f"Site {site_id}")
        if not coverage.covers(geometry):
            raise ValidationAppError(f"Site {site_id} extends beyond reviewed coverage")
        observed = properties.get("earliest_supported_at")
        if observed is not None:
            try:
                observed = datetime.fromisoformat(observed.replace("Z", "+00:00"))
            except (AttributeError, ValueError) as exc:
                raise ValidationAppError(f"Site {site_id} has an invalid observation date") from exc
            if observed.utcoffset() is None or not before.acquisition_time <= observed <= after.acquisition_time:
                raise ValidationAppError(f"Site {site_id} observation date must fall between the source scenes")
        sites.append((site_id, geometry, change_type, annotator, reviewer, observed))
        site_ids.add(site_id)
    checksums = {"before": _scene_checksums(session, before.id), "after": _scene_checksums(session, after.id)}
    canonical = {"aoi_id": aoi.id, "before_scene_id": before.id, "after_scene_id": after.id, "split": data.split, "coverage": data.coverage, "labels": data.labels, "source": data.source, "license": data.license, "annotation_protocol": data.annotation_protocol}
    digest = sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if session.scalar(select(ReferenceSet).where(ReferenceSet.project_id == project_id, ReferenceSet.checksum_sha256 == digest)):
        raise ValidationAppError("This immutable reference set has already been imported")
    record = ReferenceSet(project_id=project_id, aoi_id=aoi.id, before_scene_id=before.id, after_scene_id=after.id, name=data.name.strip(), split=data.split, coverage=from_shape(coverage, srid=4326), source=data.source, license=data.license, annotation_protocol=data.annotation_protocol, checksum_sha256=digest, scene_checksums=checksums)
    session.add(record)
    session.flush()
    for site_id, geometry, change_type, annotator, reviewer, observed in sites:
        session.add(ReferenceSite(reference_set_id=record.id, site_id=site_id, geometry=from_shape(geometry, srid=4326), change_type=change_type, annotator=annotator, reviewer=reviewer, earliest_supported_at=observed))
    session.commit()
    return {"id": record.id, "project_id": project_id, "split": record.split, "site_count": len(sites), "checksum_sha256": digest, "locked": True}


@router.get("/projects/{project_id}/reference-sets")
def list_reference_sets(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    rows = session.scalars(select(ReferenceSet).where(ReferenceSet.project_id == project_id).order_by(ReferenceSet.created_at)).all()
    return [{"id": row.id, "name": row.name, "aoi_id": row.aoi_id, "before_scene_id": row.before_scene_id, "after_scene_id": row.after_scene_id, "split": row.split, "checksum_sha256": row.checksum_sha256, "locked": True, "created_at": row.created_at} for row in rows]


@router.get("/reference-sets/{reference_set_id}")
def get_reference_set(reference_set_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    row = session.get(ReferenceSet, reference_set_id)
    if not row:
        raise NotFoundError("Reference set not found")
    _project(session, row.project_id, user)
    sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == row.id).order_by(ReferenceSite.site_id)).all()
    return {"id": row.id, "project_id": row.project_id, "aoi_id": row.aoi_id, "before_scene_id": row.before_scene_id, "after_scene_id": row.after_scene_id, "name": row.name, "split": row.split, "coverage": to_shape(row.coverage).__geo_interface__, "source": row.source, "license": row.license, "annotation_protocol": row.annotation_protocol, "checksum_sha256": row.checksum_sha256, "scene_checksums": row.scene_checksums, "locked": True, "sites": [{"site_id": site.site_id, "geometry": to_shape(site.geometry).__geo_interface__, "change_type": site.change_type, "annotator": site.annotator, "reviewer": site.reviewer, "earliest_supported_at": site.earliest_supported_at} for site in sites]}
