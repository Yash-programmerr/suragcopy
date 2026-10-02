"""Revision-safe independent annotation, review and immutable reference publication."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from shapely.geometry import shape, mapping

from app.api.v1.auth import current_user, _hasher
from app.api.v1.datasets import owned_dataset
from app.api.v1.projects import _project, create_aoi, AOIInput
from app.api.v1.reference import import_reference_set, ReferenceImport, CLASSES
from app.core.database import get_sync_db_session
from app.core.errors import ValidationAppError, ConflictError, NotFoundError
from app.models import AnnotationDraft, ProjectReviewer, User, TemporalPair, DatasetPatch, Dataset, Project

router = APIRouter(tags=["annotations"])


class ReviewerInput(BaseModel):
    email: EmailStr
    initial_password: str | None = Field(None, min_length=12, max_length=256)


@router.post("/projects/{project_id}/reviewers", status_code=201)
def add_reviewer(project_id: str, data: ReviewerInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _project(session, project_id, user)
    account = session.scalar(select(User).where(User.email == str(data.email).lower()))
    if account is None:
        if not data.initial_password:
            raise ValidationAppError("New local reviewer accounts need an initial password")
        account = User(email=str(data.email).lower(), password_hash=_hasher.hash(data.initial_password))
        session.add(account)
        session.flush()
    if account.id == user.id:
        raise ValidationAppError("Independent reviewer must be a different person/account")
    if not session.get(ProjectReviewer, (project_id, account.id)):
        session.add(ProjectReviewer(project_id=project_id, user_id=account.id))
    session.commit()
    return {"user_id": account.id, "email": account.email}


class DraftInput(BaseModel):
    pair_id: str
    coverage: dict
    labels: dict
    source: str = Field(min_length=1, max_length=1000)
    license: str = Field(default="Copernicus Sentinel terms; original human annotations", max_length=200)


def validate_content(dataset, pair, content, session):
    from app.api.v1.reference import _polygon
    patch = session.get(DatasetPatch, pair.patch_id)
    coverage = _polygon(content["coverage"], "Reviewed coverage")
    allowed = shape(patch.details["footprint"]).intersection(shape(dataset.request["geometry"]))
    if not allowed.buffer(1e-10).covers(coverage):
        raise ValidationAppError("Coverage must stay inside the selected patch and city")
    labels = content["labels"]
    if labels.get("type") != "FeatureCollection" or not isinstance(labels.get("features"), list):
        raise ValidationAppError("Labels must be a GeoJSON FeatureCollection")
    ids = set()
    for feature in labels["features"]:
        properties = feature.get("properties", {})
        site_id = properties.get("site_id")
        if not site_id or site_id in ids or properties.get("change_type") not in CLASSES:
            raise ValidationAppError("Each label needs a unique site_id and supported change_type")
        ids.add(site_id)
        if not coverage.covers(_polygon(feature.get("geometry", {}), "Label")):
            raise ValidationAppError("Label lies outside reviewed coverage")


def record(draft):
    return {"id": draft.id, "dataset_id": draft.dataset_id, "pair_id": draft.pair_id, "author_id": draft.author_id, "reviewer_id": draft.reviewer_id, "state": draft.state, "revision": draft.revision, "content": draft.content, "history": draft.history, "reference_id": draft.reference_id}


def load(session, draft_id, user):
    draft = session.scalar(select(AnnotationDraft).where(AnnotationDraft.id == draft_id).with_for_update())
    if not draft:
        raise NotFoundError("Annotation not found")
    dataset = owned_dataset(session, draft.dataset_id, user, review=True)
    return draft, dataset


@router.post("/datasets/{dataset_id}/annotations", status_code=201)
def create_draft(dataset_id: str, data: DraftInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    dataset = owned_dataset(session, dataset_id, user)
    pair = session.get(TemporalPair, data.pair_id)
    if not pair or pair.dataset_id != dataset_id:
        raise ValidationAppError("Pair is not part of this dataset")
    content = data.model_dump(exclude={"pair_id"})
    validate_content(dataset, pair, content, session)
    draft = AnnotationDraft(dataset_id=dataset_id, pair_id=pair.id, author_id=user.id, content=content)
    session.add(draft)
    session.commit()
    return record(draft)


@router.get("/datasets/{dataset_id}/annotations")
def list_drafts(dataset_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    owned_dataset(session, dataset_id, user, review=True)
    return [record(r) for r in session.scalars(select(AnnotationDraft).where(AnnotationDraft.dataset_id == dataset_id))]


@router.get("/annotation-inbox")
def inbox(user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    projects = select(ProjectReviewer.project_id).where(ProjectReviewer.user_id == user.id)
    return [record(r) for r in session.scalars(select(AnnotationDraft).join(Dataset).where(Dataset.project_id.in_(projects), AnnotationDraft.state == "submitted"))]


class DraftEdit(BaseModel):
    expected_revision: int
    coverage: dict
    labels: dict
    source: str = Field(min_length=1, max_length=1000)
    license: str = Field(max_length=200)


def audit(draft, user, action, note=""):
    draft.history = [*draft.history, {"action": action, "actor": user.id, "at": datetime.now(timezone.utc).isoformat(), "revision": draft.revision, "note": note, "content": draft.content}]
    draft.revision += 1


@router.patch("/annotations/{draft_id}")
def edit_draft(draft_id: str, data: DraftEdit, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    draft, dataset = load(session, draft_id, user)
    if draft.author_id != user.id or draft.state != "draft" or draft.revision != data.expected_revision:
        raise ConflictError("Only the author may edit the current draft revision")
    content = data.model_dump(exclude={"expected_revision"})
    validate_content(dataset, session.get(TemporalPair, draft.pair_id), content, session)
    draft.content = content
    audit(draft, user, "edited")
    session.commit()
    return record(draft)


class RevisionInput(BaseModel):
    expected_revision: int
    note: str = Field(default="", max_length=2000)


@router.post("/annotations/{draft_id}/submit")
def submit(draft_id: str, data: RevisionInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    draft, _ = load(session, draft_id, user)
    if draft.author_id != user.id or draft.state != "draft" or draft.revision != data.expected_revision:
        raise ConflictError("Draft revision is not eligible for submission")
    draft.state = "submitted"
    audit(draft, user, "submitted")
    session.commit()
    return record(draft)


class ReviewInput(RevisionInput):
    approve: bool


@router.post("/annotations/{draft_id}/review")
def review(draft_id: str, data: ReviewInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    draft, dataset = load(session, draft_id, user)
    if draft.author_id == user.id or not session.get(ProjectReviewer, (dataset.project_id, user.id)):
        raise ValidationAppError("Review requires an authorized independent reviewer account")
    if draft.state != "submitted" or draft.revision != data.expected_revision:
        raise ConflictError("Submitted revision changed")
    if not data.approve and not data.note.strip():
        raise ValidationAppError("Requested corrections need a reason")
    draft.state, draft.reviewer_id = ("reviewed", user.id) if data.approve else ("draft", None)
    audit(draft, user, "approved" if data.approve else "corrections_requested", data.note)
    session.commit()
    return record(draft)


@router.post("/annotations/{draft_id}/publish")
def publish(draft_id: str, data: RevisionInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    draft, dataset = load(session, draft_id, user)
    _project(session, dataset.project_id, user)
    if draft.state != "reviewed" or draft.revision != data.expected_revision:
        raise ConflictError("Publish requires the independently reviewed revision")
    pair = session.get(TemporalPair, draft.pair_id)
    patch = session.get(DatasetPatch, pair.patch_id)
    author, reviewer = session.get(User, draft.author_id), session.get(User, draft.reviewer_id)
    import copy
    content = copy.deepcopy(draft.content)
    for feature in content["labels"]["features"]:
        feature["properties"].update(annotator=author.email, reviewer=reviewer.email)
    session.info["defer_commit"] = True
    aoi = create_aoi(dataset.project_id, AOIInput(name=f"Reviewed {draft.id[:8]}", geometry=content["coverage"]), user, session)
    result = import_reference_set(dataset.project_id, ReferenceImport(name=f"City reference {draft.id[:8]}", aoi_id=aoi["id"], before_scene_id=pair.before_id, after_scene_id=pair.after_id, split=patch.split, annotation_protocol="surag-city-reviewed-v2", **content), user, session)
    session.info.pop("defer_commit", None)
    draft.state, draft.reference_id = "locked", result["id"]
    audit(draft, user, "published")
    session.commit()
    return record(draft)
