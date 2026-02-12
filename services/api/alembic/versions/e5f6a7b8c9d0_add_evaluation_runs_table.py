"""Add evaluation_runs table for persistent eval results.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-02-12
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evaluation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("experiment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("checkpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("model_checkpoints.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_type", sa.String(20), nullable=False),
        sa.Column("dataset_version", sa.Integer, nullable=True),
        sa.Column("dataset_snapshot_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("dataset_snapshots.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("task_id", sa.String(255), nullable=True),
        sa.Column("metrics", postgresql.JSON, nullable=True),
        sa.Column("triggered_by", sa.String(20), nullable=False, server_default="auto"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_runs_project", "evaluation_runs", ["project_id"])
    op.create_index("ix_eval_runs_experiment", "evaluation_runs", ["experiment_id"])
    op.create_index("ix_eval_runs_checkpoint_dataset", "evaluation_runs", ["checkpoint_id", "dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_eval_runs_checkpoint_dataset", table_name="evaluation_runs")
    op.drop_index("ix_eval_runs_experiment", table_name="evaluation_runs")
    op.drop_index("ix_eval_runs_project", table_name="evaluation_runs")
    op.drop_table("evaluation_runs")
