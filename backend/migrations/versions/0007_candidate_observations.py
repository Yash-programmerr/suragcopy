"""Record first supported observation and per-scene evidence for candidates."""

from alembic import op
import sqlalchemy as sa

revision = "0007_candidate_observations"
down_revision = "0006_search_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("candidates", sa.Column("earliest_supported_at", sa.DateTime(timezone=True)))
    op.add_column("candidates", sa.Column("observation_evidence", sa.JSON()))


def downgrade():
    op.drop_column("candidates", "observation_evidence")
    op.drop_column("candidates", "earliest_supported_at")
