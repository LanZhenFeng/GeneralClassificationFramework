"""Prediction model — stores per-image inference results from a model."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.models.base import Base, TimestampMixin


class Prediction(TimestampMixin, Base):
    """Per-image inference result from a model checkpoint."""

    __tablename__ = "predictions"

    __table_args__ = (
        Index("uq_predictions_model_image", "model_id", "image_id", unique=True),
        Index("ix_predictions_image_id", "image_id"),
        Index("ix_predictions_iteration_id", "iteration_id"),
    )

    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_checkpoints.id", ondelete="CASCADE"),
        nullable=False,
    )
    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    iteration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("al_iterations.id", ondelete="SET NULL"),
        nullable=True,
    )
    predicted_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    predicted_label_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("labels.id", ondelete="SET NULL"),
        nullable=True,
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    probabilities: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # For multilabel: {"label_name": probability, ...}
    # For multiclass: {"class_0": 0.1, "class_1": 0.8, "class_2": 0.1}

    # AL scoring fields — computed from probabilities
    uncertainty_entropy: Mapped[float | None] = mapped_column(Float, nullable=True)
    uncertainty_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    uncertainty_least_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
