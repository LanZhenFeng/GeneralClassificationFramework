"""Schemas for images and data sources."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


# --- DataSource ---
class DataSourceCreate(BaseModel):
    name: str = Field(..., max_length=255)
    source_type: Literal["directory", "jsonl", "manual"] = "directory"
    source_path: str | None = None
    field_mapping: dict[str, Any] | None = None  # for JSONL: {"image_path": "path", "label": "class"}
    copy_files: bool = False  # whether to copy files to managed storage
    recursive: bool = True
    glob_pattern: str = "*.{jpg,jpeg,png,webp,bmp,tiff}"


class DataSourceResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    source_type: str
    source_path: str | None
    field_mapping: dict | None
    total_images: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Image ---
class ImageResponse(BaseModel):
    id: UUID
    project_id: UUID
    source_id: UUID | None
    original_path: str
    managed_path: str | None
    filename: str
    width: int | None
    height: int | None
    file_size: int | None
    format: str | None
    md5_hash: str | None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ImageBriefResponse(BaseModel):
    """Lightweight image response for lists."""

    id: UUID
    filename: str
    status: str
    width: int | None
    height: int | None
    format: str | None

    model_config = {"from_attributes": True}


class PaginatedImages(BaseModel):
    items: list[ImageBriefResponse]
    total: int
    page: int
    page_size: int
