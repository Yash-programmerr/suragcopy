"""Track asynchronous, checksummed analysis export bundles."""

from alembic import op
import sqlalchemy as sa

revision = "0010_export_bundles"
down_revision = "0009_prediction_evaluation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "export_bundles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("analysis_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("storage_path", sa.Text()),
        sa.Column("checksum_sha256", sa.String(64)),
        sa.Column("manifest", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("export_bundles")
