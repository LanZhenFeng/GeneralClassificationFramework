"""Training API routes - dataset management, config generation, experiment tracking."""
from __future__ import annotations

import os
import yaml
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.annotation import Annotation
from app.models.dataset import Dataset, DatasetImage, DatasetSnapshot
from app.models.experiment import EvaluationRun, Experiment, ModelCheckpoint
from app.models.image import Image
from app.models.project import Label, Project
from app.schemas.training import (
    DatasetCreate,
    DatasetResponse,
    DatasetSnapshotResponse,
    DatasetSplitRequest,
    DiscoverModelsRequest,
    ExperimentCreate,
    ExperimentResponse,
    ExperimentUpdate,
    ModelCheckpointResponse,
    TrainingConfigGenerate,
)
from app.services.dataset_service import create_dataset, split_dataset
from app.services.training_service import export_training_package, generate_hydra_config

settings = get_settings()
router = APIRouter()


# --- Datasets ---


@router.get("/projects/{project_id}/datasets", response_model=list[DatasetResponse])
async def list_datasets(project_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Dataset)
        .where(Dataset.project_id == project_id)
        .order_by(desc(Dataset.created_at))
    )
    datasets = result.scalars().all()
    response = []
    for ds in datasets:
        count_result = await db.execute(
            select(func.count(DatasetImage.id)).where(DatasetImage.dataset_id == ds.id)
        )
        count = count_result.scalar() or 0
        resp = DatasetResponse.model_validate(ds)
        resp.image_count = count
        response.append(resp)
    return response


