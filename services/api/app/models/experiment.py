"""Experiment, ModelCheckpoint, and ModelRegistry models."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.project import Project


class TrainingConfigTemplate(TimestampMixin, Base):
    """Reusable training configuration template.

    Stores a named config that can be loaded and reused across experiments.
    """

    __tablename__ = "training_config_templates"

    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_config_templates_project_name"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    # Source experiment this config was extracted from (optional)
    source_experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True,
    )
    tags: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    is_default: Mapped[bool] = mapped_column(default=False, nullable=False)


class Experiment(TimestampMixin, Base):
    """Training experiment for a project."""

    __tablename__ = "experiments"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    # ── P0: 补全数据集与快照溯源 ──
    test_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    train_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    split_seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ── 完整配置（合并后的训练配置副本，独立于 hydra_config 用户输入） ──
    full_config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    hydra_config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )  # pending|queued|running|completed|failed
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    output_dir: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # P4: 实验标签与备注
    tags: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="experiments")


class ModelCheckpoint(TimestampMixin, Base):
    """Model checkpoint produced by an experiment."""

    __tablename__ = "model_checkpoints"

    experiment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("experiments.id", ondelete="CASCADE"),
        nullable=False,
    )
    checkpoint_type: Mapped[str] = mapped_column(String(20), nullable=False)  # best|last|epoch_N
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    is_registered: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_exported_onnx: Mapped[bool] = mapped_column(default=False, nullable=False)
    onnx_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # ── P0: 模型可识别性 ──
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # discovered → registered → champion → archived
    lifecycle_stage: Mapped[str] = mapped_column(
        String(20), default="discovered", nullable=False,
    )
    file_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)  # SHA-256


class RegisteredModel(TimestampMixin, Base):
    """Project-level model registry entry.

    Groups multiple checkpoint versions under a single logical model name.
    Example: "cat-dog-classifier" with versions v1, v2, v3...
    """

    __tablename__ = "registered_models"

    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_registered_models_project_name"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The current champion version (best performing)
    champion_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,  # FK added after ModelVersion is defined
    )
    tags: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class ModelVersion(TimestampMixin, Base):
    """A specific version of a registered model.

    Links to a ModelCheckpoint and adds registry-level metadata.
    """

    __tablename__ = "model_versions"

    __table_args__ = (
        UniqueConstraint("registered_model_id", "version", name="uq_model_versions_model_version"),
        Index("ix_model_versions_registered_model_id", "registered_model_id"),
    )

    registered_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("registered_models.id", ondelete="CASCADE"),
        nullable=False,
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_checkpoints.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)  # v1, v2, v3...
    # staging → production → archived
    stage: Mapped[str] = mapped_column(String(20), default="staging", nullable=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class EvaluationRun(TimestampMixin, Base):
    """Persistent evaluation result — inference + metrics for a checkpoint on a dataset.

    Created automatically after training (for best checkpoint on test/train sets)
    or manually by the user for any checkpoint+dataset combination.
    """

    __tablename__ = "evaluation_runs"

    __table_args__ = (
        Index("ix_eval_runs_project", "project_id"),
        Index("ix_eval_runs_experiment", "experiment_id"),
        Index("ix_eval_runs_checkpoint_dataset", "checkpoint_id", "dataset_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("experiments.id", ondelete="CASCADE"),
        nullable=False,
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_checkpoints.id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
    )  # train | test
    # 数据集版本追溯：记录评估时所用的数据集版本号和快照ID
    dataset_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dataset_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False,
    )  # pending | running | completed | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Celery task ID
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    triggered_by: Mapped[str] = mapped_column(
        String(20), default="auto", nullable=False,
    )  # auto | manual
