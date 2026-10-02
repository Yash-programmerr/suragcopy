"""Archive projects and investigations without deleting their data."""

from alembic import op
import sqlalchemy as sa

revision = "0012_archives"
down_revision = "0011_city_datasets"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("investigations", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("investigations", "archived_at")
    op.drop_column("projects", "archived_at")
