"""Project and Label CRUD API routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Label, Project
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.project import (
    LabelCreate,
    LabelResponse,
    LabelUpdate,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


# --- Project endpoints ---

@router.get("/", response_model=PaginatedResponse[ProjectResponse])
async def list_projects(
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> PaginatedResponse[ProjectResponse]:
    """List all projects with label and image counts."""
    count_stmt = select(func.count(Project.id))
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    offset = (page - 1) * page_size
    stmt = (
        select(Project)
        .order_by(Project.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    projects = result.scalars().all()

    # Fetch counts for each project
    label_counts = await db.execute(
        select(Label.project_id, func.count(Label.id))
        .where(Label.project_id.in_(p.id for p in projects))
        .group_by(Label.project_id)
    )
    label_count_map = dict(label_counts.all())

    from app.models.image import Image
    image_counts = await db.execute(
        select(Image.project_id, func.count(Image.id))
        .where(Image.project_id.in_(p.id for p in projects))
        .group_by(Image.project_id)
    )
    image_count_map = dict(image_counts.all())

    items = [
        ProjectResponse(
            id=p.id,
            name=p.name,
            description=p.description,
            task_type=p.task_type,
            settings=p.settings or {},
            created_at=p.created_at,
            updated_at=p.updated_at,
            label_count=label_count_map.get(p.id, 0),
            image_count=image_count_map.get(p.id, 0),
        )
        for p in projects
    ]

    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/stats/global")
async def global_stats(db: AsyncSession = Depends(get_db)):
    """Global dashboard statistics across all projects."""
    from app.models.image import Image
    from app.models.annotation import Annotation
    from app.models.experiment import ModelCheckpoint

    project_count = await db.scalar(select(func.count(Project.id))) or 0
    image_count = await db.scalar(select(func.count(Image.id))) or 0
    labeled_count = await db.scalar(
        select(func.count(func.distinct(Annotation.image_id)))
    ) or 0
    model_count = await db.scalar(select(func.count(ModelCheckpoint.id))) or 0

    return {
        "project_count": project_count,
        "image_count": image_count,
        "labeled_count": labeled_count,
        "model_count": model_count,
    }


@router.post("/", response_model=ProjectResponse, status_code=201)
async def create_project(
    payload: ProjectCreate,
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Create a new project."""
    project = Project(
        name=payload.name,
        description=payload.description,
        task_type=payload.task_type,
        settings=payload.settings or {},
    )
    db.add(project)
    await db.flush()
    await db.refresh(project)
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        task_type=project.task_type,
        settings=project.settings or {},
        created_at=project.created_at,
        updated_at=project.updated_at,
        label_count=0,
        image_count=0,
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Get project by ID."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    from app.models.image import Image
    label_count = await db.scalar(select(func.count(Label.id)).where(Label.project_id == project_id))
    image_count = await db.scalar(select(func.count(Image.id)).where(Image.project_id == project_id))

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        task_type=project.task_type,
        settings=project.settings or {},
        created_at=project.created_at,
        updated_at=project.updated_at,
        label_count=label_count or 0,
        image_count=image_count or 0,
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Update a project."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(project, key, value)

    await db.flush()
    await db.refresh(project)

    from app.models.image import Image
    label_count = await db.scalar(select(func.count(Label.id)).where(Label.project_id == project_id))
    image_count = await db.scalar(select(func.count(Image.id)).where(Image.project_id == project_id))

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        task_type=project.task_type,
        settings=project.settings or {},
        created_at=project.created_at,
        updated_at=project.updated_at,
        label_count=label_count or 0,
        image_count=image_count or 0,
    )


@router.delete("/{project_id}", response_model=MessageResponse)
async def delete_project(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a project."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    await db.delete(project)
    return MessageResponse(message="Project deleted")


# --- Label endpoints ---

@router.get("/{project_id}/labels", response_model=list[LabelResponse])
async def list_labels(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[LabelResponse]:
    """List all labels for a project."""
    project_result = await db.execute(select(Project).where(Project.id == project_id))
    if not project_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Project not found")

    result = await db.execute(
        select(Label)
        .where(Label.project_id == project_id)
        .order_by(Label.sort_order, Label.name)
    )
    labels = result.scalars().all()
    return [LabelResponse.model_validate(l) for l in labels]


@router.post("/{project_id}/labels", response_model=LabelResponse, status_code=201)
async def create_label(
    project_id: UUID,
    payload: LabelCreate,
    db: AsyncSession = Depends(get_db),
) -> LabelResponse:
    """Create a label for a project."""
    project_result = await db.execute(select(Project).where(Project.id == project_id))
    if not project_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Project not found")

    # Auto-assign sort_order if not provided (next available)
    if payload.sort_order == 0:
        max_order = await db.scalar(
            select(func.coalesce(func.max(Label.sort_order), -1))
            .where(Label.project_id == project_id)
        )
        next_order = (max_order or 0) + 1
    else:
        next_order = payload.sort_order

    label = Label(
        project_id=project_id,
        name=payload.name,
        color=payload.color,
        sort_order=next_order,
    )
    db.add(label)
    await db.flush()
    await db.refresh(label)
    return LabelResponse.model_validate(label)


@router.patch("/{project_id}/labels/{label_id}", response_model=LabelResponse)
async def update_label(
    project_id: UUID,
    label_id: UUID,
    payload: LabelUpdate,
    db: AsyncSession = Depends(get_db),
) -> LabelResponse:
    """Update a label."""
    result = await db.execute(
        select(Label)
        .where(Label.id == label_id, Label.project_id == project_id)
    )
    label = result.scalar_one_or_none()
    if not label:
        raise HTTPException(status_code=404, detail="Label not found")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(label, key, value)

    await db.flush()
    await db.refresh(label)
    return LabelResponse.model_validate(label)


@router.post("/{project_id}/labels/reorder")
async def reorder_labels(
    project_id: UUID,
    label_ids: list[UUID],
    db: AsyncSession = Depends(get_db),
):
    """Reorder labels by providing ordered list of label IDs."""
    for i, lid in enumerate(label_ids):
        result = await db.execute(
            select(Label).where(Label.id == lid, Label.project_id == project_id)
        )
        label = result.scalar_one_or_none()
        if label:
            label.sort_order = i
    await db.flush()
    return {"message": "Labels reordered"}


@router.delete("/{project_id}/labels/{label_id}", response_model=MessageResponse)
async def delete_label(
    project_id: UUID,
    label_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a label."""
    result = await db.execute(
        select(Label)
        .where(Label.id == label_id, Label.project_id == project_id)
    )
    label = result.scalar_one_or_none()
    if not label:
        raise HTTPException(status_code=404, detail="Label not found")

    await db.delete(label)
    return MessageResponse(message="Label deleted")
