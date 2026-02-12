"""P2: add registered_models and model_versions tables
for project-level model registry.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-02-12 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── registered_models table ──
    op.create_table(
        "registered_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("champion_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("tags", postgresql.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_registered_models_project_name"),
    )

    # ── model_versions table ──
    op.create_table(
        "model_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("registered_model_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("registered_models.id", ondelete="CASCADE"), nullable=False),
        sa.Column("checkpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("model_checkpoints.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(20), server_default="staging", nullable=False),
        sa.Column("metrics", postgresql.JSON(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("registered_model_id", "version", name="uq_model_versions_model_version"),
    )

    op.create_index(
        "ix_model_versions_registered_model_id",
        "model_versions",
        ["registered_model_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_model_versions_registered_model_id", table_name="model_versions")
    op.drop_table("model_versions")
    op.drop_table("registered_models")
