"""P4: Operational tools — config templates, dataset health, experiment tags."""
from __future__ import annotations

from collections import Counter
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.annotation import Annotation
from app.models.dataset import Dataset, DatasetImage
from app.models.experiment import Experiment, TrainingConfigTemplate
from app.models.image import Image
from app.models.project import Label

router = APIRouter(tags=["ops"])


# ============================================================
# 1. Training Config Templates
# ============================================================


class ConfigTemplateCreate(BaseModel):
    name: str
    description: str | None = None
    config: dict
    source_experiment_id: UUID | None = None
    tags: dict | None = None
    is_default: bool = False


class ConfigTemplateUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    config: dict | None = None
    tags: dict | None = None
    is_default: bool | None = None


class ConfigTemplateResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    description: str | None
    config: dict
    source_experiment_id: UUID | None
    tags: dict | None
    is_default: bool
    created_at: str | None
    updated_at: str | None

    model_config = {"from_attributes": True}


@router.get("/projects/{project_id}/config-templates")
async def list_config_templates(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all saved training config templates for a project."""
    result = await db.execute(
        select(TrainingConfigTemplate)
        .where(TrainingConfigTemplate.project_id == project_id)
        .order_by(desc(TrainingConfigTemplate.created_at))
    )
    templates = result.scalars().all()
    return [
        {
            "id": str(t.id),
            "name": t.name,
            "description": t.description,
            "config": t.config,
            "source_experiment_id": str(t.source_experiment_id) if t.source_experiment_id else None,
            "tags": t.tags,
            "is_default": t.is_default,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in templates
    ]


@router.post("/projects/{project_id}/config-templates")
async def create_config_template(
    project_id: UUID,
    payload: ConfigTemplateCreate,
    db: AsyncSession = Depends(get_db),
):
    """Save a training config as a reusable template."""
    # If set as default, unset other defaults
    if payload.is_default:
        existing = (await db.execute(
            select(TrainingConfigTemplate).where(
                TrainingConfigTemplate.project_id == project_id,
                TrainingConfigTemplate.is_default == True,
            )
        )).scalars().all()
        for t in existing:
            t.is_default = False

    template = TrainingConfigTemplate(
        id=uuid4(),
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        config=payload.config,
        source_experiment_id=payload.source_experiment_id,
        tags=payload.tags,
        is_default=payload.is_default,
    )
    db.add(template)
    await db.flush()

    return {
        "id": str(template.id),
        "name": template.name,
        "is_default": template.is_default,
    }


@router.post("/projects/{project_id}/config-templates/from-experiment/{experiment_id}")
async def create_template_from_experiment(
    project_id: UUID,
    experiment_id: UUID,
    name: str = Query(..., description="Template name"),
    db: AsyncSession = Depends(get_db),
):
    """Create a config template from an existing experiment's config."""
    exp = await db.get(Experiment, experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Experiment not found")

    config = exp.full_config or exp.hydra_config
    if not config:
        raise HTTPException(status_code=400, detail="Experiment has no config")

    template = TrainingConfigTemplate(
        id=uuid4(),
        project_id=project_id,
        name=name,
        description=f"Extracted from experiment: {exp.name}",
        config=config,
        source_experiment_id=experiment_id,
    )
    db.add(template)
    await db.flush()

    return {
        "id": str(template.id),
        "name": template.name,
        "source_experiment": exp.name,
    }


@router.patch("/projects/{project_id}/config-templates/{template_id}")
async def update_config_template(
    project_id: UUID,
    template_id: UUID,
    payload: ConfigTemplateUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update a config template."""
    t = await db.get(TrainingConfigTemplate, template_id)
    if not t or t.project_id != project_id:
        raise HTTPException(status_code=404, detail="Template not found")

    if payload.name is not None:
        t.name = payload.name
    if payload.description is not None:
        t.description = payload.description
    if payload.config is not None:
        t.config = payload.config
    if payload.tags is not None:
        t.tags = payload.tags
    if payload.is_default is not None:
        if payload.is_default:
            # Unset other defaults
            existing = (await db.execute(
                select(TrainingConfigTemplate).where(
                    TrainingConfigTemplate.project_id == project_id,
                    TrainingConfigTemplate.is_default == True,
                    TrainingConfigTemplate.id != template_id,
                )
            )).scalars().all()
            for et in existing:
                et.is_default = False
        t.is_default = payload.is_default

    await db.flush()
    return {"id": str(t.id), "name": t.name, "is_default": t.is_default}


@router.delete("/projects/{project_id}/config-templates/{template_id}")
async def delete_config_template(
    project_id: UUID,
    template_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete a config template."""
    t = await db.get(TrainingConfigTemplate, template_id)
    if not t or t.project_id != project_id:
        raise HTTPException(status_code=404, detail="Template not found")
    await db.delete(t)
    await db.flush()
    return {"message": "Template deleted"}


# ============================================================
# 2. Dataset Health Check
# ============================================================


@router.get("/projects/{project_id}/datasets/{dataset_id}/health")
async def dataset_health_check(
    project_id: UUID,
    dataset_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Comprehensive health check for a dataset.

    Returns:
    - Class distribution analysis
    - Annotation coverage
    - Imbalance metrics
    - Quality indicators
    """
    dataset = await db.get(Dataset, dataset_id)
    if not dataset or dataset.project_id != project_id:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Get all images in dataset
    di_result = await db.execute(
        select(DatasetImage).where(DatasetImage.dataset_id == dataset_id)
    )
    dataset_images = di_result.scalars().all()
    total_images = len(dataset_images)

    if total_images == 0:
        return {
            "dataset_id": str(dataset_id),
            "total_images": 0,
            "annotation_coverage": 0,
            "class_distribution": {},
            "imbalance_ratio": 0,
            "quality_score": 0,
            "issues": ["数据集为空"],
        }

    image_ids = [di.image_id for di in dataset_images]

    # Split distribution
    split_counts = Counter(di.split or "unassigned" for di in dataset_images)

    # Get labels for this project
    labels = (await db.execute(
        select(Label).where(Label.project_id == project_id, Label.is_active == True)
    )).scalars().all()
    label_id_to_name = {l.id: l.name for l in labels}

    # Get annotations for these images
    labeled_count = 0
    ignored_count = 0
    class_counts: Counter[str] = Counter()
    unlabeled_ids: list[str] = []

    for img_id in image_ids:
        ann = (await db.execute(
            select(Annotation)
            .where(Annotation.image_id == img_id)
            .order_by(desc(Annotation.version))
            .limit(1)
        )).scalar_one_or_none()

        if ann:
            if ann.is_ignored:
                ignored_count += 1
            elif ann.label_id:
                labeled_count += 1
                label_name = label_id_to_name.get(ann.label_id, "unknown")
                class_counts[label_name] += 1
            else:
                unlabeled_ids.append(str(img_id))
        else:
            unlabeled_ids.append(str(img_id))

    # Compute imbalance ratio
    counts = list(class_counts.values())
    imbalance_ratio = (max(counts) / min(counts)) if counts and min(counts) > 0 else 0

    # Coverage
    annotation_coverage = labeled_count / total_images if total_images > 0 else 0

    # Quality score (0-100)
    issues: list[str] = []
    quality_score = 100

    if annotation_coverage < 0.5:
        issues.append(f"标注覆盖率过低 ({annotation_coverage:.0%})")
        quality_score -= 30
    elif annotation_coverage < 0.8:
        issues.append(f"标注覆盖率偏低 ({annotation_coverage:.0%})")
        quality_score -= 15

    if imbalance_ratio > 10:
        issues.append(f"类别严重不平衡 (比率 {imbalance_ratio:.1f}:1)")
        quality_score -= 25
    elif imbalance_ratio > 5:
        issues.append(f"类别不平衡 (比率 {imbalance_ratio:.1f}:1)")
        quality_score -= 10

    if len(class_counts) < 2:
        issues.append("类别数不足 (需至少2个类别)")
        quality_score -= 20

    min_per_class = min(counts) if counts else 0
    if min_per_class < 10:
        issues.append(f"最少类别仅有 {min_per_class} 个样本")
        quality_score -= 15

    if ignored_count > total_images * 0.1:
        issues.append(f"忽略图像过多 ({ignored_count}/{total_images})")
        quality_score -= 5

    if not issues:
        issues.append("数据集健康状态良好")

    quality_score = max(0, quality_score)

    return {
        "dataset_id": str(dataset_id),
        "dataset_name": dataset.name,
        "dataset_type": dataset.dataset_type,
        "total_images": total_images,
        "labeled_count": labeled_count,
        "unlabeled_count": len(unlabeled_ids),
        "ignored_count": ignored_count,
        "annotation_coverage": round(annotation_coverage, 4),
        "class_distribution": dict(class_counts.most_common()),
        "split_distribution": dict(split_counts),
        "imbalance_ratio": round(imbalance_ratio, 2),
        "min_class_count": min_per_class,
        "max_class_count": max(counts) if counts else 0,
        "quality_score": quality_score,
        "issues": issues,
    }


# ============================================================
# 3. Experiment Tags & Notes
# ============================================================


class ExperimentTagsUpdate(BaseModel):
    tags: dict | None = None
    notes: str | None = None


@router.patch("/projects/{project_id}/experiments/{experiment_id}/metadata")
async def update_experiment_metadata(
    project_id: UUID,
    experiment_id: UUID,
    payload: ExperimentTagsUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update experiment tags and notes."""
    exp = await db.get(Experiment, experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Experiment not found")

    if payload.tags is not None:
        exp.tags = payload.tags
    if payload.notes is not None:
        exp.notes = payload.notes

    await db.flush()
    return {
        "experiment_id": str(exp.id),
        "tags": exp.tags,
        "notes": exp.notes,
    }


@router.get("/projects/{project_id}/experiments/{experiment_id}/metadata")
async def get_experiment_metadata(
    project_id: UUID,
    experiment_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get experiment tags, notes, and full lineage info."""
    exp = await db.get(Experiment, experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Experiment not found")

    # Gather related entities for lineage context
    train_ds = await db.get(Dataset, exp.dataset_id) if exp.dataset_id else None
    test_ds = await db.get(Dataset, exp.test_dataset_id) if exp.test_dataset_id else None

    return {
        "experiment_id": str(exp.id),
        "name": exp.name,
        "status": exp.status,
        "tags": exp.tags,
        "notes": exp.notes,
        "hydra_config": exp.hydra_config,
        "full_config": exp.full_config,
        "metrics": exp.metrics,
        "train_dataset": {"id": str(train_ds.id), "name": train_ds.name} if train_ds else None,
        "test_dataset": {"id": str(test_ds.id), "name": test_ds.name} if test_ds else None,
        "train_snapshot_id": str(exp.train_snapshot_id) if exp.train_snapshot_id else None,
        "split_seed": exp.split_seed,
        "created_at": exp.created_at.isoformat() if exp.created_at else None,
        "completed_at": exp.completed_at.isoformat() if exp.completed_at else None,
    }


# ============================================================
# 4. ONNX Export with Metadata Manifest
# ============================================================


@router.post("/projects/{project_id}/models/{model_id}/export-onnx-manifest")
async def export_onnx_with_manifest(
    project_id: UUID,
    model_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Export a model to ONNX and generate a metadata manifest alongside it.

    The manifest includes: model lineage, training config, class names,
    metrics, and checksums for reproducibility and deployment verification.
    """
    import hashlib
    import json
    from pathlib import Path
    from datetime import datetime, timezone

    from app.models.experiment import ModelCheckpoint

    ckpt = await db.get(ModelCheckpoint, model_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Checkpoint not found")

    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint not in this project")

    # Check if ONNX export already exists
    if not ckpt.onnx_path:
        raise HTTPException(
            status_code=400,
            detail="请先通过 /models/{model_id}/export-onnx 导出 ONNX 模型",
        )

    onnx_path = Path(ckpt.onnx_path)
    if not onnx_path.exists():
        raise HTTPException(status_code=400, detail="ONNX file not found on disk")

    # Compute ONNX file checksum
    sha256 = hashlib.sha256()
    with open(onnx_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    onnx_checksum = sha256.hexdigest()

    # Get class names
    labels = (await db.execute(
        select(Label)
        .where(Label.project_id == project_id, Label.is_active == True)
        .order_by(Label.sort_order)
    )).scalars().all()
    class_names = [l.name for l in labels]

    # Get dataset info
    train_ds = await db.get(Dataset, exp.dataset_id) if exp.dataset_id else None

    # Build manifest
    manifest = {
        "schema_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "model": {
            "checkpoint_id": str(ckpt.id),
            "name": ckpt.name,
            "checkpoint_type": ckpt.checkpoint_type,
            "lifecycle_stage": ckpt.lifecycle_stage,
            "pt_checksum": ckpt.file_checksum,
            "onnx_path": str(onnx_path),
            "onnx_checksum": onnx_checksum,
        },
        "experiment": {
            "id": str(exp.id),
            "name": exp.name,
            "backbone": (exp.hydra_config or {}).get("model", {}).get("backbone", "unknown"),
            "task_type": (exp.hydra_config or {}).get("data", {}).get("task_type", "unknown"),
        },
        "training": {
            "dataset_id": str(exp.dataset_id) if exp.dataset_id else None,
            "dataset_name": train_ds.name if train_ds else None,
            "snapshot_id": str(exp.train_snapshot_id) if exp.train_snapshot_id else None,
            "split_seed": exp.split_seed,
            "config": exp.full_config or exp.hydra_config,
        },
        "classification": {
            "num_classes": len(class_names),
            "class_names": class_names,
            "class_to_idx": {name: i for i, name in enumerate(class_names)},
        },
        "metrics": ckpt.metrics,
    }

    # Write manifest next to ONNX file
    manifest_path = onnx_path.with_suffix(".manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return {
        "onnx_path": str(onnx_path),
        "manifest_path": str(manifest_path),
        "onnx_checksum": onnx_checksum,
        "class_names": class_names,
        "num_classes": len(class_names),
    }
