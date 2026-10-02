"""Versioned, spatially indexed Sentinel-2 tile embeddings."""

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector

revision = "0005_scene_embeddings"
down_revision = "0004_results"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "scene_embeddings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scene_id", sa.String(36), sa.ForeignKey("scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_version", sa.String(100), nullable=False),
        sa.Column("tile_row", sa.Integer(), nullable=False),
        sa.Column("tile_col", sa.Integer(), nullable=False),
        sa.Column("footprint", Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True), nullable=False),
        sa.Column("quality_fraction", sa.Float(), nullable=False),
        sa.Column("embedding", Vector(512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("scene_id", "model_version", "tile_row", "tile_col", name="uq_scene_embedding_tile"),
        sa.CheckConstraint("quality_fraction >= 0 AND quality_fraction <= 1", name="scene_embedding_quality_range"),
    )
    op.create_index("ix_scene_embeddings_model", "scene_embeddings", ["model_version"])
    op.create_index("ix_scene_embeddings_cosine", "scene_embeddings", ["embedding"], postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"})


def downgrade():
    op.drop_index("ix_scene_embeddings_cosine", table_name="scene_embeddings")
    op.drop_index("ix_scene_embeddings_model", table_name="scene_embeddings")
    op.drop_table("scene_embeddings")
