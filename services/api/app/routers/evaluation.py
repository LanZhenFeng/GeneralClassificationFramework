"""Evaluation and inference API routes."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db

router = APIRouter()


@router.get("/projects/{project_id}/evaluation/summary")
async def evaluation_summary(
    project_id: UUID,
    model_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Get evaluation summary. Placeholder for full inference results."""
    return {
        "model_id": str(model_id) if model_id else None,
        "status": "not_run",
        "message": "Run inference first to generate evaluation metrics",
        "metrics": None,
    }


@router.post("/projects/{project_id}/evaluation/compute")
async def compute_evaluation(
    project_id: UUID,
    model_id: UUID,
    dataset_id: UUID | None = None,
    threshold: float = 0.5,
    db: AsyncSession = Depends(get_db),
):
    """Placeholder for evaluation computation. Will be connected to trainer inference."""
    return {
        "model_id": str(model_id),
        "dataset_id": str(dataset_id) if dataset_id else None,
        "threshold": threshold,
        "status": "pending",
        "message": "Evaluation will be computed after inference",
    }
