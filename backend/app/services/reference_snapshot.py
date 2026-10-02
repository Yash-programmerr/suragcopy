"""Deterministic checksums for reviewed reference geometries and labels."""
from geoalchemy2.shape import to_shape
from sqlalchemy import select
from app.models import ReferenceSite
from app.services.dataset_utils import identity


def label_checksums(session, references):
    return {reference.id: identity([{
        "site_id": site.site_id,
        "geometry_wkb": to_shape(site.geometry).wkb_hex,
        "change_type": site.change_type,
        "annotator": site.annotator,
        "reviewer": site.reviewer,
        "earliest_supported_at": site.earliest_supported_at.isoformat() if site.earliest_supported_at else None,
    } for site in session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id).order_by(ReferenceSite.site_id))]) for reference in references}
