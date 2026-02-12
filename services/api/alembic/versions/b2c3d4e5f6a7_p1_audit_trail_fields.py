"""P1: add audit trail fields for AL iterations, annotations,
and queue provenance.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-02-12 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── ALIteration: 直接关联实验和快照 ──
    op.add_column('al_iterations', sa.Column(
        'experiment_id', sa.UUID(), nullable=True,
    ))
    op.add_column('al_iterations', sa.Column(
        'train_snapshot_id', sa.UUID(), nullable=True,
    ))
    op.add_column('al_iterations', sa.Column(
        'status', sa.String(length=30), nullable=True,
    ))

    op.create_foreign_key(
        'fk_al_iterations_experiment_id', 'al_iterations', 'experiments',
        ['experiment_id'], ['id'], ondelete='SET NULL',
    )
    op.create_foreign_key(
        'fk_al_iterations_train_snapshot_id', 'al_iterations', 'dataset_snapshots',
        ['train_snapshot_id'], ['id'], ondelete='SET NULL',
    )

    # ── Annotation: 来源追踪 ──
    op.add_column('annotations', sa.Column(
        'source', sa.String(length=20), nullable=False, server_default='manual',
    ))
    op.add_column('annotations', sa.Column(
        'queue_item_id', sa.UUID(), nullable=True,
    ))
    op.add_column('annotations', sa.Column(
        'al_iteration_id', sa.UUID(), nullable=True,
    ))

    op.create_foreign_key(
        'fk_annotations_queue_item_id', 'annotations', 'annotation_queue_items',
        ['queue_item_id'], ['id'], ondelete='SET NULL',
    )
    op.create_foreign_key(
        'fk_annotations_al_iteration_id', 'annotations', 'al_iterations',
        ['al_iteration_id'], ['id'], ondelete='SET NULL',
    )


def downgrade() -> None:
    # ── Annotation ──
    op.drop_constraint('fk_annotations_al_iteration_id', 'annotations', type_='foreignkey')
    op.drop_constraint('fk_annotations_queue_item_id', 'annotations', type_='foreignkey')
    op.drop_column('annotations', 'al_iteration_id')
    op.drop_column('annotations', 'queue_item_id')
    op.drop_column('annotations', 'source')

    # ── ALIteration ──
    op.drop_constraint('fk_al_iterations_train_snapshot_id', 'al_iterations', type_='foreignkey')
    op.drop_constraint('fk_al_iterations_experiment_id', 'al_iterations', type_='foreignkey')
    op.drop_column('al_iterations', 'status')
    op.drop_column('al_iterations', 'train_snapshot_id')
    op.drop_column('al_iterations', 'experiment_id')
