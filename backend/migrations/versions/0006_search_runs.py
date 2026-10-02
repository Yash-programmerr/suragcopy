"""Durable asynchronous semantic searches."""

from alembic import op
import sqlalchemy as sa

revision = "0006_search_runs"
down_revision = "0005_scene_embeddings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "search_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("investigation_id", sa.String(36), sa.ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("results", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_search_runs_investigation_created", "search_runs", ["investigation_id", "created_at"])


def downgrade():
    op.drop_index("ix_search_runs_investigation_created", table_name="search_runs")
    op.drop_table("search_runs")
