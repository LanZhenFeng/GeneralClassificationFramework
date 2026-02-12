"""Active learning session, iteration, and annotation queue models."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base, TimestampMixin


class ALSession(TimestampMixin, Base):
    """Active learning session for a project."""

    __tablename__ = "al_sessions"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    current_iteration: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="initialized",
        nullable=False,
    )  # initialized|in_progress|paused|completed
    config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class ALIteration(TimestampMixin, Base):
    """Single iteration within an active learning session."""

    __tablename__ = "al_iterations"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("al_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    iteration_number: Mapped[int] = mapped_column(Integer, nullable=False)
    train_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_checkpoints.id", ondelete="SET NULL"),
        nullable=True,
    )
    # ── P1: 直接关联实验 ──
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True,
    )
    # ── P1: 快照 ID，用于溯源 ──
    train_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    # training_completed | inference_completed | labeling_completed | queues_generated
    status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    action_taken: Mapped[str | None] = mapped_column(String(20), nullable=True)  # retrain|expand|relabel


class AnnotationQueue(TimestampMixin, Base):
    """Queue of images to annotate (AL sample, relabel, manual)."""

    __tablename__ = "annotation_queues"

    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("al_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    queue_type: Mapped[str] = mapped_column(String(20), nullable=False)  # al_sample|relabel|manual
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        nullable=False,
    )  # active|completed|cancelled
    total_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # ── P0: 队列溯源（哪个模型、什么策略生成的） ──
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_checkpoints.id", ondelete="SET NULL"),
        nullable=True,
    )
    strategy: Mapped[str | None] = mapped_column(String(50), nullable=True)
    strategy_config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class AnnotationQueueItem(Base):
    """Single item in an annotation queue."""

    __tablename__ = "annotation_queue_items"

    __table_args__ = (
        Index("uq_annotation_queue_items_queue_id_image_id", "queue_id", "image_id", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    queue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("annotation_queues.id", ondelete="CASCADE"),
        nullable=False,
    )
    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    priority: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)  # higher = more important
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )  # pending|completed|skipped
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
