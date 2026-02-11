"""Common Pydantic schemas for API responses."""

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class UUIDResponse(BaseModel):
    """Response containing a single UUID."""

    id: str = Field(..., description="Resource UUID")


class MessageResponse(BaseModel):
    """Response containing a message."""

    message: str = Field(..., description="Response message")


class TaskResponse(BaseModel):
    """Response for background task submission."""

    task_id: str = Field(..., description="Task identifier")
    status: str = Field(..., description="Task status")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response."""

    items: list[T] = Field(..., description="List of items")
    total: int = Field(..., ge=0, description="Total number of items")
    page: int = Field(..., ge=1, description="Current page number")
    page_size: int = Field(..., ge=1, le=100, description="Items per page")
