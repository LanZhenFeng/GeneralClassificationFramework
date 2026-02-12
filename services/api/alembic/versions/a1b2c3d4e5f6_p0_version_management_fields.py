"""P0: add version management fields to experiments, model_checkpoints,
dataset_snapshots, and annotation_queues.

Revision ID: a1b2c3d4e5f6
Revises: 42f2431afdd9
Create Date: 2026-02-12 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '42f2431afdd9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Experiment: 补全数据集与快照溯源 ──
    op.add_column('experiments', sa.Column(
        'test_dataset_id', sa.UUID(), nullable=True,
    ))
    op.add_column('experiments', sa.Column(
        'train_snapshot_id', sa.UUID(), nullable=True,
    ))
    op.add_column('experiments', sa.Column(
        'test_snapshot_id', sa.UUID(), nullable=True,
    ))
    op.add_column('experiments', sa.Column(
        'split_seed', sa.Integer(), nullable=True,
    ))
    op.add_column('experiments', sa.Column(
        'full_config', postgresql.JSON(astext_type=sa.Text()), nullable=True,
    ))

    op.create_foreign_key(
        'fk_experiments_test_dataset_id', 'experiments', 'datasets',
        ['test_dataset_id'], ['id'], ondelete='SET NULL',
    )
    op.create_foreign_key(
        'fk_experiments_train_snapshot_id', 'experiments', 'dataset_snapshots',
        ['train_snapshot_id'], ['id'], ondelete='SET NULL',
    )
    op.create_foreign_key(
        'fk_experiments_test_snapshot_id', 'experiments', 'dataset_snapshots',
        ['test_snapshot_id'], ['id'], ondelete='SET NULL',
    )

    # ── ModelCheckpoint: 模型可识别性 ──
    op.add_column('model_checkpoints', sa.Column(
        'name', sa.String(length=255), nullable=True,
    ))
    op.add_column('model_checkpoints', sa.Column(
        'description', sa.Text(), nullable=True,
    ))
    op.add_column('model_checkpoints', sa.Column(
        'lifecycle_stage', sa.String(length=20),
        nullable=False, server_default='discovered',
    ))
    op.add_column('model_checkpoints', sa.Column(
        'file_checksum', sa.String(length=64), nullable=True,
    ))

    # ── DatasetSnapshot: JSON 双写 + 统计 ──
    op.add_column('dataset_snapshots', sa.Column(
        'image_annotations', postgresql.JSON(astext_type=sa.Text()), nullable=True,
    ))
    op.add_column('dataset_snapshots', sa.Column(
        'train_count', sa.Integer(), nullable=False, server_default='0',
    ))
    op.add_column('dataset_snapshots', sa.Column(
        'val_count', sa.Integer(), nullable=False, server_default='0',
    ))
    op.add_column('dataset_snapshots', sa.Column(
        'test_count', sa.Integer(), nullable=False, server_default='0',
    ))
    op.add_column('dataset_snapshots', sa.Column(
        'split_seed', sa.Integer(), nullable=True,
    ))
    op.add_column('dataset_snapshots', sa.Column(
        'created_by', sa.String(length=20), nullable=False, server_default='training',
    ))

    # ── AnnotationQueue: 队列溯源 ──
    op.add_column('annotation_queues', sa.Column(
        'model_id', sa.UUID(), nullable=True,
    ))
    op.add_column('annotation_queues', sa.Column(
        'strategy', sa.String(length=50), nullable=True,
    ))
    op.add_column('annotation_queues', sa.Column(
        'strategy_config', postgresql.JSON(astext_type=sa.Text()), nullable=True,
    ))

    op.create_foreign_key(
        'fk_annotation_queues_model_id', 'annotation_queues', 'model_checkpoints',
        ['model_id'], ['id'], ondelete='SET NULL',
    )


def downgrade() -> None:
    # ── AnnotationQueue ──
    op.drop_constraint('fk_annotation_queues_model_id', 'annotation_queues', type_='foreignkey')
    op.drop_column('annotation_queues', 'strategy_config')
    op.drop_column('annotation_queues', 'strategy')
    op.drop_column('annotation_queues', 'model_id')

    # ── DatasetSnapshot ──
    op.drop_column('dataset_snapshots', 'created_by')
    op.drop_column('dataset_snapshots', 'split_seed')
    op.drop_column('dataset_snapshots', 'test_count')
    op.drop_column('dataset_snapshots', 'val_count')
    op.drop_column('dataset_snapshots', 'train_count')
    op.drop_column('dataset_snapshots', 'image_annotations')

    # ── ModelCheckpoint ──
    op.drop_column('model_checkpoints', 'file_checksum')
    op.drop_column('model_checkpoints', 'lifecycle_stage')
    op.drop_column('model_checkpoints', 'description')
    op.drop_column('model_checkpoints', 'name')

    # ── Experiment ──
    op.drop_constraint('fk_experiments_test_snapshot_id', 'experiments', type_='foreignkey')
    op.drop_constraint('fk_experiments_train_snapshot_id', 'experiments', type_='foreignkey')
    op.drop_constraint('fk_experiments_test_dataset_id', 'experiments', type_='foreignkey')
    op.drop_column('experiments', 'full_config')
    op.drop_column('experiments', 'split_seed')
    op.drop_column('experiments', 'test_snapshot_id')
    op.drop_column('experiments', 'train_snapshot_id')
    op.drop_column('experiments', 'test_dataset_id')
