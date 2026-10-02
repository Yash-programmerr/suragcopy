"""Immutable geospatial reference sets and site labels."""

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry

revision = "0008_reference_sets"
down_revision = "0007_candidate_observations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reference_sets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aoi_id", sa.String(36), sa.ForeignKey("aois.id"), nullable=False),
        sa.Column("before_scene_id", sa.String(36), sa.ForeignKey("scenes.id"), nullable=False),
        sa.Column("after_scene_id", sa.String(36), sa.ForeignKey("scenes.id"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("split", sa.String(20), nullable=False),
        sa.Column("coverage", Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("license", sa.String(200), nullable=False),
        sa.Column("annotation_protocol", sa.String(80), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("scene_checksums", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("split IN ('train', 'calibration', 'holdout')", name="reference_sets_split"),
        sa.UniqueConstraint("project_id", "checksum_sha256", name="uq_reference_set_checksum"),
    )
    op.create_index("ix_reference_sets_project_split", "reference_sets", ["project_id", "split"])
    op.create_table(
        "reference_sites",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("reference_set_id", sa.String(36), sa.ForeignKey("reference_sets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("site_id", sa.String(120), nullable=False),
        sa.Column("geometry", Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True), nullable=False),
        sa.Column("change_type", sa.String(40), nullable=False),
        sa.Column("annotator", sa.String(160), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=False),
        sa.Column("earliest_supported_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("reference_set_id", "site_id", name="uq_reference_site_id"),
    )


def downgrade():
    op.drop_table("reference_sites")
    op.drop_index("ix_reference_sets_project_split", table_name="reference_sets")
    op.drop_table("reference_sets")
