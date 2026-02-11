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
from app.models.dataset import Dataset, DatasetImage
from app.models.experiment import Experiment, ModelCheckpoint
from app.models.image import Image
from app.models.project import Label, Project
from app.schemas.training import (
    DatasetCreate,
    DatasetResponse,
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
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(ModelCheckpoint)
        .join(Experiment, ModelCheckpoint.experiment_id == Experiment.id)
        .where(Experiment.project_id == project_id)
    )
    if registered_only:
        query = query.where(ModelCheckpoint.is_registered == True)
    query = query.order_by(desc(ModelCheckpoint.created_at))
    result = await db.execute(query)
    return result.scalars().all()


@router.post("/projects/{project_id}/models/discover")
async def discover_models(
    project_id: UUID,
    payload: DiscoverModelsRequest,
    db: AsyncSession = Depends(get_db),
):
    """Auto-discover model checkpoints from an output directory."""
    checkpoints_dir = Path(payload.output_dir)
    if not checkpoints_dir.exists():
        raise HTTPException(status_code=400, detail="Directory not found")

    found = []
    for ext in ("*.pt", "*.pth"):
        found.extend(checkpoints_dir.rglob(ext))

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
        experiment = Experiment(
            id=uuid4(),
            project_id=project_id,
            name=f"Discovered from {checkpoints_dir.name}",
            output_dir=payload.output_dir,
            status="completed",
        )
        db.add(experiment)
        await db.flush()

    registered = []
    for ckpt_path in found:
        name = ckpt_path.stem.lower()
        if "best" in name:
            ckpt_type = "best"
        elif "last" in name:
            ckpt_type = "last"
        else:
            ckpt_type = f"epoch_{name}"

        existing = await db.execute(
            select(ModelCheckpoint).where(ModelCheckpoint.file_path == str(ckpt_path))
        )
        if existing.scalar_one_or_none():
            continue

        ckpt = ModelCheckpoint(
            id=uuid4(),
            experiment_id=experiment.id,
            checkpoint_type=ckpt_type,
            file_path=str(ckpt_path),
            is_registered=True,
        )
        db.add(ckpt)
        registered.append({"path": str(ckpt_path), "type": ckpt_type})

    await db.flush()
    return {"discovered": len(registered), "checkpoints": registered}


@router.patch("/projects/{project_id}/models/{model_id}/register")
async def register_model(
    project_id: UUID,
    model_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    ckpt = await db.get(ModelCheckpoint, model_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    ckpt.is_registered = True
    await db.flush()
    return {"message": "Model registered"}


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


@router.get("/projects/{project_id}/datasets/{dataset_id}/snapshots")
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
    snapshots = result.scalars().all()
    return [
        {
            "id": str(s.id),
            "version_tag": s.version_tag,
            "al_iteration": s.al_iteration,
            "total_images": s.total_images,
            "labeled_images": s.labeled_images,
            "class_distribution": s.class_distribution,
            "experiment_id": str(s.experiment_id) if s.experiment_id else None,
            "manifest_path": s.manifest_path,
            "notes": s.notes,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in snapshots
    ]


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

        # Find best checkpoint for this experiment
        ckpt_result = await db.execute(
            select(ModelCheckpoint)
            .where(ModelCheckpoint.experiment_id == exp.id, ModelCheckpoint.is_registered == True)
            .order_by(
                # Prefer "best" type, then "last"
                desc(ModelCheckpoint.checkpoint_type == "best"),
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
