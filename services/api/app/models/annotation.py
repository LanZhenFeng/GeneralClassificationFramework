"""Annotation model."""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.image import Image


class Annotation(TimestampMixin, Base):
    """Annotation linking an image to one or more labels."""

    __tablename__ = "annotations"

    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    label_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("labels.id", ondelete="SET NULL"),
        nullable=True,
    )  # for single-label tasks
    label_values: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )  # for multilabel: {label_id: value, ...}
    annotation_type: Mapped[str] = mapped_column(String(20), nullable=False)  # manual|model_predicted|al_suggested
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_ignored: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    annotated_by: Mapped[str | None] = mapped_column(String(100), nullable=True)  # user identifier
