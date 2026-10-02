"""Separate immutable model outputs, policy versions, and analyst revisions."""

from alembic import op
import sqlalchemy as sa

revision = "0009_prediction_evaluation"
down_revision = "0008_reference_sets"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("candidates", sa.Column("revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("reviews", sa.Column("corrected_type", sa.String(40)))
    op.add_column("reviews", sa.Column("prior_revision", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "model_artifacts",
        sa.Column("version", sa.String(100), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "decision_policies",
        sa.Column("version", sa.String(100), primary_key=True),
        sa.Column("detector_version", sa.String(100), sa.ForeignKey("model_artifacts.version"), nullable=False),
        sa.Column("classifier_version", sa.String(100), sa.ForeignKey("model_artifacts.version"), nullable=False),
        sa.Column("class_thresholds", sa.JSON(), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "candidate_predictions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("candidate_id", sa.String(36), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("detector_version", sa.String(100), nullable=False),
        sa.Column("classifier_version", sa.String(100), nullable=False),
        sa.Column("policy_version", sa.String(100), nullable=False),
        sa.Column("predicted_type", sa.String(40), nullable=False),
        sa.Column("class_probabilities", sa.JSON(), nullable=False),
        sa.Column("decision_bucket", sa.String(30), nullable=False),
        sa.Column("rank_score", sa.Float(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("candidate_id", "policy_version", name="uq_candidate_policy_prediction"),
    )
    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("reference_set_id", sa.String(36), sa.ForeignKey("reference_sets.id"), nullable=False),
        sa.Column("analysis_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("policy_version", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("report", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("reference_set_id", "analysis_run_id", "policy_version", name="uq_reference_analysis_policy_eval"),
    )


def downgrade():
    op.drop_table("evaluation_runs")
    op.drop_table("candidate_predictions")
    op.drop_table("decision_policies")
    op.drop_table("model_artifacts")
    op.drop_column("reviews", "prior_revision")
    op.drop_column("reviews", "corrected_type")
    op.drop_column("candidates", "revision")
