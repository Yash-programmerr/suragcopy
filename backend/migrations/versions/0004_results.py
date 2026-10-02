"""Analysis artifact references, candidates and append-only reviews."""

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry

revision = "0004_results"
down_revision = "0003_job_owner"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("analysis_runs", sa.Column("result_path", sa.Text()))
    op.add_column("analysis_runs", sa.Column("valid_fraction", sa.Float()))
    op.create_table("candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("geometry", Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True), nullable=False),
        sa.Column("area_m2", sa.Float(), nullable=False),
        sa.Column("change_score", sa.Float(), nullable=False),
        sa.Column("change_type", sa.String(40), nullable=False),
        sa.Column("review_status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_candidates_run_score", "candidates", ["run_id", "change_score"])
    op.create_table("reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("candidate_id", sa.String(36), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("model_version", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reviews_candidate_created", "reviews", ["candidate_id", "created_at"])


def downgrade():
    op.drop_index("ix_reviews_candidate_created", table_name="reviews")
    op.drop_table("reviews")
    op.drop_index("ix_candidates_run_score", table_name="candidates")
    op.drop_table("candidates")
    op.drop_column("analysis_runs", "valid_fraction")
    op.drop_column("analysis_runs", "result_path")
