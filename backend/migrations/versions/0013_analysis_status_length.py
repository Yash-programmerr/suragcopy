"""Allow the insufficient_evidence analysis outcome."""

from alembic import op
import sqlalchemy as sa

revision = "0013_analysis_status_length"
down_revision = "0012_archives"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("analysis_runs", "status", existing_type=sa.String(20), type_=sa.String(32), existing_nullable=False)


def downgrade():
    op.alter_column("analysis_runs", "status", existing_type=sa.String(32), type_=sa.String(20), existing_nullable=False)
