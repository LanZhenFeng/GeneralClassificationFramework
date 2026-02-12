"""Annotation API routes."""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.active_learning import AnnotationQueue
from app.models.annotation import Annotation
from app.models.image import Image
from app.schemas.annotation import (
    AnnotationBatchCreate,
    AnnotationCreate,
    AnnotationQueueResponse,
    AnnotationResponse,
)

router = APIRouter()


@router.get("/projects/{project_id}/annotations", response_model=list[AnnotationResponse])
async def list_annotations(
    project_id: UUID,
    image_id: UUID | None = None,
    limit: int = Query(100, le=500),
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(Annotation)
        .join(Image, Annotation.image_id == Image.id)
        .where(Image.project_id == project_id)
    )
    if image_id:
        query = query.where(Annotation.image_id == image_id)
    query = query.order_by(desc(Annotation.created_at)).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.post(
    "/projects/{project_id}/images/{image_id}/annotate",
    response_model=AnnotationResponse,
)
async def annotate_image(
    project_id: UUID,
    image_id: UUID,
    payload: AnnotationCreate,
    db: AsyncSession = Depends(get_db),
):
    image = await db.get(Image, image_id)
    if not image or image.project_id != project_id:
        raise HTTPException(status_code=404, detail="Image not found")

    # Get current max version for this image
    result = await db.execute(
        select(func.max(Annotation.version)).where(Annotation.image_id == image_id)
    )
    max_version = result.scalar() or 0

    # P1: 如果来自 AL 队列，自动推断当前迭代
    al_iteration_id = None
    if payload.queue_item_id:
        from app.models.active_learning import AnnotationQueueItem, AnnotationQueue, ALSession, ALIteration
        qi = await db.get(AnnotationQueueItem, payload.queue_item_id)
        if qi:
            queue = await db.get(AnnotationQueue, qi.queue_id)
            if queue and queue.session_id:
                session_obj = await db.get(ALSession, queue.session_id)
                if session_obj:
                    # 查找当前迭代
                    iter_result = await db.execute(
                        select(ALIteration)
                        .where(ALIteration.session_id == session_obj.id)
                        .order_by(ALIteration.iteration_number.desc())
                        .limit(1)
                    )
                    latest_iter = iter_result.scalar_one_or_none()
                    if latest_iter:
                        al_iteration_id = latest_iter.id

    annotation = Annotation(
        id=uuid4(),
        image_id=image_id,
        label_id=payload.label_id,
        label_values=payload.label_values,
        annotation_type=payload.annotation_type,
        confidence=payload.confidence,
        is_ignored=payload.is_ignored,
        version=max_version + 1,
        # P1: 来源追踪
        source=payload.source,
        queue_item_id=payload.queue_item_id,
        al_iteration_id=al_iteration_id,
    )
    db.add(annotation)

    # Update image status
    if payload.is_ignored:
        image.status = "ignored"
    else:
        image.status = "labeled"

    await db.flush()
    await db.refresh(annotation)
    return annotation


@router.post(
    "/projects/{project_id}/annotations/batch",
    response_model=list[AnnotationResponse],
)
async def batch_annotate(
    project_id: UUID,
    payload: AnnotationBatchCreate,
    db: AsyncSession = Depends(get_db),
):
    annotations = []
    for img_id in payload.image_ids:
        image = await db.get(Image, img_id)
        if not image or image.project_id != project_id:
            continue

        result = await db.execute(
            select(func.max(Annotation.version)).where(Annotation.image_id == img_id)
        )
        max_version = result.scalar() or 0

        ann = Annotation(
            id=uuid4(),
            image_id=img_id,
            label_id=payload.label_id,
            label_values=payload.label_values,
            annotation_type="manual",
            is_ignored=payload.is_ignored,
            version=max_version + 1,
            # P1: 来源追踪
            source=payload.source,
        )
        db.add(ann)
        annotations.append(ann)

        image.status = "ignored" if payload.is_ignored else "labeled"

    await db.flush()
    for ann in annotations:
        await db.refresh(ann)
    return annotations


@router.get(
    "/projects/{project_id}/annotations/{annotation_id}",
    response_model=AnnotationResponse,
)
async def get_annotation(
    project_id: UUID, annotation_id: UUID, db: AsyncSession = Depends(get_db)
):
    ann = await db.get(Annotation, annotation_id)
    if not ann:
        raise HTTPException(status_code=404, detail="Annotation not found")
    return ann


@router.delete("/projects/{project_id}/annotations/{annotation_id}")
async def delete_annotation(
    project_id: UUID, annotation_id: UUID, db: AsyncSession = Depends(get_db)
):
    ann = await db.get(Annotation, annotation_id)
    if not ann:
        raise HTTPException(status_code=404, detail="Annotation not found")

    # Revert image status if this was the latest annotation
    result = await db.execute(
        select(func.count(Annotation.id)).where(
            Annotation.image_id == ann.image_id,
            Annotation.id != annotation_id,
        )
    )
    remaining = result.scalar() or 0
    if remaining == 0:
        image = await db.get(Image, ann.image_id)
        if image:
            image.status = "unlabeled"

    await db.delete(ann)
    return {"message": "Annotation deleted"}


# --- Queues ---


@router.get(
    "/projects/{project_id}/queues",
    response_model=list[AnnotationQueueResponse],
)
async def list_queues(project_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AnnotationQueue)
        .where(AnnotationQueue.project_id == project_id)
        .order_by(desc(AnnotationQueue.created_at))
    )
    return result.scalars().all()


# Queue item GET/PATCH endpoints are in active_learning.py (single source of truth)
