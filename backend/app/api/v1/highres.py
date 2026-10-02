"""Local, image-space building-change review for paired high-resolution RGB images."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import current_user
from app.api.v1.projects import _investigation
from app.core.database import get_sync_db_session
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.storage import storage_root
from app.models import HighResPair, Job, User
from app.workers.tasks import dispatch

router = APIRouter(tags=["high-resolution-change"])
PAIR_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")


class PairInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ReviewInput(BaseModel):
    decision: str = Field(pattern="^(confirm|reject)$")


def _digest(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _image(folder: Path, stem: str) -> Path:
    matches = [folder / f"{stem}{suffix}" for suffix in IMAGE_SUFFIXES if (folder / f"{stem}{suffix}").is_file()]
    if len(matches) != 1:
        raise ValidationAppError(f"Place exactly one {stem}.png or {stem}.jpg in {folder}.")
    path = matches[0].resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValidationAppError("Image must stay inside the V1 high-resolution directory.")
    return path


def _pair(session: Session, pair_id: str, user: User, lock: bool = False) -> HighResPair:
    query = select(HighResPair).where(HighResPair.id == pair_id)
    if lock:
        query = query.with_for_update()
    pair = session.scalar(query)
    if not pair:
        raise NotFoundError("Image pair not found.")
    _investigation(session, pair.investigation_id, user)
    return pair


def _json(pair: HighResPair) -> dict:
    results = pair.results or []
    return {"id": pair.id, "investigation_id": pair.investigation_id, "name": pair.name,
            "status": pair.status, "model_version": pair.model_version, "error": pair.error,
            "candidates": results, "verified_count": sum(row["review_status"] == "confirmed" for row in results),
            "created_at": pair.created_at}


def _unchanged(pair: HighResPair) -> None:
    root = storage_root()
    for reference, expected in ((pair.before_path, pair.before_sha256), (pair.after_path, pair.after_sha256)):
        path = (root / reference).resolve()
        if not path.is_relative_to(root) or not path.is_file() or _digest(path) != expected:
            raise ConflictError("Pair images changed after registration. Restore them or register a new pair.")


@router.get("/investigations/{investigation_id}/highres-pairs")
def list_pairs(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    return [_json(row) for row in session.scalars(select(HighResPair).where(HighResPair.investigation_id == investigation_id).order_by(HighResPair.created_at.desc())).all()]


@router.get("/investigations/{investigation_id}/highres-directory")
def highres_directory(investigation_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    return {"directory": str(storage_root() / "highres" / investigation_id)}


@router.post("/investigations/{investigation_id}/highres-pairs", status_code=201)
def register_pair(investigation_id: str, data: PairInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    _investigation(session, investigation_id, user)
    if not PAIR_NAME.fullmatch(data.name):
        raise ValidationAppError("Pair name may contain only letters, digits, hyphen and underscore.")
    if session.scalar(select(HighResPair).where(HighResPair.investigation_id == investigation_id, HighResPair.name == data.name)):
        raise ConflictError("This pair is already registered. Use a new name for revised images.")
    folder = (storage_root() / "highres" / investigation_id / data.name).resolve()
    if not folder.is_relative_to((storage_root() / "highres").resolve()):
        raise ValidationAppError("Invalid pair directory.")
    before, after = _image(folder, "before"), _image(folder, "after")
    try:
        with Image.open(before) as left, Image.open(after) as right:
            if left.width * left.height > 20_000_000 or right.width * right.height > 20_000_000:
                raise ValidationAppError("Image exceeds 20 million pixels.")
            left.load()
            right.load()
            left_size = ImageOps.exif_transpose(left).size
            right_size = ImageOps.exif_transpose(right).size
            if left_size != right_size or min(left_size) < 256 or left_size[0] * left_size[1] > 20_000_000:
                raise ValidationAppError("Before and after must have the same dimensions, at least 256 px per side and at most 20 million pixels.")
    except (OSError, UnidentifiedImageError) as exc:
        raise ValidationAppError("Before or after image is unreadable.") from exc
    row = HighResPair(investigation_id=investigation_id, name=data.name,
                      before_path=str(before.relative_to(storage_root())), after_path=str(after.relative_to(storage_root())),
                      before_sha256=_digest(before), after_sha256=_digest(after), status="ready")
    session.add(row)
    session.commit()
    return _json(row)


@router.get("/highres-pairs/{pair_id}")
def get_pair(pair_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    return _json(_pair(session, pair_id, user))


@router.post("/highres-pairs/{pair_id}/detect", status_code=202)
def detect(pair_id: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    pair = _pair(session, pair_id, user, lock=True)
    if pair.status in {"queued", "running"}:
        raise ConflictError("Detection is already running.")
    if pair.status == "completed":
        raise ConflictError("This pair has already been processed. Use a new pair name for a new run.")
    job = Job(requested_by=user.id, kind="highres_detect", target_id=pair.id, state="queued", stage="queued", progress=0)
    pair.status, pair.error = "queued", None
    session.add(job)
    session.commit()
    try:
        dispatch(job.id, job.kind)
    except Exception:
        pass  # The periodic dispatcher retries committed jobs.
    return {"pair_id": pair.id, "job_id": job.id, "status": pair.status}


@router.get("/highres-pairs/{pair_id}/images/{kind}")
def pair_image(pair_id: str, kind: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    pair = _pair(session, pair_id, user)
    _unchanged(pair)
    if kind not in {"before", "after", "overlay", "aligned-after"}:
        raise NotFoundError("Image not found.")
    reference = pair.before_path if kind == "before" else pair.after_path if kind == "after" else f"highres/{pair.investigation_id}/{pair.name}/{kind}.png"
    path = (storage_root() / reference).resolve()
    if not path.is_relative_to(storage_root()) or not path.is_file() or (kind in {"overlay", "aligned-after"} and pair.status != "completed"):
        raise NotFoundError("Image not found.")
    return FileResponse(path, media_type="image/png" if path.suffix == ".png" else "image/jpeg")


@router.get("/highres-pairs/{pair_id}/candidates/{candidate_id}/images/{kind}")
def candidate_image(pair_id: str, candidate_id: str, kind: str, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    pair = _pair(session, pair_id, user)
    _unchanged(pair)
    if pair.status != "completed" or kind not in {"before", "after"}:
        raise NotFoundError("Candidate evidence not found.")
    candidate = next((row for row in (pair.results or []) if row["id"] == candidate_id), None)
    if not candidate:
        raise NotFoundError("Candidate not found.")
    reference = pair.before_path if kind == "before" else f"highres/{pair.investigation_id}/{pair.name}/aligned-after.png"
    path = (storage_root() / reference).resolve()
    if not path.is_relative_to(storage_root()) or not path.is_file():
        raise NotFoundError("Candidate evidence not found.")
    with Image.open(path) as source:
        source = ImageOps.exif_transpose(source).convert("RGB")
        x0, y0, x1, y1 = candidate["bbox"]
        crop = source.crop((max(0, x0 - 32), max(0, y0 - 32), min(source.width, x1 + 32), min(source.height, y1 + 32)))
        output = BytesIO()
        crop.save(output, format="PNG")
        output.seek(0)
    return StreamingResponse(output, media_type="image/png")


@router.post("/highres-pairs/{pair_id}/candidates/{candidate_id}/review")
def review_candidate(pair_id: str, candidate_id: str, data: ReviewInput, user: User = Depends(current_user), session: Session = Depends(get_sync_db_session)):
    pair = _pair(session, pair_id, user, lock=True)
    _unchanged(pair)
    if pair.status != "completed":
        raise ConflictError("Detection must complete before review.")
    rows = [dict(row) for row in (pair.results or [])]
    target = next((row for row in rows if row["id"] == candidate_id), None)
    if not target:
        raise NotFoundError("Candidate not found.")
    target["review_status"] = "confirmed" if data.decision == "confirm" else "rejected"
    target["reviewer_id"] = user.id
    pair.results = rows
    session.commit()
    return _json(pair)
