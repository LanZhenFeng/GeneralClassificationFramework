"""Project and Label Pydantic schemas."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# --- Project schemas ---

TaskType = Literal["binary", "multiclass", "multilabel"]


class ProjectCreate(BaseModel):
    """Schema for creating a project."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(None, max_length=5000)
    task_type: TaskType = Field(...)
    settings: dict[str, Any] | None = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    """Schema for updating a project."""

    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=5000)
    task_type: TaskType | None = None
    settings: dict[str, Any] | None = None


class ProjectResponse(BaseModel):
    """Schema for project response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    task_type: str
    settings: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    label_count: int = Field(0, description="Number of labels")
    image_count: int = Field(0, description="Number of images")


# --- Label schemas ---

class LabelCreate(BaseModel):
    """Schema for creating a label."""

    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field("#00f0ff", pattern=r"^#[0-9a-fA-F]{6}$")
    sort_order: int = Field(0, ge=0)


class LabelUpdate(BaseModel):
    """Schema for updating a label."""

    name: str | None = Field(None, min_length=1, max_length=100)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    sort_order: int | None = Field(None, ge=0)
    is_active: bool | None = None


class LabelResponse(BaseModel):
    """Schema for label response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    color: str
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
