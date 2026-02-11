"""Active learning API routes."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.active_learning import ALSession, ALIteration, AnnotationQueue
from app.schemas.annotation import AnnotationQueueResponse
from app.services.active_learning_service import (
    compute_al_status,
    create_al_session,
    create_al_iteration,
    generate_expansion_queue,
    generate_expansion_queues,
    generate_refine_queues,
    generate_relabel_queue,
)

router = APIRouter(tags=["active_learning"])


class ALSessionCreate(BaseModel):
    config: dict | None = None


class ALSessionResponse(BaseModel):
    id: UUID
    project_id: UUID
    current_iteration: int
    status: str
    config: dict | None

    model_config = {"from_attributes": True}


class ALIterationResponse(BaseModel):
    id: UUID
    session_id: UUID
    iteration_number: int
    train_dataset_id: UUID | None
    test_dataset_id: UUID | None
    model_id: UUID | None
    metrics: dict | None
    action_taken: str | None

    model_config = {"from_attributes": True}


class ALIterationCreate(BaseModel):
    train_dataset_id: UUID | None = None
    test_dataset_id: UUID | None = None
    model_id: UUID | None = None
    metrics: dict | None = None
    action_taken: str | None = None


class SampleRequest(BaseModel):
    n_samples: int = 200
    strategy: str = "random"  # random|uncertainty|diversity|badge|balanced
    queue_name: str = "Sample Queue"


class RelabelRequest(BaseModel):
    image_scores: list[dict]  # [{"image_id": "...", "score": 0.9}, ...]
    max_items: int = 100
    queue_name: str = "Relabel Queue"


# --- Sessions ---

@router.get("/projects/{project_id}/active-learning/sessions", response_model=list[ALSessionResponse])
async def list_al_sessions(project_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ALSession).where(ALSession.project_id == project_id).order_by(desc(ALSession.created_at))
    )
    return result.scalars().all()


@router.post("/projects/{project_id}/active-learning/sessions", response_model=ALSessionResponse)
async def create_session(
    project_id: UUID, payload: ALSessionCreate, db: AsyncSession = Depends(get_db)
):
    session = await create_al_session(db, project_id, payload.config)
    return session


@router.get("/projects/{project_id}/active-learning/sessions/{session_id}", response_model=ALSessionResponse)
async def get_session(
    project_id: UUID, session_id: UUID, db: AsyncSession = Depends(get_db)
):
    session = await db.get(ALSession, session_id)
    if not session or session.project_id != project_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.patch("/projects/{project_id}/active-learning/sessions/{session_id}")
async def update_session(
    project_id: UUID,
    session_id: UUID,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(ALSession, session_id)
    if not session or session.project_id != project_id:
        raise HTTPException(status_code=404, detail="Session not found")
    if status:
        session.status = status
    return {"message": "Updated"}


# --- Iterations ---

@router.get(
    "/projects/{project_id}/active-learning/sessions/{session_id}/iterations",
    response_model=list[ALIterationResponse],
)
async def list_iterations(
    project_id: UUID, session_id: UUID, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(ALIteration).where(ALIteration.session_id == session_id).order_by(ALIteration.iteration_number)
    )
    return result.scalars().all()


@router.post(
    "/projects/{project_id}/active-learning/sessions/{session_id}/iterations",
    response_model=ALIterationResponse,
)
async def add_iteration(
    project_id: UUID,
    session_id: UUID,
    payload: ALIterationCreate,
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(ALSession, session_id)
    if not session or session.project_id != project_id:
        raise HTTPException(status_code=404, detail="Session not found")

    next_num = session.current_iteration + 1
    iteration = await create_al_iteration(
        db,
        session_id,
        next_num,
        train_dataset_id=payload.train_dataset_id,
        test_dataset_id=payload.test_dataset_id,
        model_id=payload.model_id,
        metrics=payload.metrics,
        action_taken=payload.action_taken,
    )
    session.current_iteration = next_num
    return iteration


# --- Sampling ---

@router.post("/projects/{project_id}/active-learning/sample", response_model=AnnotationQueueResponse)
async def sample_from_pool(
    project_id: UUID,
    payload: SampleRequest,
    session_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Sample images from the unlabeled pool for annotation."""
    try:
        queue = await generate_expansion_queue(
            db,
            project_id,
            session_id,
            n_samples=payload.n_samples,
            strategy=payload.strategy,
            queue_name=payload.queue_name,
        )
        return queue
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/projects/{project_id}/active-learning/relabel", response_model=AnnotationQueueResponse)
async def create_relabel_queue(
    project_id: UUID,
    payload: RelabelRequest,
    session_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Create a relabel queue from scored images."""
    scores = [(UUID(s["image_id"]), s["score"]) for s in payload.image_scores]
    queue = await generate_relabel_queue(
        db,
        project_id,
        session_id,
        scores,
        queue_name=payload.queue_name,
        max_items=payload.max_items,
    )
    return queue


# --- AL Status ---


@router.get("/projects/{project_id}/al/status")
async def get_al_status(project_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get the current active learning status for a project.

    Auto-infers which step the project is at based on data state.
    """
    return await compute_al_status(db, project_id)


# --- Multi-Strategy Queue Generation ---


class RefineQueuesRequest(BaseModel):
    model_id: UUID
    train_dataset_id: UUID
    max_per_queue: int = 50


class ExpansionQueuesRequest(BaseModel):
    n_total_samples: int = 200
    max_per_queue: int = 0  # 0 = auto (no hard cap per queue)


@router.post("/projects/{project_id}/active-learning/refine-queues")
async def create_refine_queues(
    project_id: UUID,
    payload: RefineQueuesRequest,
    session_id: UUID | None = None,
):
    """Generate multi-strategy refine queues for the training set.

    This launches a Celery task that:
    1. Runs inference on training set if predictions don't exist
    2. Generates queues: Prediction Contradiction, Low Confidence, High Entropy
    Returns a task_id for polling progress.
    """
    from app.tasks.training_tasks import prepare_refine_queues

    task = prepare_refine_queues.delay(
        project_id=str(project_id),
        model_id=str(payload.model_id),
        train_dataset_id=str(payload.train_dataset_id),
        session_id=str(session_id) if session_id else None,
        max_per_queue=payload.max_per_queue,
    )
    return {
        "task_id": task.id,
        "status": "pending",
        "message": "正在生成精炼队列（含训练集推理）...",
    }


@router.post("/projects/{project_id}/active-learning/expansion-queues")
async def create_expansion_queues(
    project_id: UUID,
    payload: ExpansionQueuesRequest,
    session_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Generate multi-strategy expansion queues from the unlabeled pool.

    Creates queues: Uncertainty Sampling, Balanced Sampling, Random Diversity.
    Distribution-aware budget allocation.
    """
    try:
        queues = await generate_expansion_queues(
            db, project_id, session_id,
            n_total_samples=payload.n_total_samples,
            max_per_queue=payload.max_per_queue,
        )
        return {
            "queues": [
                {
                    "id": str(q.id),
                    "name": q.name,
                    "queue_type": q.queue_type,
                    "total_items": q.total_items,
                }
                for q in queues
            ],
            "total_items": sum(q.total_items for q in queues),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- Queue Management ---

from app.models.active_learning import AnnotationQueueItem


@router.get("/projects/{project_id}/queues")
async def list_queues(project_id: UUID, db: AsyncSession = Depends(get_db)):
    """List all annotation queues for a project."""
    result = await db.execute(
        select(AnnotationQueue)
        .where(AnnotationQueue.project_id == project_id)
        .order_by(desc(AnnotationQueue.created_at))
    )
    queues = result.scalars().all()
    return [
        {
            "id": str(q.id),
            "name": q.name,
            "queue_type": q.queue_type,
            "total_items": q.total_items,
            "completed_items": q.completed_items,
            "status": q.status,
        }
        for q in queues
    ]


@router.get("/projects/{project_id}/queues/{queue_id}/items")
async def get_queue_items(
    project_id: UUID,
    queue_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get items in a specific queue, ordered by priority.

    Returns ALL items (pending + completed) so the workbench can show
    full progress and allow re-visiting completed items.
    Pending items are listed first, then completed.
    """
    from app.models.image import Image

    queue = await db.get(AnnotationQueue, queue_id)
    if not queue or queue.project_id != project_id:
        raise HTTPException(status_code=404, detail="Queue not found")

    result = await db.execute(
        select(AnnotationQueueItem, Image)
        .join(Image, AnnotationQueueItem.image_id == Image.id)
        .where(AnnotationQueueItem.queue_id == queue_id)
        .order_by(
            # Pending first, then completed
            (AnnotationQueueItem.status == "pending").desc(),
            AnnotationQueueItem.priority.desc(),
        )
    )
    rows = result.all()
    return [
        {
            "id": str(item.id),
            "queue_id": str(item.queue_id),
            "image_id": str(item.image_id),
            "priority": item.priority,
            "status": item.status,
            "filename": image.filename,
        }
        for item, image in rows
    ]


@router.patch("/projects/{project_id}/queues/{queue_id}/items/{item_id}")
async def update_queue_item(
    project_id: UUID,
    queue_id: UUID,
    item_id: UUID,
    payload: dict,
    db: AsyncSession = Depends(get_db),
):
    """Update a queue item status (e.g., mark as completed)."""
    item = await db.get(AnnotationQueueItem, item_id)
    if not item or item.queue_id != queue_id:
        raise HTTPException(status_code=404, detail="Queue item not found")

    if "status" in payload:
        old_status = item.status
        item.status = payload["status"]

        # Update queue completed count
        queue = await db.get(AnnotationQueue, queue_id)
        if queue:
            if old_status != "completed" and payload["status"] == "completed":
                queue.completed_items += 1
            elif old_status == "completed" and payload["status"] != "completed":
                queue.completed_items = max(0, queue.completed_items - 1)

            # Auto-complete queue if all items done
            if queue.completed_items >= queue.total_items:
                queue.status = "completed"

    await db.flush()
    return {"id": str(item.id), "status": item.status}
