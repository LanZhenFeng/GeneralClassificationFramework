"""Annotation schemas."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class AnnotationCreate(BaseModel):
    label_id: UUID | None = None  # for single-label tasks
    label_values: dict[str, int | float | bool] | None = None  # for multilabel: {label_id: value}
    annotation_type: str = "manual"
    confidence: float | None = None
    is_ignored: bool = False


class AnnotationBatchCreate(BaseModel):
    """Batch annotate multiple images with the same label."""

    image_ids: list[UUID]
    label_id: UUID | None = None
    label_values: dict[str, int | float | bool] | None = None
    is_ignored: bool = False


class AnnotationResponse(BaseModel):
    id: UUID
    image_id: UUID
    label_id: UUID | None
    label_values: dict | None
    annotation_type: str
    confidence: float | None
    is_ignored: bool
    version: int
    created_at: datetime

    model_config = {"from_attributes": True}


class AnnotationQueueResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    queue_type: str
    status: str
    total_items: int
    completed_items: int
    created_at: datetime

    model_config = {"from_attributes": True}


class QueueItemResponse(BaseModel):
    id: UUID
    queue_id: UUID
    image_id: UUID
    priority: float
    status: str

    model_config = {"from_attributes": True}
