"""Native high-resolution image pairs and durable human review."""

from alembic import op
import sqlalchemy as sa

revision = "0011_highres_pairs"
down_revision = "0010_export_bundles"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "highres_pairs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("investigation_id", sa.String(36), sa.ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("before_path", sa.Text(), nullable=False),
        sa.Column("after_path", sa.Text(), nullable=False),
        sa.Column("before_sha256", sa.String(64), nullable=False),
        sa.Column("after_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("model_version", sa.String(100)),
        sa.Column("results", sa.JSON()),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("investigation_id", "name", name="uq_highres_pair_name"),
    )


def downgrade():
    op.drop_table("highres_pairs")
