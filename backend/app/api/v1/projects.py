"""Owned projects, investigations and AOIs."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from geoalchemy2.shape import to_shape
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.core.database import get_sync_db_session
from app.core.errors import NotFoundError, ValidationAppError
from app.core.geo import validate_aoi
from app.models import AreaOfInterest, Investigation, Project, User

router = APIRouter(tags=["projects"])


class NameInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class AOIInput(NameInput):
    geometry: dict[str, Any]


class InvestigationInput(NameInput):
    query: str = Field(default="", max_length=2000)
    aoi_id: str | None = None


class InvestigationEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    query: str | None = Field(default=None, max_length=2000)
    aoi_id: str | None = None


def _project(session: Session, project_id: str, user: User) -> Project:
    project = session.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    if not project:
        raise NotFoundError("Project not found.")
    return project


def _aoi(session: Session, aoi_id: str, project_id: str) -> AreaOfInterest:
    aoi = session.scalar(select(AreaOfInterest).where(AreaOfInterest.id == aoi_id, AreaOfInterest.project_id == project_id))
    if not aoi:
        raise NotFoundError("Area of interest not found in this project.")
    return aoi


def _investigation(session: Session, investigation_id: str, user: User) -> Investigation:
    investigation = session.scalar(select(Investigation).join(Project).where(Investigation.id == investigation_id, Project.owner_id == user.id))
    if not investigation:
        raise NotFoundError("Investigation not found.")
    return investigation


def _project_json(project: Project):
    return {"id": project.id, "name": project.name, "created_at": project.created_at}


def _aoi_json(aoi: AreaOfInterest):
    return {"id": aoi.id, "project_id": aoi.project_id, "name": aoi.name, "geometry": to_shape(aoi.geometry).__geo_interface__, "area_km2": aoi.area_km2, "created_at": aoi.created_at}


def _investigation_json(investigation: Investigation):
    return {"id": investigation.id, "project_id": investigation.project_id, "aoi_id": investigation.aoi_id, "name": investigation.name, "query": investigation.query, "status": investigation.status, "saved": investigation.saved, "created_at": investigation.created_at, "updated_at": investigation.updated_at}


@router.get("/projects")
def list_projects(user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return [_project_json(row) for row in session.scalars(select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.desc())).all()]


@router.post("/projects", status_code=201)
def create_project(data: NameInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    project = Project(owner_id=user.id, name=data.name.strip())
    if not project.name:
        raise ValidationAppError("Project name cannot be blank.")
    session.add(project)
    session.commit()
    session.refresh(project)
    return _project_json(project)


@router.get("/projects/{project_id}")
def get_project(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return _project_json(_project(session, project_id, user))


@router.patch("/projects/{project_id}")
def edit_project(project_id: str, data: NameInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    project = _project(session, project_id, user)
    project.name = data.name.strip()
    if not project.name:
        raise ValidationAppError("Project name cannot be blank.")
    session.commit()
    return _project_json(project)


@router.get("/projects/{project_id}/aois")
def list_aois(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    return [_aoi_json(row) for row in session.scalars(select(AreaOfInterest).where(AreaOfInterest.project_id == project_id).order_by(AreaOfInterest.created_at.desc())).all()]


@router.post("/projects/{project_id}/aois", status_code=201)
def create_aoi(project_id: str, data: AOIInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    geometry, area_km2, _ = validate_aoi(data.geometry)
    aoi = AreaOfInterest(project_id=project_id, name=data.name.strip(), geometry=geometry, area_km2=area_km2)
    if not aoi.name:
        raise ValidationAppError("AOI name cannot be blank.")
    session.add(aoi)
    session.commit()
    session.refresh(aoi)
    return _aoi_json(aoi)


@router.patch("/projects/{project_id}/aois/{aoi_id}")
def edit_aoi(project_id: str, aoi_id: str, data: AOIInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    aoi = _aoi(session, aoi_id, project_id)
    geometry, area_km2, _ = validate_aoi(data.geometry)
    aoi.name, aoi.geometry, aoi.area_km2 = data.name.strip(), geometry, area_km2
    if not aoi.name:
        raise ValidationAppError("AOI name cannot be blank.")
    session.commit()
    session.refresh(aoi)
    return _aoi_json(aoi)


@router.get("/projects/{project_id}/investigations")
def list_investigations(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    return [_investigation_json(row) for row in session.scalars(select(Investigation).where(Investigation.project_id == project_id).order_by(Investigation.updated_at.desc())).all()]


@router.get("/investigations")
def all_investigations(user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return [_investigation_json(row) for row in session.scalars(select(Investigation).join(Project).where(Project.owner_id == user.id).order_by(Investigation.updated_at.desc())).all()]


@router.post("/projects/{project_id}/investigations", status_code=201)
def create_investigation(project_id: str, data: InvestigationInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    if data.aoi_id:
        _aoi(session, data.aoi_id, project_id)
    investigation = Investigation(project_id=project_id, aoi_id=data.aoi_id, name=data.name.strip(), query=data.query.strip(), status="ready" if data.aoi_id else "draft")
    if not investigation.name:
        raise ValidationAppError("Investigation name cannot be blank.")
    session.add(investigation)
    session.commit()
    session.refresh(investigation)
    return _investigation_json(investigation)


@router.get("/investigations/{investigation_id}")
def get_investigation(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return _investigation_json(_investigation(session, investigation_id, user))


@router.patch("/investigations/{investigation_id}")
def edit_investigation(investigation_id: str, data: InvestigationEdit, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    investigation = _investigation(session, investigation_id, user)
    changes = data.model_fields_set
    if "name" in changes:
        investigation.name = (data.name or "").strip()
        if not investigation.name:
            raise ValidationAppError("Investigation name cannot be blank.")
    if "query" in changes:
        investigation.query = (data.query or "").strip()
    if "aoi_id" in changes:
        if data.aoi_id:
            _aoi(session, data.aoi_id, investigation.project_id)
        investigation.aoi_id = data.aoi_id
        investigation.status = "ready" if data.aoi_id else "draft"
    investigation.updated_at = datetime.now().astimezone()
    session.commit()
    return _investigation_json(investigation)


@router.put("/investigations/{investigation_id}/saved")
def save_investigation(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    investigation = _investigation(session, investigation_id, user)
    investigation.saved = True
    session.commit()
    return _investigation_json(investigation)


@router.delete("/investigations/{investigation_id}/saved")
def unsave_investigation(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    investigation = _investigation(session, investigation_id, user)
    investigation.saved = False
    session.commit()
    return _investigation_json(investigation)
