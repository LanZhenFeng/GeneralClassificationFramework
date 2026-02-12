"""P4: add training_config_templates table and experiment tags/notes.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-02-12 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── training_config_templates table ──
    op.create_table(
        "training_config_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("config", postgresql.JSON(), nullable=False),
        sa.Column("source_experiment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tags", postgresql.JSON(), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_config_templates_project_name"),
    )

    # ── experiments: add tags and notes columns ──
    op.add_column("experiments", sa.Column("tags", postgresql.JSON(), nullable=True))
    op.add_column("experiments", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("experiments", "notes")
    op.drop_column("experiments", "tags")
    op.drop_table("training_config_templates")