@router.post("/projects/{project_id}/datasets", response_model=DatasetResponse)
async def create_new_dataset(
    project_id: UUID,
    payload: DatasetCreate,
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    dataset = await create_dataset(
        db,
        project_id,
        payload.name,
        payload.dataset_type,
        image_ids=payload.image_ids,
        sample_count=payload.sample_count,
        sample_strategy=payload.sample_strategy,
    )

    count_result = await db.execute(
        select(func.count(DatasetImage.id)).where(DatasetImage.dataset_id == dataset.id)
    )
    resp = DatasetResponse.model_validate(dataset)
    resp.image_count = count_result.scalar() or 0
    return resp


@router.delete("/projects/{project_id}/datasets/{dataset_id}")
async def delete_dataset(
    project_id: UUID,
    dataset_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete a dataset. Images are returned to the unlabeled pool."""
    dataset = await db.get(Dataset, dataset_id)
    if not dataset or dataset.project_id != project_id:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Delete all dataset-image associations (images remain intact)
    from sqlalchemy import delete as sql_delete
    await db.execute(
        sql_delete(DatasetImage).where(DatasetImage.dataset_id == dataset_id)
    )
    await db.delete(dataset)
    await db.flush()
    return {"message": "Dataset deleted, images returned to pool"}


@router.post("/projects/{project_id}/datasets/{dataset_id}/split")
async def split_ds(
    project_id: UUID,
    dataset_id: UUID,
    payload: DatasetSplitRequest,
    db: AsyncSession = Depends(get_db),
):
    dataset = await db.get(Dataset, dataset_id)
    if not dataset or dataset.project_id != project_id:
        raise HTTPException(status_code=404, detail="Dataset not found")

    result = await split_dataset(
        db, dataset_id, payload.train_ratio, payload.seed
    )
    return result


@router.get("/projects/{project_id}/datasets/{dataset_id}/images")
async def list_dataset_images(
    project_id: UUID,
    dataset_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """List images in a dataset with their brief info."""
    from app.schemas.image import ImageBriefResponse

    # Total count
    count_result = await db.execute(
        select(func.count(DatasetImage.id)).where(DatasetImage.dataset_id == dataset_id)
    )
    total = count_result.scalar() or 0

    # Paginated join
    result = await db.execute(
        select(Image)
        .join(DatasetImage, DatasetImage.image_id == Image.id)
        .where(DatasetImage.dataset_id == dataset_id)
        .order_by(Image.created_at)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    images = result.scalars().all()

    return {
        "items": [ImageBriefResponse.model_validate(img) for img in images],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/projects/{project_id}/datasets/{dataset_id}/export")
async def export_dataset(
    project_id: UUID,
    dataset_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Export dataset as CSV with image paths and labels."""
    dataset = await db.get(Dataset, dataset_id)
    if not dataset or dataset.project_id != project_id:
        raise HTTPException(status_code=404, detail="Dataset not found")

    result = await db.execute(
        select(DatasetImage, Image)
        .join(Image, DatasetImage.image_id == Image.id)
        .where(DatasetImage.dataset_id == dataset_id)
    )
    rows = result.all()

    data = []
    for di, image in rows:
        ann_result = await db.execute(
            select(Annotation)
            .where(Annotation.image_id == image.id)
            .order_by(desc(Annotation.version))
            .limit(1)
        )
        ann = ann_result.scalar_one_or_none()

        entry = {
            "image_path": image.managed_path or image.original_path,
            "split": di.split or "train",
            "label_id": str(ann.label_id) if ann and ann.label_id else "",
            "is_ignored": ann.is_ignored if ann else False,
        }
        if ann and ann.label_values:
            for k, v in ann.label_values.items():
                entry[f"label_{k}"] = v
        data.append(entry)

    return {"items": data, "total": len(data)}


# --- Training Config ---


@router.post("/projects/{project_id}/training/config")
async def generate_config(
    project_id: UUID,
    payload: TrainingConfigGenerate,
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    label_result = await db.execute(
        select(func.count(Label.id)).where(
            Label.project_id == project_id, Label.is_active == True
        )
    )
    num_labels = label_result.scalar() or 2
    num_classes = 1 if project.task_type == "binary" else num_labels

    config = generate_hydra_config(
        project_name=project.name,
        num_classes=num_classes,
        task_type=project.task_type,
        data_file="data.csv",
        image_root="",
        config=payload.model_dump(),
    )

    return {
        "config": config,
        "config_yaml": yaml.dump(config, default_flow_style=False, allow_unicode=True),
    }


@router.post("/projects/{project_id}/training/package")
async def create_training_package(
    project_id: UUID,
    payload: TrainingConfigGenerate,
    dataset_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Generate a self-contained training package."""
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    label_result = await db.execute(
        select(func.count(Label.id)).where(
            Label.project_id == project_id, Label.is_active == True
        )
    )
    num_labels = label_result.scalar() or 2
    num_classes = 1 if project.task_type == "binary" else num_labels

    config = generate_hydra_config(
        project_name=project.name,
        num_classes=num_classes,
        task_type=project.task_type,
        data_file="data.csv",
        image_root="",
        config=payload.model_dump(),
    )

    output_dir = os.path.join(settings.DATA_DIR, str(project_id), "packages")
    pkg_path = export_training_package(output_dir, config, project.name)

    # Auto-create an experiment record so training tab shows it
    exp_name = f"exp_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    experiment = Experiment(
        id=uuid4(),
        project_id=project_id,
        dataset_id=dataset_id,
        name=exp_name,
        hydra_config=config,
        status="pending",
        output_dir=pkg_path,
    )
    db.add(experiment)
    await db.flush()

    return {
        "package_path": pkg_path,
        "config": config,
        "experiment_id": str(experiment.id),
        "experiment_name": exp_name,
    }


# --- Experiments ---


@router.get("/projects/{project_id}/experiments", response_model=list[ExperimentResponse])
async def list_experiments(project_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Experiment)
        .where(Experiment.project_id == project_id)
        .order_by(desc(Experiment.created_at))
    )
    return result.scalars().all()


@router.post("/projects/{project_id}/experiments", response_model=ExperimentResponse)
async def create_experiment(
    project_id: UUID,
    payload: ExperimentCreate,
    db: AsyncSession = Depends(get_db),
):
    exp = Experiment(
        id=uuid4(),
        project_id=project_id,
        name=payload.name,
        dataset_id=payload.dataset_id,
        hydra_config=payload.hydra_config,
        status="pending",
    )
    db.add(exp)
    await db.flush()
    await db.refresh(exp)
    return exp


@router.patch(
    "/projects/{project_id}/experiments/{exp_id}", response_model=ExperimentResponse
)
async def update_experiment(
    project_id: UUID,
    exp_id: UUID,
    payload: ExperimentUpdate,
    db: AsyncSession = Depends(get_db),
):
    exp = await db.get(Experiment, exp_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Experiment not found")

    if payload.status:
        exp.status = payload.status
        if payload.status == "running":
            exp.started_at = datetime.now(timezone.utc)
        elif payload.status in ("completed", "failed"):
            exp.completed_at = datetime.now(timezone.utc)
    if payload.metrics:
        exp.metrics = payload.metrics
    if payload.output_dir:
        exp.output_dir = payload.output_dir

    await db.flush()
    await db.refresh(exp)
    return exp


# --- Model Checkpoints ---


@router.get("/projects/{project_id}/models", response_model=list[ModelCheckpointResponse])
async def list_models(
    project_id: UUID,
    registered_only: bool = False,
    checkpoint_type: str | None = Query(None, description="Filter by type: best|last|epoch_*"),
    experiment_id: UUID | None = Query(None, description="Filter by experiment"),
    db: AsyncSession = Depends(get_db),
):
    """List model checkpoints with rich experiment context.

    Returns checkpoints enriched with experiment_name, experiment_status, and dataset_name
    so the frontend can properly group and display them.
    """
    query = (
        select(ModelCheckpoint, Experiment, Dataset)
        .join(Experiment, ModelCheckpoint.experiment_id == Experiment.id)
        .outerjoin(Dataset, Experiment.dataset_id == Dataset.id)
        .where(Experiment.project_id == project_id)
    )
    if registered_only:
        query = query.where(ModelCheckpoint.is_registered == True)
    if checkpoint_type:
        query = query.where(ModelCheckpoint.checkpoint_type == checkpoint_type)
    if experiment_id:
        query = query.where(ModelCheckpoint.experiment_id == experiment_id)
    query = query.order_by(desc(ModelCheckpoint.created_at))
    result = await db.execute(query)
    rows = result.all()

    # Enrich with context fields
    enriched = []
    for ckpt, exp, ds in rows:
        resp = ModelCheckpointResponse.model_validate(ckpt)
        resp.experiment_name = exp.name if exp else None
        resp.experiment_status = exp.status if exp else None
        resp.dataset_name = ds.name if ds else None
        enriched.append(resp)
    return enriched


@router.post("/projects/{project_id}/models/discover")
async def discover_models(
    project_id: UUID,
    payload: DiscoverModelsRequest,
    db: AsyncSession = Depends(get_db),
):
    """Auto-discover model checkpoints from an output directory.

    Discovered checkpoints start as is_registered=False, lifecycle_stage='discovered'.
    They must be explicitly registered via the registry API.
    If no matching experiment exists, one is created with status='external' to
    distinguish from normal training runs.
    """
    import hashlib as _hashlib

    checkpoints_dir = Path(payload.output_dir)
    if not checkpoints_dir.exists():
        raise HTTPException(status_code=400, detail="Directory not found")

    found = []
    for ext in ("*.pt", "*.pth"):
        found.extend(checkpoints_dir.rglob(ext))

    if not found:
        return {"discovered": 0, "checkpoints": []}

    result = await db.execute(
        select(Experiment)
        .where(
            Experiment.project_id == project_id,
            Experiment.output_dir == payload.output_dir,
        )
        .limit(1)
    )
    experiment = result.scalar_one_or_none()

    if not experiment:
        # 标记为 external 而非 completed，方便区分正常训练产出
        experiment = Experiment(
            id=uuid4(),
            project_id=project_id,
            name=f"External: {checkpoints_dir.name}",
            output_dir=payload.output_dir,
            status="external",
        )
        db.add(experiment)
        await db.flush()

    discovered = []
    for ckpt_path in found:
        stem = ckpt_path.stem.lower()
        if "best" in stem:
            ckpt_type = "best"
        elif "last" in stem:
            ckpt_type = "last"
        else:
            ckpt_type = f"epoch_{stem}"

        # 去重：同一 file_path 不重复导入
        existing = await db.execute(
            select(ModelCheckpoint).where(ModelCheckpoint.file_path == str(ckpt_path))
        )
        if existing.scalar_one_or_none():
            continue

        # 计算校验和
        file_checksum = None
        try:
            sha256 = _hashlib.sha256()
            with open(ckpt_path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    sha256.update(chunk)
            file_checksum = sha256.hexdigest()
        except Exception:
            pass

        ckpt_name = f"{experiment.name}/{ckpt_type}"

        ckpt = ModelCheckpoint(
            id=uuid4(),
            experiment_id=experiment.id,
            checkpoint_type=ckpt_type,
            file_path=str(ckpt_path),
            # 修复: discovered ≠ registered
            is_registered=False,
            name=ckpt_name,
            lifecycle_stage="discovered",
            file_checksum=file_checksum,
        )
        db.add(ckpt)
        discovered.append({"id": str(ckpt.id), "path": str(ckpt_path), "type": ckpt_type, "name": ckpt_name})

    await db.flush()
    return {"discovered": len(discovered), "checkpoints": discovered}


@router.patch("/projects/{project_id}/models/{model_id}/register",
               deprecated=True)
async def register_model(
    project_id: UUID,
    model_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """[已废弃] 请使用 POST /projects/{project_id}/registry 注册模型到注册表。

    此端点仅保留向后兼容，不再改变 is_registered 标记。
    """
    ckpt = await db.get(ModelCheckpoint, model_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    return {
        "message": "Deprecated: use POST /projects/{project_id}/registry instead",
        "checkpoint_id": str(model_id),
    }


# --- Training Execution (Celery) ---


class TrainingRunRequest(BaseModel):
    """Request to start a training job."""

    config: dict  # Hydra config
    train_dataset_id: UUID
    test_dataset_id: UUID | None = None
    val_ratio: float = 0.15
    gpu_count: int = 1
    experiment_name: str | None = None


class InferenceRunRequest(BaseModel):
    """Request to run inference."""

    model_id: UUID
    dataset_id: UUID | None = None
    target: str = "dataset"  # "dataset" | "pool"


@router.post("/projects/{project_id}/training/run")
async def start_training(
    project_id: UUID,
    payload: TrainingRunRequest,
    db: AsyncSession = Depends(get_db),
):
    """Submit a training job to Celery worker."""
    from app.tasks.training_tasks import run_training

    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Verify datasets exist
    train_ds = await db.get(Dataset, payload.train_dataset_id)
    if not train_ds or train_ds.project_id != project_id:
        raise HTTPException(status_code=404, detail="Training dataset not found")

    if payload.test_dataset_id:
        test_ds = await db.get(Dataset, payload.test_dataset_id)
        if not test_ds or test_ds.project_id != project_id:
            raise HTTPException(status_code=404, detail="Test dataset not found")

    # Create experiment record
    exp_name = payload.experiment_name or f"train_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    experiment = Experiment(
        id=uuid4(),
        project_id=project_id,
        dataset_id=payload.train_dataset_id,
        test_dataset_id=payload.test_dataset_id,  # P0: 记录测试集
        name=exp_name,
        hydra_config=payload.config,
        status="queued",
    )
    db.add(experiment)
    await db.flush()

    # Dispatch Celery task
    task = run_training.delay(
        project_id=str(project_id),
        experiment_id=str(experiment.id),
        config=payload.config,
        train_dataset_id=str(payload.train_dataset_id),
        test_dataset_id=str(payload.test_dataset_id) if payload.test_dataset_id else None,
        val_ratio=payload.val_ratio,
        gpu_count=payload.gpu_count,
    )

    return {
        "task_id": task.id,
        "experiment_id": str(experiment.id),
        "experiment_name": exp_name,
        "status": "queued",
    }


@router.post("/projects/{project_id}/training/inference")
async def start_inference(
    project_id: UUID,
    payload: InferenceRunRequest,
    db: AsyncSession = Depends(get_db),
):
    """Submit an inference job to Celery worker."""
    from app.tasks.training_tasks import run_inference

    # Verify model exists
    ckpt = await db.get(ModelCheckpoint, payload.model_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Model checkpoint not found")

    task = run_inference.delay(
        project_id=str(project_id),
        model_id=str(payload.model_id),
        dataset_id=str(payload.dataset_id) if payload.dataset_id else None,
        target=payload.target,
    )

    return {
        "task_id": task.id,
        "status": "queued",
    }


@router.get("/projects/{project_id}/training/tasks/{task_id}/status")
async def get_task_status(project_id: UUID, task_id: str):
    """Query Celery task status."""
    from app.tasks.celery_app import celery_app as celery

    result = celery.AsyncResult(task_id)

    response = {
        "task_id": task_id,
        "state": result.state,
    }

    if result.state == "PROGRESS":
        response["meta"] = result.info
    elif result.state == "SUCCESS":
        response["result"] = result.result
    elif result.state == "FAILURE":
        response["error"] = str(result.result) if result.result else "Unknown error"

    return response


@router.post("/projects/{project_id}/training/tasks/{task_id}/cancel")
async def cancel_task(project_id: UUID, task_id: str):
    """Cancel a running training/inference task."""
    from app.tasks.celery_app import celery_app as celery
    import signal

    result = celery.AsyncResult(task_id)

    if result.state == "PROGRESS" and result.info and "pid" in result.info:
        # Kill the subprocess
        pid = result.info["pid"]
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except ProcessLookupError:
            pass

    result.revoke(terminate=True, signal="SIGTERM")

    return {"task_id": task_id, "status": "cancelled"}


# --- Dataset Snapshots (Version Management) API ---


@router.get(
    "/projects/{project_id}/datasets/{dataset_id}/snapshots",
    response_model=list[DatasetSnapshotResponse],
)
async def list_dataset_snapshots(
    project_id: UUID,
    dataset_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all snapshots for a dataset, ordered newest first.

    Each snapshot represents the state of the dataset at the time of a training run.
    """
    from app.models.dataset import DatasetSnapshot

    result = await db.execute(
        select(DatasetSnapshot)
        .where(DatasetSnapshot.dataset_id == dataset_id)
        .order_by(desc(DatasetSnapshot.created_at))
    )
    return result.scalars().all()


# --- Experiment Summary API ---


@router.get("/projects/{project_id}/experiments/summary")
async def get_experiments_summary(
    project_id: UUID,
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Return a summary of completed experiments with training metrics and
    test-set evaluation metrics (when predictions exist).

    Used by TrainPanel, EvalPanel and DecisionPanel to display a
    cross-experiment performance overview.
    """
    from app.models.prediction import Prediction

    # 1. Get completed experiments (most recent first)
    result = await db.execute(
        select(Experiment)
        .where(Experiment.project_id == project_id, Experiment.status == "completed")
        .order_by(desc(Experiment.created_at))
        .limit(limit)
    )
    experiments = result.scalars().all()

    if not experiments:
        return {"experiments": [], "latest": None, "previous": None}

    # 2. Gather label info (once)
    labels = (await db.execute(
        select(Label)
        .where(Label.project_id == project_id, Label.is_active == True)
        .order_by(Label.sort_order)
    )).scalars().all()
    label_id_to_name = {l.id: l.name for l in labels}
    label_names = [l.name for l in labels]

    # 3. Get test datasets for this project
    test_datasets = (await db.execute(
        select(Dataset)
        .where(Dataset.project_id == project_id, Dataset.dataset_type == "test")
    )).scalars().all()

    # Helper: compute eval metrics for a model on a dataset
    async def _eval_for_model(model_id: UUID, dataset_id: UUID) -> dict | None:
        ds_img_ids = [
            r[0] for r in (await db.execute(
                select(DatasetImage.image_id).where(DatasetImage.dataset_id == dataset_id)
            )).all()
        ]
        if not ds_img_ids:
            return None

        try:
            preds = (await db.execute(
                select(Prediction).where(
                    Prediction.model_id == model_id,
                    Prediction.image_id.in_(ds_img_ids),
                )
            )).scalars().all()
        except Exception:
            return None

        if not preds:
            return None

        pred_map = {p.image_id: p for p in preds}

        # Ground truth
        gt_map: dict[UUID, str] = {}
        for img_id in ds_img_ids:
            ann = (await db.execute(
                select(Annotation)
                .where(Annotation.image_id == img_id, Annotation.is_ignored == False)
                .order_by(desc(Annotation.version))
                .limit(1)
            )).scalar_one_or_none()
            if ann and ann.label_id:
                gt_map[img_id] = label_id_to_name.get(ann.label_id, "unknown")

        y_true, y_pred = [], []
        for img_id in ds_img_ids:
            pred = pred_map.get(img_id)
            gt = gt_map.get(img_id)
            if pred and gt:
                y_true.append(gt)
                y_pred.append(pred.predicted_label or "unknown")

        if not y_true:
            return None

        # Compute metrics
        label_to_idx = {name: i for i, name in enumerate(label_names)}
        n = len(label_names)
        cm = [[0] * n for _ in range(n)]
        for t, p in zip(y_true, y_pred):
            ti, pi = label_to_idx.get(t), label_to_idx.get(p)
            if ti is not None and pi is not None:
                cm[ti][pi] += 1

        total_correct = sum(cm[i][i] for i in range(n))
        total_samples = len(y_true)
        accuracy = total_correct / total_samples if total_samples else 0

        per_class = []
        for i, lname in enumerate(label_names):
            tp = cm[i][i]
            fp = sum(cm[j][i] for j in range(n)) - tp
            fn = sum(cm[i][j] for j in range(n)) - tp
            prec = tp / (tp + fp) if (tp + fp) > 0 else 0
            rec = tp / (tp + fn) if (tp + fn) > 0 else 0
            f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0
            per_class.append({"label": lname, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)})

        valid = [c for c in per_class if any(cm[label_to_idx[c["label"]]][j] for j in range(n))]
        nv = len(valid) or 1
        return {
            "accuracy": round(accuracy, 4),
            "precision_macro": round(sum(c["precision"] for c in valid) / nv, 4),
            "recall_macro": round(sum(c["recall"] for c in valid) / nv, 4),
            "f1_macro": round(sum(c["f1"] for c in valid) / nv, 4),
            "total_samples": total_samples,
            "per_class": per_class,
        }

    # 4. Build summary for each experiment
    summaries = []
    for exp in experiments:
        # Training metrics from experiment.metrics (saved by trainer)
        train_metrics = None
        if exp.metrics:
            best = exp.metrics.get("best_epoch", {})
            final = exp.metrics.get("final_epoch", {})
            src = best if best else final
            if src:
                train_metrics = {
                    "val_accuracy": src.get("val_accuracy"),
                    "val_f1": src.get("val_f1"),
                    "val_loss": src.get("val_loss"),
                    "train_accuracy": src.get("train_accuracy"),
                    "train_f1": src.get("train_f1"),
                    "total_epochs": exp.metrics.get("total_epochs"),
                }

        # Get model backbone from hydra config
        backbone = "unknown"
        if exp.hydra_config:
            backbone = exp.hydra_config.get("model", {}).get("backbone", "unknown")

        # Find best checkpoint for this experiment (prefer best, then last)
        ckpt_result = await db.execute(
            select(ModelCheckpoint)
            .where(ModelCheckpoint.experiment_id == exp.id)
            .order_by(
                # Prefer "best" type, then "last", then others
                desc(ModelCheckpoint.checkpoint_type == "best"),
                desc(ModelCheckpoint.checkpoint_type == "last"),
                desc(ModelCheckpoint.created_at),
            )
            .limit(1)
        )
        ckpt = ckpt_result.scalar_one_or_none()

        # Test-set eval if we have a checkpoint + test dataset
        test_eval = None
        if ckpt and test_datasets:
            for tds in test_datasets:
                result = await _eval_for_model(ckpt.id, tds.id)
                if result:
                    test_eval = result
                    test_eval["dataset_id"] = str(tds.id)
                    test_eval["dataset_name"] = tds.name
                    break

        # ── P0: 获取数据集名称（溯源展示） ──
        train_ds_name = None
        test_ds_name = None
        if exp.dataset_id:
            train_ds = await db.get(Dataset, exp.dataset_id)
            if train_ds:
                train_ds_name = train_ds.name
        test_ds_id = getattr(exp, "test_dataset_id", None)
        if test_ds_id:
            test_ds_obj = await db.get(Dataset, test_ds_id)
            if test_ds_obj:
                test_ds_name = test_ds_obj.name

        summaries.append({
            "experiment_id": str(exp.id),
            "name": exp.name,
            "status": exp.status,
            "backbone": backbone,
            "created_at": exp.created_at.isoformat() if exp.created_at else None,
            "completed_at": exp.completed_at.isoformat() if exp.completed_at else None,
            "train_metrics": train_metrics,
            "test_eval": test_eval,
            "checkpoint_id": str(ckpt.id) if ckpt else None,
            # P0: 溯源信息
            "dataset_id": str(exp.dataset_id) if exp.dataset_id else None,
            "dataset_name": train_ds_name,
            "test_dataset_id": str(test_ds_id) if test_ds_id else None,
            "test_dataset_name": test_ds_name,
            "train_snapshot_id": str(exp.train_snapshot_id) if getattr(exp, "train_snapshot_id", None) else None,
            "split_seed": getattr(exp, "split_seed", None),
        })

    latest = summaries[0] if summaries else None
    previous = summaries[1] if len(summaries) > 1 else None

    return {
        "experiments": summaries,
        "latest": latest,
        "previous": previous,
    }


# --- Predictions API ---


@router.get("/projects/{project_id}/predictions")
async def list_predictions(
    project_id: UUID,
    image_id: UUID | None = None,
    model_id: UUID | None = None,
    dataset_id: UUID | None = None,
    min_uncertainty: float | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Query predictions with filters."""
    from app.models.prediction import Prediction

    # Gracefully handle missing predictions table (migrations not yet run)
    try:
        query = (
            select(Prediction)
            .join(ModelCheckpoint, Prediction.model_id == ModelCheckpoint.id)
            .join(Experiment, ModelCheckpoint.experiment_id == Experiment.id)
            .where(Experiment.project_id == project_id)
        )

        if image_id:
            query = query.where(Prediction.image_id == image_id)
        if model_id:
            query = query.where(Prediction.model_id == model_id)
        if min_uncertainty is not None:
            query = query.where(Prediction.uncertainty_entropy >= min_uncertainty)

        # Count
        count_query = select(func.count()).select_from(query.subquery())
        total = await db.scalar(count_query) or 0

        # Paginate
        query = query.order_by(desc(Prediction.confidence)).offset((page - 1) * page_size).limit(page_size)
        result = await db.execute(query)
        predictions = result.scalars().all()
    except Exception:
        await db.rollback()
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    return {
        "items": [
            {
                "id": str(p.id),
                "image_id": str(p.image_id),
                "model_id": str(p.model_id),
                "predicted_label": p.predicted_label,
                "confidence": p.confidence,
                "probabilities": p.probabilities,
                "uncertainty_entropy": p.uncertainty_entropy,
                "uncertainty_margin": p.uncertainty_margin,
                "uncertainty_least_conf": p.uncertainty_least_conf,
            }
            for p in predictions
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# --- Evaluation Metrics ---


@router.get("/projects/{project_id}/evaluation/metrics")
async def get_evaluation_metrics(
    project_id: UUID,
    model_id: UUID = Query(...),
    dataset_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """Compute classification metrics by comparing predictions to annotations.

    Returns accuracy, precision, recall, F1 (macro + per-class),
    and a confusion matrix.
    """
    from app.models.prediction import Prediction

    # Get all images in the dataset
    ds_images = (await db.execute(
        select(DatasetImage.image_id).where(DatasetImage.dataset_id == dataset_id)
    )).all()
    ds_image_ids = [r[0] for r in ds_images]

    if not ds_image_ids:
        raise HTTPException(status_code=400, detail="Dataset has no images")

    # Get predictions for this model on these images
    preds = (await db.execute(
        select(Prediction).where(
            Prediction.model_id == model_id,
            Prediction.image_id.in_(ds_image_ids),
        )
    )).scalars().all()
    pred_map = {p.image_id: p for p in preds}

    if not preds:
        raise HTTPException(status_code=400, detail="No predictions found for this model on this dataset")

    # Get ground truth annotations
    # Fetch the latest annotation per image
    gt_map: dict[UUID, str] = {}
    for img_id in ds_image_ids:
        ann = (await db.execute(
            select(Annotation)
            .where(Annotation.image_id == img_id, Annotation.is_ignored == False)
            .order_by(desc(Annotation.version))
            .limit(1)
        )).scalar_one_or_none()
        if ann and ann.label_id:
            gt_map[img_id] = ann.label_id

    # Get label names
    labels = (await db.execute(
        select(Label).where(Label.project_id == project_id, Label.is_active == True)
        .order_by(Label.sort_order)
    )).scalars().all()
    label_id_to_name = {l.id: l.name for l in labels}
    label_names = [l.name for l in labels]

    # Build paired lists (y_true, y_pred)
    y_true: list[str] = []
    y_pred: list[str] = []
    for img_id in ds_image_ids:
        pred = pred_map.get(img_id)
        gt_label_id = gt_map.get(img_id)
        if pred and gt_label_id:
            gt_name = label_id_to_name.get(gt_label_id, "unknown")
            pred_name = pred.predicted_label or "unknown"
            y_true.append(gt_name)
            y_pred.append(pred_name)

    if not y_true:
        raise HTTPException(
            status_code=400,
            detail="No matching prediction-annotation pairs found",
        )

    total_samples = len(y_true)

    # Compute confusion matrix
    all_labels = label_names  # use project label order
    label_to_idx = {name: i for i, name in enumerate(all_labels)}
    n_labels = len(all_labels)
    cm = [[0] * n_labels for _ in range(n_labels)]

    for true_label, pred_label in zip(y_true, y_pred):
        ti = label_to_idx.get(true_label)
        pi = label_to_idx.get(pred_label)
        if ti is not None and pi is not None:
            cm[ti][pi] += 1

    # Compute per-class metrics from confusion matrix
    per_class = []
    total_correct = 0
    for i, label_name in enumerate(all_labels):
        tp = cm[i][i]
        total_correct += tp
        fp = sum(cm[j][i] for j in range(n_labels)) - tp
        fn = sum(cm[i][j] for j in range(n_labels)) - tp
        support = sum(cm[i][j] for j in range(n_labels))

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

        per_class.append({
            "label": label_name,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        })

    accuracy = total_correct / total_samples if total_samples > 0 else 0.0

    # Macro averages
    valid_classes = [c for c in per_class if c["support"] > 0]
    n_valid = len(valid_classes) or 1
    precision_macro = sum(c["precision"] for c in valid_classes) / n_valid
    recall_macro = sum(c["recall"] for c in valid_classes) / n_valid
    f1_macro = sum(c["f1"] for c in valid_classes) / n_valid

    return {
        "accuracy": round(accuracy, 4),
        "precision_macro": round(precision_macro, 4),
        "recall_macro": round(recall_macro, 4),
        "f1_macro": round(f1_macro, 4),
        "per_class": per_class,
        "confusion_matrix": {
            "labels": all_labels,
            "matrix": cm,
        },
        "total_samples": total_samples,
    }


# --- Evaluation Runs (persistent, auto/manual) ---


class EvaluationRunCreate(BaseModel):
    checkpoint_id: UUID
    dataset_id: UUID


@router.get("/projects/{project_id}/evaluations")
async def list_evaluations(
    project_id: UUID,
    experiment_id: UUID | None = Query(None),
    checkpoint_id: UUID | None = Query(None),
    status: str | None = Query(None),
    dataset_type: str | None = Query(None),
    checkpoint_type: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """List all evaluation runs for a project, with optional filters.

    Returns enriched records with experiment_name, checkpoint_name,
    checkpoint_type, and dataset_name for frontend display.
    """
    query = (
        select(
            EvaluationRun,
            Experiment.name.label("experiment_name"),
            ModelCheckpoint.name.label("checkpoint_name"),
            ModelCheckpoint.checkpoint_type.label("checkpoint_type"),
            Dataset.name.label("dataset_name"),
            DatasetSnapshot.version_tag.label("snapshot_version_tag"),
        )
        .join(Experiment, EvaluationRun.experiment_id == Experiment.id)
        .join(ModelCheckpoint, EvaluationRun.checkpoint_id == ModelCheckpoint.id)
        .join(Dataset, EvaluationRun.dataset_id == Dataset.id)
        .outerjoin(DatasetSnapshot, EvaluationRun.dataset_snapshot_id == DatasetSnapshot.id)
        .where(EvaluationRun.project_id == project_id)
    )

    if experiment_id:
        query = query.where(EvaluationRun.experiment_id == experiment_id)
    if checkpoint_id:
        query = query.where(EvaluationRun.checkpoint_id == checkpoint_id)
    if status:
        query = query.where(EvaluationRun.status == status)
    if dataset_type:
        query = query.where(EvaluationRun.dataset_type == dataset_type)
    if checkpoint_type:
        query = query.where(ModelCheckpoint.checkpoint_type == checkpoint_type)

    query = query.order_by(desc(EvaluationRun.created_at))
    result = await db.execute(query)
    rows = result.all()

    return [
        {
            "id": str(er.id),
            "project_id": str(er.project_id),
            "experiment_id": str(er.experiment_id),
            "checkpoint_id": str(er.checkpoint_id),
            "dataset_id": str(er.dataset_id),
            "dataset_type": er.dataset_type,
            "dataset_version": er.dataset_version,
            "dataset_snapshot_id": str(er.dataset_snapshot_id) if er.dataset_snapshot_id else None,
            "dataset_snapshot_version_tag": snap_vtag,
            "status": er.status,
            "error_message": er.error_message,
            "task_id": er.task_id,
            "metrics": er.metrics,
            "triggered_by": er.triggered_by,
            "experiment_name": exp_name,
            "checkpoint_name": ckpt_name,
            "checkpoint_type": ckpt_type,
            "dataset_name": ds_name,
            "created_at": er.created_at.isoformat() if er.created_at else None,
            "updated_at": er.updated_at.isoformat() if er.updated_at else None,
        }
        for er, exp_name, ckpt_name, ckpt_type, ds_name, snap_vtag in rows
    ]


@router.post("/projects/{project_id}/evaluations", status_code=201)
async def create_evaluation(
    project_id: UUID,
    body: EvaluationRunCreate,
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger an evaluation run (inference + metrics) for a checkpoint on a dataset."""
    from app.tasks.training_tasks import run_auto_eval

    # Validate checkpoint exists and belongs to this project
    ckpt = await db.get(ModelCheckpoint, body.checkpoint_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Checkpoint not found")

    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint does not belong to this project")

    # Validate dataset and auto-detect type
    ds = await db.get(Dataset, body.dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")

    eval_run = EvaluationRun(
        id=uuid4(),
        project_id=project_id,
        experiment_id=exp.id,
        checkpoint_id=body.checkpoint_id,
        dataset_id=body.dataset_id,
        dataset_type=ds.dataset_type,  # 自动从 Dataset 读取，无需前端传递
        dataset_version=ds.version,
        status="pending",
        triggered_by="manual",
    )
    db.add(eval_run)
    await db.commit()
    await db.refresh(eval_run)

    # Dispatch Celery task
    task = run_auto_eval.delay(
        str(project_id),
        str(body.checkpoint_id),
        str(body.dataset_id),
        str(eval_run.id),
    )

    return {
        "id": str(eval_run.id),
        "status": eval_run.status,
        "task_id": task.id,
        "triggered_by": eval_run.triggered_by,
    }


@router.delete("/projects/{project_id}/evaluations/{evaluation_id}")
async def delete_evaluation(
    project_id: UUID,
    evaluation_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete an evaluation run record."""
    eval_run = await db.get(EvaluationRun, evaluation_id)
    if not eval_run or eval_run.project_id != project_id:
        raise HTTPException(status_code=404, detail="Evaluation run not found")

    await db.delete(eval_run)
    await db.commit()
    return {"deleted": True}


@router.post("/projects/{project_id}/evaluations/{evaluation_id}/retry")
async def retry_evaluation(
    project_id: UUID,
    evaluation_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Retry a failed evaluation run — resets status to pending and re-dispatches task."""
    from app.tasks.training_tasks import run_auto_eval

    eval_run = await db.get(EvaluationRun, evaluation_id)
    if not eval_run or eval_run.project_id != project_id:
        raise HTTPException(status_code=404, detail="Evaluation run not found")

    if eval_run.status not in ("failed",):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot retry evaluation in '{eval_run.status}' state (only 'failed' allowed)",
        )

    eval_run.status = "pending"
    eval_run.error_message = None
    eval_run.task_id = None
    await db.commit()

    task = run_auto_eval.delay(
        str(project_id),
        str(eval_run.checkpoint_id),
        str(eval_run.dataset_id),
        str(eval_run.id),
    )

    return {
        "id": str(eval_run.id),
        "status": "pending",
        "task_id": task.id,
    }
