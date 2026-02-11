"""Deduplication API routes — hash-based and embedding-based."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.image import DedupGroup, DedupGroupMember, Image, ImageHash, ImageEmbedding
from app.schemas.dedup import (
    DedupGroupDBResponse,
    DedupResolveRequest,
    DedupScanRequest,
    EmbeddingComputeRequest,
    EmbeddingScanRequest,
    HashComputeRequest,
)
from app.services.dedup_service import resolve_dedup_group

router = APIRouter()


# --- Status endpoint (lightweight, must be BEFORE parameterized routes) ---


@router.get("/projects/{project_id}/dedup/status")
async def get_dedup_status(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Return counts of computed hashes, embeddings, and total images."""
    from sqlalchemy import func as sqlfunc, distinct

    total_images = await db.scalar(
        select(sqlfunc.count(Image.id)).where(Image.project_id == project_id)
    ) or 0

    # Count distinct images that have at least one hash
    hash_image_count = await db.scalar(
        select(sqlfunc.count(distinct(ImageHash.image_id)))
        .join(Image, ImageHash.image_id == Image.id)
        .where(Image.project_id == project_id)
    ) or 0

    # Count distinct images that have at least one embedding
    embedding_image_count = await db.scalar(
        select(sqlfunc.count(distinct(ImageEmbedding.image_id)))
        .join(Image, ImageEmbedding.image_id == Image.id)
        .where(Image.project_id == project_id)
    ) or 0

    # Count pending dedup groups
    pending_groups = await db.scalar(
        select(sqlfunc.count(DedupGroup.id)).where(
            DedupGroup.project_id == project_id,
            DedupGroup.status == "pending",
        )
    ) or 0

    return {
        "total_images": total_images,
        "hash_computed": hash_image_count,
        "embedding_computed": embedding_image_count,
        "pending_groups": pending_groups,
    }


@router.post("/projects/{project_id}/dedup/hash/compute")
async def compute_image_hashes(
    project_id: UUID,
    payload: HashComputeRequest,
):
    """Dispatch async task to compute perceptual hashes."""
    from app.tasks.dedup_tasks import compute_hashes_task

    task = compute_hashes_task.delay(
        project_id=str(project_id),
        hash_types=payload.hash_types,
        hash_size=payload.hash_size,
    )
    return {"task_id": task.id, "status": "queued"}


@router.post("/projects/{project_id}/dedup/hash/scan")
async def scan_hash_duplicates(
    project_id: UUID,
    payload: DedupScanRequest,
):
    """Dispatch async task to scan for hash-based duplicates."""
    from app.tasks.dedup_tasks import scan_hash_duplicates_task

    task = scan_hash_duplicates_task.delay(
        project_id=str(project_id),
        hash_type=payload.hash_type,
        max_distance=payload.max_distance,
    )
    return {"task_id": task.id, "status": "queued"}


# --- Embedding-based dedup ---


@router.post("/projects/{project_id}/dedup/embedding/compute")
async def compute_image_embeddings(
    project_id: UUID,
    payload: EmbeddingComputeRequest,
):
    """Dispatch async task to compute CLIP embeddings."""
    from app.tasks.dedup_tasks import compute_embeddings_task

    task = compute_embeddings_task.delay(
        project_id=str(project_id),
        model_name=payload.model_name,
        pretrained=payload.pretrained,
        batch_size=payload.batch_size,
    )
    return {"task_id": task.id, "status": "queued"}


@router.post("/projects/{project_id}/dedup/embedding/scan")
async def scan_embedding_duplicates(
    project_id: UUID,
    payload: EmbeddingScanRequest,
):
    """Dispatch async task to scan for near-duplicates using embeddings."""
    from app.tasks.dedup_tasks import scan_embedding_duplicates_task

    task = scan_embedding_duplicates_task.delay(
        project_id=str(project_id),
        model_name=payload.model_name,
        threshold=payload.threshold,
    )
    return {"task_id": task.id, "status": "queued"}


# --- Shared endpoints ---


@router.get(
    "/projects/{project_id}/dedup/groups",
    response_model=list[DedupGroupDBResponse],
)
async def list_dedup_groups(
    project_id: UUID,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List all dedup groups, excluding orphaned groups with no members."""
    from sqlalchemy import func as sqlfunc

    query = select(DedupGroup).where(DedupGroup.project_id == project_id)
    if status:
        query = query.where(DedupGroup.status == status)
    result = await db.execute(query)
    groups = result.scalars().all()

    # Filter out groups with 0 members (orphaned after image deletion)
    live_groups = []
    for g in groups:
        member_count = await db.scalar(
            select(sqlfunc.count(DedupGroupMember.id)).where(DedupGroupMember.group_id == g.id)
        ) or 0
        if member_count > 0:
            live_groups.append(g)

    return live_groups


@router.get("/projects/{project_id}/dedup/groups/{group_id}")
async def get_dedup_group_detail(
    project_id: UUID,
    group_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get dedup group with its member images."""
    group = await db.get(DedupGroup, group_id)
    if not group or group.project_id != project_id:
        raise HTTPException(status_code=404, detail="Group not found")

    result = await db.execute(
        select(DedupGroupMember, Image)
        .join(Image, DedupGroupMember.image_id == Image.id)
        .where(DedupGroupMember.group_id == group_id)
    )
    rows = result.all()

    return {
        "id": str(group.id),
        "group_type": group.group_type,
        "status": group.status,
        "members": [
            {
                "image_id": str(member.image_id),
                "is_primary": member.is_primary,
                "filename": image.filename,
                "original_path": image.original_path,
            }
            for member, image in rows
        ],
    }


@router.post("/projects/{project_id}/dedup/groups/{group_id}/resolve")
async def resolve_group(
    project_id: UUID,
    group_id: UUID,
    payload: DedupResolveRequest,
    db: AsyncSession = Depends(get_db),
):
    """Resolve a dedup group - keep one image, handle others."""
    group = await db.get(DedupGroup, group_id)
    if not group or group.project_id != project_id:
        raise HTTPException(status_code=404, detail="Group not found")

    await resolve_dedup_group(db, group_id, payload.keep_image_id, payload.action)
    return {"message": "Group resolved"}
