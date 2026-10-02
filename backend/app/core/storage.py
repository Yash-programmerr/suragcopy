"""Constrain scene asset references to the local staging directory."""

from pathlib import Path

from app.core.config import get_settings
from app.core.errors import ValidationAppError


def storage_root() -> Path:
    return Path(get_settings().storage_root).resolve()


def staged_asset(relative_name: str) -> Path:
    inbox = storage_root() / "inbox"
    candidate = (inbox / relative_name).resolve()
    if not candidate.is_relative_to(inbox.resolve()) or not candidate.is_file() or candidate.suffix.lower() not in {".tif", ".tiff"}:
        raise ValidationAppError("Scene band must reference an existing GeoTIFF in the local inbox.")
    return candidate


def resolve_storage_path(reference: str) -> Path:
    """Resolve portable asset references, including older /data records."""
    root = storage_root()
    if reference.startswith("/data/"):
        reference = reference[len("/data/"):]
    candidate = Path(reference)
    candidate = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise ValidationAppError("Stored asset is missing or outside local storage.")
    return candidate
