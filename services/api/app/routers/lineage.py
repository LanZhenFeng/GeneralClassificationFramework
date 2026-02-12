"""P2: Lineage, snapshot diff/rollback, and model registry API routes."""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.dataset import Dataset, DatasetImage, DatasetSnapshot
from app.models.experiment import (
    Experiment,
    ModelCheckpoint,
    ModelVersion,
    RegisteredModel,
)
from app.models.project import Project

router = APIRouter(tags=["lineage"])


# ============================================================
# 1. Lineage DAG API
# ============================================================


@router.get("/projects/{project_id}/lineage")
async def get_project_lineage(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Return the full lineage DAG for a project.

    Nodes: datasets, snapshots, experiments, model checkpoints, registered models.
    Edges: dataset→experiment, experiment→checkpoint, snapshot→experiment, etc.
    """
    # Datasets
    datasets = (await db.execute(
        select(Dataset).where(Dataset.project_id == project_id)
        .order_by(Dataset.created_at)
    )).scalars().all()

    # Snapshots
    ds_ids = [d.id for d in datasets]
    snapshots = []
    if ds_ids:
        snapshots = (await db.execute(
            select(DatasetSnapshot).where(DatasetSnapshot.dataset_id.in_(ds_ids))
            .order_by(DatasetSnapshot.created_at)
        )).scalars().all()

    # Experiments
    experiments = (await db.execute(
        select(Experiment).where(Experiment.project_id == project_id)
        .order_by(Experiment.created_at)
    )).scalars().all()

    # Checkpoints
    exp_ids = [e.id for e in experiments]
    checkpoints = []
    if exp_ids:
        checkpoints = (await db.execute(
            select(ModelCheckpoint).where(ModelCheckpoint.experiment_id.in_(exp_ids))
            .order_by(ModelCheckpoint.created_at)
        )).scalars().all()

    # Registered models
    reg_models = (await db.execute(
        select(RegisteredModel).where(RegisteredModel.project_id == project_id)
    )).scalars().all()

    reg_model_ids = [rm.id for rm in reg_models]
    versions = []
    if reg_model_ids:
        versions = (await db.execute(
            select(ModelVersion).where(ModelVersion.registered_model_id.in_(reg_model_ids))
        )).scalars().all()

    # Build nodes
    nodes = []
    edges = []

    for ds in datasets:
        nodes.append({
            "id": str(ds.id), "type": "dataset",
            "label": ds.name, "dataset_type": ds.dataset_type,
            "version": ds.version, "created_at": ds.created_at.isoformat(),
        })
        if ds.parent_id:
            edges.append({"source": str(ds.parent_id), "target": str(ds.id), "type": "parent"})

    for s in snapshots:
        nodes.append({
            "id": str(s.id), "type": "snapshot",
            "label": s.version_tag,
            "total_images": s.total_images,
            "train_count": s.train_count, "val_count": s.val_count, "test_count": s.test_count,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        })
        edges.append({"source": str(s.dataset_id), "target": str(s.id), "type": "snapshot_of"})

    for exp in experiments:
        nodes.append({
            "id": str(exp.id), "type": "experiment",
            "label": exp.name, "status": exp.status,
            "backbone": (exp.hydra_config or {}).get("model", {}).get("backbone", ""),
            "created_at": exp.created_at.isoformat() if exp.created_at else None,
        })
        if exp.dataset_id:
            edges.append({"source": str(exp.dataset_id), "target": str(exp.id), "type": "trained_on"})
        if exp.test_dataset_id:
            edges.append({"source": str(exp.test_dataset_id), "target": str(exp.id), "type": "tested_on"})
        if exp.train_snapshot_id:
            edges.append({"source": str(exp.train_snapshot_id), "target": str(exp.id), "type": "snapshot_used"})

    for ckpt in checkpoints:
        nodes.append({
            "id": str(ckpt.id), "type": "checkpoint",
            "label": ckpt.name or f"{ckpt.checkpoint_type}",
            "checkpoint_type": ckpt.checkpoint_type,
            "lifecycle_stage": ckpt.lifecycle_stage,
            "created_at": ckpt.created_at.isoformat() if ckpt.created_at else None,
        })
        edges.append({"source": str(ckpt.experiment_id), "target": str(ckpt.id), "type": "produced"})

    for rm in reg_models:
        nodes.append({
            "id": str(rm.id), "type": "registered_model",
            "label": rm.name,
            "champion_version_id": str(rm.champion_version_id) if rm.champion_version_id else None,
        })

    for v in versions:
        edges.append({"source": str(v.checkpoint_id), "target": str(v.registered_model_id), "type": "registered_as"})

    return {"nodes": nodes, "edges": edges}


# ============================================================
# 2. Snapshot Diff API
# ============================================================


class SnapshotDiffResponse(BaseModel):
    snapshot_a_id: str
    snapshot_b_id: str
    added: list[dict]      # images in B but not in A
    removed: list[dict]    # images in A but not in B
    relabeled: list[dict]  # images in both but different labels
    unchanged: int


@router.get("/projects/{project_id}/snapshots/diff")
async def diff_snapshots(
    project_id: UUID,
    snapshot_a: UUID = Query(..., description="Earlier snapshot ID"),
    snapshot_b: UUID = Query(..., description="Later snapshot ID"),
    db: AsyncSession = Depends(get_db),
):
    """Compare two dataset snapshots and return the diff.

    Shows which images were added, removed, or relabeled between the two snapshots.
    """
    sa = await db.get(DatasetSnapshot, snapshot_a)
    sb = await db.get(DatasetSnapshot, snapshot_b)
    if not sa or not sb:
        raise HTTPException(status_code=404, detail="Snapshot not found")

    # Use the JSON-stored image_annotations (P0)
    records_a = {r["image_id"]: r for r in (sa.image_annotations or [])}
    records_b = {r["image_id"]: r for r in (sb.image_annotations or [])}

    ids_a = set(records_a.keys())
    ids_b = set(records_b.keys())

    added = [records_b[img_id] for img_id in (ids_b - ids_a)]
    removed = [records_a[img_id] for img_id in (ids_a - ids_b)]

    relabeled = []
    unchanged = 0
    for img_id in ids_a & ids_b:
        ra, rb = records_a[img_id], records_b[img_id]
        if ra.get("label_id") != rb.get("label_id") or ra.get("label_name") != rb.get("label_name"):
            relabeled.append({
                "image_id": img_id,
                "old_label": ra.get("label_name"),
                "new_label": rb.get("label_name"),
                "old_version": ra.get("annotation_version"),
                "new_version": rb.get("annotation_version"),
            })
        else:
            unchanged += 1

    return SnapshotDiffResponse(
        snapshot_a_id=str(snapshot_a),
        snapshot_b_id=str(snapshot_b),
        added=added,
        removed=removed,
        relabeled=relabeled,
        unchanged=unchanged,
    )


# ============================================================
# 3. Snapshot Rollback API (create new dataset from snapshot)
# ============================================================


class SnapshotRollbackRequest(BaseModel):
    name: str
    dataset_type: str = "train"


@router.post("/projects/{project_id}/snapshots/{snapshot_id}/rollback")
async def rollback_to_snapshot(
    project_id: UUID,
    snapshot_id: UUID,
    payload: SnapshotRollbackRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create a new dataset from a snapshot, effectively 'rolling back' to that point.

    The new dataset will contain exactly the images that were in the snapshot.
    """
    snapshot = await db.get(DatasetSnapshot, snapshot_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="Snapshot not found")

    if not snapshot.image_annotations:
        raise HTTPException(
            status_code=400,
            detail="Snapshot has no image_annotations data (pre-P0 snapshot)",
        )

    # Determine parent and version
    parent_ds = await db.get(Dataset, snapshot.dataset_id)
    new_version = (parent_ds.version + 1) if parent_ds else 1

    # Create new dataset
    new_dataset = Dataset(
        id=uuid4(),
        project_id=project_id,
        name=payload.name,
        dataset_type=payload.dataset_type,
        version=new_version,
        parent_id=snapshot.dataset_id,
        stats=snapshot.class_distribution,
    )
    db.add(new_dataset)
    await db.flush()

    # Update parent version
    if parent_ds:
        parent_ds.version = new_version

    # Add images from snapshot
    added = 0
    for rec in snapshot.image_annotations:
        img_id = rec.get("image_id")
        if not img_id:
            continue
        di = DatasetImage(
            id=uuid4(),
            dataset_id=new_dataset.id,
            image_id=UUID(img_id),
            split=rec.get("split"),
        )
        db.add(di)
        added += 1

    await db.flush()

    return {
        "dataset_id": str(new_dataset.id),
        "name": new_dataset.name,
        "version": new_dataset.version,
        "parent_id": str(new_dataset.parent_id),
        "images_restored": added,
        "from_snapshot": str(snapshot_id),
        "from_snapshot_tag": snapshot.version_tag,
    }


# ============================================================
# 4. Model Registry API
# ============================================================


class RegisterModelRequest(BaseModel):
    name: str
    description: str | None = None
    checkpoint_id: UUID
    notes: str | None = None


class PromoteVersionRequest(BaseModel):
    stage: str  # staging → production → archived


@router.get("/projects/{project_id}/registry")
async def list_registered_models(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all registered models for a project with their versions."""
    models = (await db.execute(
        select(RegisteredModel).where(RegisteredModel.project_id == project_id)
        .order_by(desc(RegisteredModel.created_at))
    )).scalars().all()

    result = []
    for m in models:
        versions = (await db.execute(
            select(ModelVersion).where(ModelVersion.registered_model_id == m.id)
            .order_by(desc(ModelVersion.version))
        )).scalars().all()

        result.append({
            "id": str(m.id),
            "name": m.name,
            "description": m.description,
            "champion_version_id": str(m.champion_version_id) if m.champion_version_id else None,
            "tags": m.tags,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "versions": [
                {
                    "id": str(v.id),
                    "version": v.version,
                    "stage": v.stage,
                    "checkpoint_id": str(v.checkpoint_id),
                    "metrics": v.metrics,
                    "notes": v.notes,
                    "created_at": v.created_at.isoformat() if v.created_at else None,
                }
                for v in versions
            ],
        })

    return result


@router.post("/projects/{project_id}/registry")
async def register_model_version(
    project_id: UUID,
    payload: RegisterModelRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a checkpoint under a named model (creates model if not exists).

    Auto-increments version number.
    """
    # Validate checkpoint
    ckpt = await db.get(ModelCheckpoint, payload.checkpoint_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Checkpoint not found")

    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint not in this project")

    # Find or create registered model
    result = await db.execute(
        select(RegisteredModel).where(
            RegisteredModel.project_id == project_id,
            RegisteredModel.name == payload.name,
        )
    )
    reg_model = result.scalar_one_or_none()

    if not reg_model:
        reg_model = RegisteredModel(
            id=uuid4(),
            project_id=project_id,
            name=payload.name,
            description=payload.description,
        )
        db.add(reg_model)
        await db.flush()

    # 去重保护：同一 checkpoint 不能在同一 RegisteredModel 下重复注册
    existing_version = (await db.execute(
        select(ModelVersion).where(
            ModelVersion.registered_model_id == reg_model.id,
            ModelVersion.checkpoint_id == payload.checkpoint_id,
        )
    )).scalar_one_or_none()
    if existing_version:
        raise HTTPException(
            status_code=409,
            detail=f"Checkpoint already registered as v{existing_version.version} in '{reg_model.name}'",
        )

    # Determine next version
    max_version = (await db.execute(
        select(func.max(ModelVersion.version))
        .where(ModelVersion.registered_model_id == reg_model.id)
    )).scalar() or 0

    next_version = max_version + 1

    # Create version
    mv = ModelVersion(
        id=uuid4(),
        registered_model_id=reg_model.id,
        checkpoint_id=payload.checkpoint_id,
        version=next_version,
        stage="staging",
        metrics=ckpt.metrics,
        notes=payload.notes,
    )
    db.add(mv)

    # 联动更新 checkpoint 的 is_registered 与 lifecycle_stage
    ckpt.is_registered = True
    ckpt.lifecycle_stage = "registered"

    # If this is the first version, auto-champion it
    if next_version == 1:
        reg_model.champion_version_id = mv.id
        mv.stage = "production"

    await db.flush()

    return {
        "registered_model_id": str(reg_model.id),
        "model_name": reg_model.name,
        "version_id": str(mv.id),
        "version": next_version,
        "stage": mv.stage,
    }


@router.patch("/projects/{project_id}/registry/{model_id}/versions/{version_id}/promote")
async def promote_model_version(
    project_id: UUID,
    model_id: UUID,
    version_id: UUID,
    payload: PromoteVersionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Promote a model version to a new stage (staging → production → archived)."""
    mv = await db.get(ModelVersion, version_id)
    if not mv or mv.registered_model_id != model_id:
        raise HTTPException(status_code=404, detail="Model version not found")

    reg_model = await db.get(RegisteredModel, model_id)
    if not reg_model or reg_model.project_id != project_id:
        raise HTTPException(status_code=404, detail="Registered model not found")

    old_stage = mv.stage
    mv.stage = payload.stage

    # If promoting to production, demote current champion
    if payload.stage == "production":
        # Archive previous production version
        if reg_model.champion_version_id and reg_model.champion_version_id != version_id:
            old_champion = await db.get(ModelVersion, reg_model.champion_version_id)
            if old_champion:
                old_champion.stage = "archived"

        reg_model.champion_version_id = version_id

        # Update checkpoint lifecycle
        ckpt = await db.get(ModelCheckpoint, mv.checkpoint_id)
        if ckpt:
            ckpt.lifecycle_stage = "champion"

    await db.flush()

    return {
        "version_id": str(version_id),
        "old_stage": old_stage,
        "new_stage": mv.stage,
        "is_champion": reg_model.champion_version_id == version_id,
    }
