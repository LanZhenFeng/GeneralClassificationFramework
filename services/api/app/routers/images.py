"""Image and DataSource API routes."""

from __future__ import annotations

import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.image import DataSource, Image
from app.models.project import Project
from app.schemas.image import (
    DataSourceCreate,
    DataSourceResponse,
    ImageBriefResponse,
    ImageResponse,
    PaginatedImages,
)
# import_from_directory / import_from_jsonl are now handled by Celery tasks

router = APIRouter(tags=["images"])


# --- Data Sources ---


@router.get("/projects/{project_id}/sources", response_model=list[DataSourceResponse])
async def list_sources(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[DataSourceResponse]:
    """List all data sources for a project."""
    result = await db.execute(
        select(DataSource)
        .where(DataSource.project_id == project_id)
        .order_by(desc(DataSource.created_at))
    )
    sources = result.scalars().all()
    return [DataSourceResponse.model_validate(s) for s in sources]


@router.post("/projects/{project_id}/sources/import")
async def import_data(
    project_id: UUID,
    payload: DataSourceCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a data source and dispatch async import task.

    Returns task_id for progress polling instead of blocking.
    """
    from app.tasks.import_tasks import import_data_task

    # Verify project exists
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    source = DataSource(
        project_id=project_id,
        name=payload.name,
        source_type=payload.source_type,
        source_path=payload.source_path,
        field_mapping={
            **(payload.field_mapping or {}),
            "copy_files": payload.copy_files,
            "recursive": payload.recursive,
            "glob_pattern": payload.glob_pattern,
        },
        status="pending",
    )
    db.add(source)
    await db.flush()  # get source.id

    # For manual type, just mark completed
    if payload.source_type == "manual":
        source.status = "completed"
        source.total_images = 0
        await db.refresh(source)
        return {
            "task_id": None,
            "source_id": str(source.id),
            "status": "completed",
        }

    # Validate source path exists
    if payload.source_type == "directory" and payload.source_path:
        if not os.path.isdir(payload.source_path):
            raise HTTPException(status_code=400, detail=f"Directory not found: {payload.source_path}")

    # Dispatch Celery task
    task = import_data_task.delay(
        project_id=str(project_id),
        source_id=str(source.id),
        source_path=payload.source_path or "",
        recursive=payload.recursive if payload.recursive is not None else True,
        copy_files=payload.copy_files if payload.copy_files is not None else False,
    )

    return {
        "task_id": task.id,
        "source_id": str(source.id),
        "status": "queued",
    }


# --- Cleanup endpoints (must be BEFORE {source_id} parameterized routes) ---


@router.delete("/projects/{project_id}/sources/cleanup/empty")
async def cleanup_empty_sources(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete all data sources with 0 associated images."""
    sources_result = await db.execute(
        select(DataSource).where(DataSource.project_id == project_id)
    )
    sources = sources_result.scalars().all()

    deleted_count = 0
    deleted_names = []
    for source in sources:
        img_count = await db.scalar(
            select(func.count(Image.id)).where(Image.source_id == source.id)
        ) or 0
        if img_count == 0:
            deleted_names.append(source.name)
            await db.delete(source)
            deleted_count += 1

    if deleted_count > 0:
        await db.flush()

    return {
        "message": f"Deleted {deleted_count} empty data source(s)",
        "deleted_count": deleted_count,
        "deleted_names": deleted_names,
    }


@router.delete("/projects/{project_id}/dedup/cleanup/orphaned")
async def cleanup_orphaned_dedup_groups(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete all dedup groups that have no remaining members."""
    count = await _cleanup_orphaned_dedup_groups(db, project_id)
    return {"message": f"Deleted {count} orphaned dedup group(s)", "deleted_count": count}


# --- Source detail endpoints ---


@router.get("/projects/{project_id}/sources/{source_id}/impact")
async def preview_source_delete_impact(
    project_id: UUID,
    source_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Preview the impact of deleting a data source (without actually deleting)."""
    from app.models.annotation import Annotation
    from app.models.dataset import Dataset, DatasetImage
    from app.models.prediction import Prediction

    source = await db.get(DataSource, source_id)
    if not source or source.project_id != project_id:
        raise HTTPException(status_code=404, detail="Data source not found")

    # Image IDs belonging to this source
    img_ids_result = await db.execute(
        select(Image.id).where(Image.source_id == source_id)
    )
    image_ids = [r[0] for r in img_ids_result.all()]
    image_count = len(image_ids)

    if image_count == 0:
        return {
            "source_id": str(source_id),
            "source_name": source.name,
            "image_count": 0,
            "annotation_count": 0,
            "prediction_count": 0,
            "affected_datasets": [],
            "safe_to_delete": True,
        }

    # Count annotations
    annotation_count = await db.scalar(
        select(func.count(Annotation.id)).where(Annotation.image_id.in_(image_ids))
    ) or 0

    # Count predictions (table may not exist if migrations haven't been run)
    prediction_count = 0
    try:
        prediction_count = await db.scalar(
            select(func.count(Prediction.id)).where(Prediction.image_id.in_(image_ids))
        ) or 0
    except Exception:
        await db.rollback()

    # Affected datasets (name, type, how many images will be removed)
    affected_ds_result = await db.execute(
        select(
            Dataset.id,
            Dataset.name,
            Dataset.dataset_type,
            func.count(DatasetImage.id).label("affected_count"),
        )
        .join(DatasetImage, DatasetImage.dataset_id == Dataset.id)
        .where(DatasetImage.image_id.in_(image_ids))
        .group_by(Dataset.id, Dataset.name, Dataset.dataset_type)
    )
    affected_datasets = [
        {
            "id": str(row.id),
            "name": row.name,
            "dataset_type": row.dataset_type,
            "affected_image_count": row.affected_count,
        }
        for row in affected_ds_result.all()
    ]

    safe_to_delete = annotation_count == 0 and prediction_count == 0 and len(affected_datasets) == 0

    return {
        "source_id": str(source_id),
        "source_name": source.name,
        "image_count": image_count,
        "annotation_count": annotation_count,
        "prediction_count": prediction_count,
        "affected_datasets": affected_datasets,
        "safe_to_delete": safe_to_delete,
    }


@router.delete("/projects/{project_id}/sources/{source_id}")
async def delete_source(
    project_id: UUID,
    source_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete a data source and all its associated images (cascade).

    This will also cascade-delete: annotations, predictions, dataset memberships,
    queue items, hashes, embeddings, and dedup group members for those images.
    After deletion, cleans up orphaned dedup groups.
    """
    from sqlalchemy import delete as sql_delete

    source = await db.get(DataSource, source_id)
    if not source or source.project_id != project_id:
        raise HTTPException(status_code=404, detail="Data source not found")

    # Count images before deletion for the response
    image_count = await db.scalar(
        select(func.count(Image.id)).where(Image.source_id == source_id)
    ) or 0

    # Delete all images belonging to this source (CASCADE handles dependents)
    await db.execute(
        sql_delete(Image).where(Image.source_id == source_id)
    )

    # Delete the source itself
    await db.delete(source)
    await db.flush()

    # Clean up orphaned dedup groups (groups with no remaining members)
    await _cleanup_orphaned_dedup_groups(db, project_id)

    return {
        "message": f"Data source '{source.name}' deleted",
        "deleted_images": image_count,
    }


async def _cleanup_orphaned_dedup_groups(db: AsyncSession, project_id: UUID) -> int:
    """Remove dedup groups that have zero members. Returns count deleted."""
    from sqlalchemy import delete as sql_delete
    from app.models.image import DedupGroup, DedupGroupMember

    # Find groups with no members
    groups_result = await db.execute(
        select(DedupGroup.id).where(DedupGroup.project_id == project_id)
    )
    group_ids = [r[0] for r in groups_result.all()]

    if not group_ids:
        return 0

    orphaned_ids = []
    for gid in group_ids:
        member_count = await db.scalar(
            select(func.count(DedupGroupMember.id)).where(DedupGroupMember.group_id == gid)
        ) or 0
        if member_count == 0:
            orphaned_ids.append(gid)

    if orphaned_ids:
        await db.execute(
            sql_delete(DedupGroup).where(DedupGroup.id.in_(orphaned_ids))
        )
        await db.flush()

    return len(orphaned_ids)


# --- Images ---


@router.get("/projects/{project_id}/images/stats/summary")
async def image_stats(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Get image statistics for a project."""
    from app.models.dataset import DatasetImage

    total = await db.scalar(
        select(func.count(Image.id)).where(Image.project_id == project_id)
    )
    unlabeled = await db.scalar(
        select(func.count(Image.id)).where(
            Image.project_id == project_id, Image.status == "unlabeled"
        )
    )
    labeled = await db.scalar(
        select(func.count(Image.id)).where(
            Image.project_id == project_id, Image.status == "labeled"
        )
    )
    ignored = await db.scalar(
        select(func.count(Image.id)).where(
            Image.project_id == project_id, Image.status == "ignored"
        )
    )
    # Pool = unlabeled AND not in any dataset
    assigned_ids = select(DatasetImage.image_id)
    in_pool = await db.scalar(
        select(func.count(Image.id)).where(
            Image.project_id == project_id,
            Image.status == "unlabeled",
            ~Image.id.in_(assigned_ids),
        )
    )
    in_datasets = await db.scalar(
        select(func.count(Image.id)).where(
            Image.project_id == project_id,
            Image.id.in_(assigned_ids),
        )
    )
    return {
        "total": total or 0,
        "unlabeled": unlabeled or 0,
        "labeled": labeled or 0,
        "ignored": ignored or 0,
        "in_pool": in_pool or 0,
        "in_datasets": in_datasets or 0,
    }


@router.get("/projects/{project_id}/images", response_model=PaginatedImages)
async def list_images(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    status: str | None = None,
    source_id: UUID | None = None,
    pool: bool = Query(False, description="If true, exclude images already in any dataset"),
    db: AsyncSession = Depends(get_db),
) -> PaginatedImages:
    """List images with pagination and filters."""
    from app.models.dataset import DatasetImage

    query = select(Image).where(Image.project_id == project_id)
    count_query = select(func.count(Image.id)).where(Image.project_id == project_id)

    if status:
        query = query.where(Image.status == status)
        count_query = count_query.where(Image.status == status)
    if source_id:
        query = query.where(Image.source_id == source_id)
        count_query = count_query.where(Image.source_id == source_id)
    if pool:
        # Exclude images already assigned to any dataset
        assigned_ids = select(DatasetImage.image_id)
        query = query.where(~Image.id.in_(assigned_ids))
        count_query = count_query.where(~Image.id.in_(assigned_ids))

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    query = (
        query.order_by(Image.created_at)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(query)
    images = result.scalars().all()

    return PaginatedImages(
        items=[ImageBriefResponse.model_validate(img) for img in images],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/projects/{project_id}/images/{image_id}", response_model=ImageResponse)
async def get_image(
    project_id: UUID,
    image_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ImageResponse:
    """Get image by ID."""
    image = await db.get(Image, image_id)
    if not image or image.project_id != project_id:
        raise HTTPException(status_code=404, detail="Image not found")
    return ImageResponse.model_validate(image)


@router.get("/projects/{project_id}/images/{image_id}/file")
async def serve_image_file(
    project_id: UUID,
    image_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Serve the actual image file."""
    image = await db.get(Image, image_id)
    if not image or image.project_id != project_id:
        raise HTTPException(status_code=404, detail="Image not found")

    file_path = image.managed_path or image.original_path
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Image file not found on disk")

    return FileResponse(
        path=file_path,
        media_type=f"image/{image.format or 'jpeg'}",
        filename=image.filename,
    )


@router.delete("/projects/{project_id}/images/{image_id}")
async def delete_image(
    project_id: UUID,
    image_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete an image."""
    image = await db.get(Image, image_id)
    if not image or image.project_id != project_id:
        raise HTTPException(status_code=404, detail="Image not found")
    await db.delete(image)
    return {"message": "Image deleted"}
