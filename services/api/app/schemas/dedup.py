"""Dedup schemas."""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class HashComputeRequest(BaseModel):
    hash_types: list[str] = ["phash", "dhash"]
    hash_size: int = 16


class HashComputeResponse(BaseModel):
    computed: int


class DedupScanRequest(BaseModel):
    hash_type: str = "phash"
    max_distance: int = 6


class DedupGroupImage(BaseModel):
    image_id: str
    filename: str
    path: str | None = None


class DedupGroupResponse(BaseModel):
    images: list[DedupGroupImage]
    hash_type: str | None = None
    group_size: int


class DedupResolveRequest(BaseModel):
    keep_image_id: UUID
    action: Literal["ignore", "delete"] = "ignore"


class EmbeddingComputeRequest(BaseModel):
    model_name: str = "ViT-B-32"
    pretrained: str = "openai"
    batch_size: int = 32


class EmbeddingScanRequest(BaseModel):
    model_name: str = "ViT-B-32"
    threshold: float = 0.92


class DedupGroupDBResponse(BaseModel):
    id: UUID
    project_id: UUID
    group_type: str
    status: str

    model_config = {"from_attributes": True}
