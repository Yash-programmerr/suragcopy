"""India datasets, durable acquisition, reviewed annotation and training runs."""
from alembic import op
import sqlalchemy as sa

revision = "0011_city_datasets"
down_revision = "0010_export_bundles"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("scenes", sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True))
    op.create_index("ix_scenes_project_id", "scenes", ["project_id"])
    op.execute("ALTER TABLE scenes ALTER COLUMN footprint TYPE geometry(Geometry,4326) USING footprint::geometry(Geometry,4326)")
    op.add_column("scene_assets", sa.Column("stored_resolution_m", sa.Integer(), nullable=True))
    op.add_column("scene_assets", sa.Column("dtype", sa.String(20), nullable=True))
    op.add_column("scene_assets", sa.Column("scale", sa.Float(), nullable=True))
    op.add_column("scene_assets", sa.Column("offset", sa.Float(), nullable=True))
    op.add_column("scene_assets", sa.Column("grid_id", sa.String(64), nullable=True))
    op.create_table('datasets',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('state', sa.String(length=30), nullable=False),
        sa.Column('request', sa.JSON(), nullable=False),
        sa.Column('plan', sa.JSON(), nullable=False),
        sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_datasets_project_id', 'datasets', ['project_id'])
    op.create_table('project_reviewers',
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True, nullable=False),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True, nullable=False),
    )
    op.create_table('training_runs',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete=None), nullable=False),
        sa.Column('state', sa.String(length=30), nullable=False),
        sa.Column('specification', sa.JSON(), nullable=False),
        sa.Column('metrics', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_training_runs_project_id', 'training_runs', ['project_id'])
    op.create_table('analysis_batches',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete=None), nullable=False),
        sa.Column('state', sa.String(length=30), nullable=False),
        sa.Column('specification', sa.JSON(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
    )
    op.create_index('ix_analysis_batches_dataset_id', 'analysis_batches', ['dataset_id'])
    op.create_table('dataset_observations',
        sa.Column('id', sa.String(length=36), sa.ForeignKey('scenes.id', ondelete=None), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('key', sa.String(length=250), nullable=False),
        sa.UniqueConstraint('dataset_id', 'key'),
    )
    op.create_index('ix_dataset_observations_dataset_id', 'dataset_observations', ['dataset_id'])
    op.create_table('dataset_patches',
        sa.Column('id', sa.String(length=64), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('split', sa.String(length=20), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
    )
    op.create_index('ix_dataset_patches_dataset_id', 'dataset_patches', ['dataset_id'])
    op.create_table('dataset_scenes',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('asset_id', sa.String(length=300), nullable=False),
        sa.Column('scene_id', sa.String(length=36), sa.ForeignKey('scenes.id', ondelete=None), nullable=True),
        sa.Column('observation_key', sa.String(length=250), nullable=False),
        sa.Column('state', sa.String(length=30), nullable=False),
        sa.Column('metadata', sa.JSON(), nullable=False),
        sa.UniqueConstraint('dataset_id', 'asset_id'),
    )
    op.create_index('ix_dataset_scenes_observation_key', 'dataset_scenes', ['observation_key'])
    op.create_index('ix_dataset_scenes_dataset_id', 'dataset_scenes', ['dataset_id'])
    op.create_table('dataset_versions',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('manifest', sa.JSON(), nullable=False),
        sa.Column('checksum', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('dataset_id', 'checksum'),
    )
    op.create_index('ix_dataset_versions_dataset_id', 'dataset_versions', ['dataset_id'])
    op.create_table('download_units',
        sa.Column('id', sa.String(length=64), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', sa.String(length=36), sa.ForeignKey('dataset_scenes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('state', sa.String(length=30), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
    )
    op.create_index('ix_download_units_dataset_id', 'download_units', ['dataset_id'])
    op.create_index('ix_download_units_source_id', 'download_units', ['source_id'])
    op.create_table('patch_observations',
        sa.Column('id', sa.String(length=64), primary_key=True, nullable=False),
        sa.Column('patch_id', sa.String(length=64), sa.ForeignKey('dataset_patches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('observation_id', sa.String(length=36), sa.ForeignKey('dataset_observations.id', ondelete=None), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
    )
    op.create_index('ix_patch_observations_patch_id', 'patch_observations', ['patch_id'])
    op.create_index('ix_patch_observations_observation_id', 'patch_observations', ['observation_id'])
    op.create_table('temporal_pairs',
        sa.Column('id', sa.String(length=64), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('patch_id', sa.String(length=64), sa.ForeignKey('dataset_patches.id', ondelete=None), nullable=False),
        sa.Column('before_id', sa.String(length=36), sa.ForeignKey('scenes.id', ondelete=None), nullable=False),
        sa.Column('after_id', sa.String(length=36), sa.ForeignKey('scenes.id', ondelete=None), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.UniqueConstraint('patch_id', 'before_id', 'after_id'),
    )
    op.create_index('ix_temporal_pairs_patch_id', 'temporal_pairs', ['patch_id'])
    op.create_index('ix_temporal_pairs_dataset_id', 'temporal_pairs', ['dataset_id'])
    op.create_table('annotation_drafts',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id', ondelete=None), nullable=False),
        sa.Column('pair_id', sa.String(length=64), sa.ForeignKey('temporal_pairs.id', ondelete=None), nullable=False),
        sa.Column('author_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete=None), nullable=False),
        sa.Column('reviewer_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete=None), nullable=True),
        sa.Column('state', sa.String(length=20), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('content', sa.JSON(), nullable=False),
        sa.Column('history', sa.JSON(), nullable=False),
        sa.Column('reference_id', sa.String(length=36), sa.ForeignKey('reference_sets.id', ondelete=None), nullable=True),
    )
    op.create_index('ix_annotation_drafts_dataset_id', 'annotation_drafts', ['dataset_id'])

def downgrade():
    op.drop_table('annotation_drafts')
    op.drop_table('temporal_pairs')
    op.drop_table('patch_observations')
    op.drop_table('download_units')
    op.drop_table('dataset_versions')
    op.drop_table('dataset_scenes')
    op.drop_table('dataset_patches')
    op.drop_table('dataset_observations')
    op.drop_table('analysis_batches')
    op.drop_table('training_runs')
    op.drop_table('project_reviewers')
    op.drop_table('datasets')
    for name in ("stored_resolution_m", "dtype", "scale", "offset", "grid_id"):
        op.drop_column("scene_assets", name)
    op.drop_index("ix_scenes_project_id", "scenes")
    op.drop_column("scenes", "project_id")
    # Keep generic polygon geometry: downgrading must not discard multipart footprints.
