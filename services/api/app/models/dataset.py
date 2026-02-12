"""Dataset and DatasetImage models."""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.project import Project


class Dataset(TimestampMixin, Base):
    """Dataset (train/test/pool/val) for a project."""

    __tablename__ = "datasets"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    dataset_type: Mapped[str] = mapped_column(String(20), nullable=False)  # test|train
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="datasets")


class DatasetImage(Base):
    """Association between a dataset and an image."""

    __tablename__ = "dataset_images"

    __table_args__ = (
        Index("uq_dataset_images_dataset_id_image_id", "dataset_id", "image_id", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    split: Mapped[str | None] = mapped_column(String(20), nullable=True)  # train|val (within a dataset)


class DatasetSnapshot(TimestampMixin, Base):
    """Immutable snapshot of a dataset at a point in time.

    Created automatically before each training run, enabling:
    - Reproducibility: know exactly what data was used for each experiment
    - Rollback: compare annotations across iterations
    - Audit trail: track dataset evolution through AL cycles
    """

    __tablename__ = "dataset_snapshots"

    __table_args__ = (
        Index("ix_dataset_snapshots_dataset_id", "dataset_id"),
        Index("ix_dataset_snapshots_experiment_id", "experiment_id"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True,
    )
    version_tag: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )  # e.g. "v1", "v2-refine-iter3"
    al_iteration: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False,
    )
    total_images: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    labeled_images: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    class_distribution: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # JSONL manifest path (the actual frozen snapshot of image→annotation mapping)
    manifest_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── P0: 快照内容 JSON 冗余存储（不再仅依赖文件路径） ──
    # [{image_id, label_id, label_name, annotation_version, split}, ...]
    image_annotations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)

    # ── P0: 训练/验证/测试集统计 ──
    train_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    val_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    test_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    split_seed: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ── P0: 创建来源 ──
    # "training" | "manual" | "al_iteration" | "export"
    created_by: Mapped[str] = mapped_column(String(20), default="training", nullable=False)
