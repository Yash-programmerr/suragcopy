"""Associate processing jobs with their requesting analyst."""

from alembic import op
import sqlalchemy as sa

revision = "0003_job_owner"
down_revision = "0002_processing"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("jobs", sa.Column("requested_by", sa.String(36), nullable=True))
    op.create_foreign_key("fk_jobs_requested_by", "jobs", "users", ["requested_by"], ["id"])
    # No jobs existed before this feature was exposed by the API.
    op.alter_column("jobs", "requested_by", nullable=False)


def downgrade():
    op.drop_constraint("fk_jobs_requested_by", "jobs", type_="foreignkey")
    op.drop_column("jobs", "requested_by")
