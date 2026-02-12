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
    # P1: 来源追踪（前端传入）
    source: str = "manual"  # manual | al_queue | batch | relabel | workbench
    queue_item_id: UUID | None = None


class AnnotationBatchCreate(BaseModel):
    """Batch annotate multiple images with the same label."""

    image_ids: list[UUID]
    label_id: UUID | None = None
    label_values: dict[str, int | float | bool] | None = None
    is_ignored: bool = False
    # P1: 来源追踪
    source: str = "batch"


class AnnotationResponse(BaseModel):
    id: UUID
    image_id: UUID
    label_id: UUID | None
    label_values: dict | None
    annotation_type: str
    confidence: float | None
    is_ignored: bool
    version: int
    # P1: 来源追踪
    source: str = "manual"
    queue_item_id: UUID | None = None
    al_iteration_id: UUID | None = None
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
    # P1: 队列溯源
    model_id: UUID | None = None
    strategy: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
