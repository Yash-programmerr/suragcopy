"""Scene catalog and durable processing records."""

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry

revision = "0002_processing"
down_revision = "0001_platform"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("scenes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_id", sa.String(200), nullable=False, unique=True),
        sa.Column("acquisition_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("footprint", Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True), nullable=False),
        sa.Column("crs", sa.String(80), nullable=False),
        sa.Column("state", sa.String(30), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_scenes_acquisition_time", "scenes", ["acquisition_time"])
    op.create_table("scene_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scene_id", sa.String(36), sa.ForeignKey("scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("band", sa.String(12), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("native_resolution_m", sa.Integer(), nullable=False),
        sa.UniqueConstraint("scene_id", "band", name="uq_scene_band"),
    )
    op.create_table("analysis_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("investigation_id", sa.String(36), sa.ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("before_scene_id", sa.String(36), sa.ForeignKey("scenes.id"), nullable=False),
        sa.Column("after_scene_id", sa.String(36), sa.ForeignKey("scenes.id"), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table("jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("target_id", sa.String(36), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("stage", sa.String(40), nullable=False),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_jobs_kind_target", "jobs", ["kind", "target_id"])


def downgrade():
    op.drop_index("ix_jobs_kind_target", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("analysis_runs")
    op.drop_table("scene_assets")
    op.drop_index("ix_scenes_acquisition_time", table_name="scenes")
    op.drop_table("scenes")
