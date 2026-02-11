"""Celery tasks for training and inference."""

from __future__ import annotations

import json
import logging
import math
import os
import signal
import subprocess
import sys
from pathlib import Path
from uuid import UUID

from app.tasks.celery_app import celery_app
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Trainer root (relative to project root)
TRAINER_DIR = Path(__file__).resolve().parents[3] / "trainer"


def _get_sync_session():
    """Get a synchronous DB session for Celery tasks."""
    from sqlalchemy.orm import Session
    from app.database import sync_engine

    return Session(bind=sync_engine)


def _export_jsonl_manifest(
    session,
    project_id: str,
    train_dataset_id: str,
    test_dataset_id: str | None,
    val_ratio: float = 0.15,
    output_dir: str = "",
) -> tuple[str, str]:
    """Export JSONL manifest + label_map.json for training.

    Returns (manifest_path, label_map_path).
    """
    from app.models.image import Image
    from app.models.dataset import Dataset, DatasetImage
    from app.models.annotation import Annotation
    from app.models.project import Label
    from sqlalchemy import select
    import random

    # Get labels for mapping
    labels = session.execute(
        select(Label)
        .where(Label.project_id == UUID(project_id), Label.is_active == True)
        .order_by(Label.sort_order)
    ).scalars().all()
    label_map = {str(l.id): {"name": l.name, "index": i} for i, l in enumerate(labels)}
    label_name_to_idx = {l.name: i for i, l in enumerate(labels)}

    os.makedirs(output_dir, exist_ok=True)

    # Export label map
    label_map_path = os.path.join(output_dir, "label_map.json")
    with open(label_map_path, "w") as f:
        json.dump(label_name_to_idx, f, ensure_ascii=False, indent=2)

    # Get train dataset images with annotations
    train_image_ids = [
        r[0] for r in session.execute(
            select(DatasetImage.image_id)
            .where(DatasetImage.dataset_id == UUID(train_dataset_id))
        ).all()
    ]

    # Split train into train/val
    random.shuffle(train_image_ids)
    val_count = max(1, int(len(train_image_ids) * val_ratio))
    val_ids = set(str(uid) for uid in train_image_ids[:val_count])
    train_ids = set(str(uid) for uid in train_image_ids[val_count:])

    # Get test dataset images
    test_ids = set()
    if test_dataset_id:
        test_ids = set(
            str(r[0]) for r in session.execute(
                select(DatasetImage.image_id)
                .where(DatasetImage.dataset_id == UUID(test_dataset_id))
            ).all()
        )

    all_ids = train_ids | val_ids | test_ids

    # Get images + annotations
    manifest_path = os.path.join(output_dir, "manifest.jsonl")
    with open(manifest_path, "w") as f:
        for img_id_str in all_ids:
            img = session.get(Image, UUID(img_id_str))
            if not img:
                continue

            # Get latest annotation
            ann = session.execute(
                select(Annotation)
                .where(Annotation.image_id == UUID(img_id_str))
                .order_by(Annotation.version.desc())
            ).scalars().first()

            if not ann or ann.is_ignored:
                continue

            # Determine label
            label_name = None
            label_idx = -1
            if ann.label_id and str(ann.label_id) in label_map:
                info = label_map[str(ann.label_id)]
                label_name = info["name"]
                label_idx = info["index"]

            # Determine split
            if img_id_str in test_ids:
                split = "test"
            elif img_id_str in val_ids:
                split = "val"
            else:
                split = "train"

            record = {
                "image_path": img.original_path,
                "image_id": img_id_str,
                "label": label_name,
                "label_id": label_idx,
                "split": split,
            }

            # Multilabel support
            if ann.label_values:
                record["label_values"] = {
                    label_map.get(lid, {}).get("name", lid): val
                    for lid, val in ann.label_values.items()
                }

            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return manifest_path, label_map_path


def _create_dataset_snapshot(
    session,
    train_dataset_id: str,
    experiment_id: str,
    manifest_path: str,
):
    """Create an immutable snapshot of the training dataset for reproducibility.

    Records: image count, labeled count, class distribution, manifest path.
    """
    from uuid import uuid4
    from sqlalchemy import select as sa_select, func as sa_func
    from app.models.dataset import Dataset, DatasetImage, DatasetSnapshot
    from app.models.annotation import Annotation
    from app.models.active_learning import ALIteration

    try:
        dataset = session.get(Dataset, UUID(train_dataset_id))
        if not dataset:
            logger.warning("Cannot create snapshot: dataset %s not found", train_dataset_id)
            return

        # Count images and labeled images
        img_ids = [
            r[0] for r in session.execute(
                sa_select(DatasetImage.image_id)
                .where(DatasetImage.dataset_id == UUID(train_dataset_id))
            ).all()
        ]
        total_images = len(img_ids)

        labeled_count = 0
        class_counts: dict[str, int] = {}
        for img_id in img_ids:
            ann = session.execute(
                sa_select(Annotation)
                .where(Annotation.image_id == img_id, Annotation.is_ignored == False)
                .order_by(Annotation.version.desc())
            ).scalars().first()
            if ann and ann.label_id:
                labeled_count += 1
                # Get label name for distribution
                from app.models.project import Label
                label = session.get(Label, ann.label_id)
                lname = label.name if label else str(ann.label_id)
                class_counts[lname] = class_counts.get(lname, 0) + 1

        # Determine version tag
        existing_snapshots = session.execute(
            sa_select(sa_func.count(DatasetSnapshot.id))
            .where(DatasetSnapshot.dataset_id == UUID(train_dataset_id))
        ).scalar() or 0
        version_num = existing_snapshots + 1

        # AL iteration
        al_iter = 0
        try:
            latest_iter = session.execute(
                sa_select(ALIteration.iteration_number)
                .where(ALIteration.session_id.isnot(None))
                .order_by(ALIteration.created_at.desc())
            ).scalars().first()
            if latest_iter:
                al_iter = latest_iter
        except Exception:
            pass

        snapshot = DatasetSnapshot(
            id=uuid4(),
            dataset_id=UUID(train_dataset_id),
            experiment_id=UUID(experiment_id),
            version_tag=f"v{version_num}",
            al_iteration=al_iter,
            total_images=total_images,
            labeled_images=labeled_count,
            class_distribution=class_counts if class_counts else None,
            manifest_path=manifest_path,
            notes=f"Auto-snapshot before experiment {experiment_id[:8]}",
        )
        session.add(snapshot)
        session.commit()

        logger.info(
            "Dataset snapshot created: %s (v%d, %d images, %d labeled)",
            train_dataset_id, version_num, total_images, labeled_count,
        )
    except Exception as e:
        logger.warning("Failed to create dataset snapshot: %s", e)
        session.rollback()


@celery_app.task(bind=True, name="gcf.train")
def run_training(
    self,
    project_id: str,
    experiment_id: str,
    config: dict,
    train_dataset_id: str,
    test_dataset_id: str | None = None,
    val_ratio: float = 0.15,
    gpu_count: int = 1,
):
    """Run a training job as a subprocess.

    Updates experiment status in DB. Streams logs to Redis.
    """
    from app.models.experiment import Experiment
    from datetime import datetime, timezone

    session = _get_sync_session()

    try:
        # Update experiment status
        exp = session.get(Experiment, UUID(experiment_id))
        if not exp:
            raise ValueError(f"Experiment {experiment_id} not found")
        exp.status = "running"
        exp.started_at = datetime.now(timezone.utc)
        session.commit()

        self.update_state(state="PROGRESS", meta={"stage": "exporting_data", "progress": 0})

        # Export manifest (use absolute path so subprocess can find it)
        output_dir = os.path.abspath(os.path.join(settings.DATA_DIR, project_id, "experiments", experiment_id))
        os.makedirs(output_dir, exist_ok=True)

        manifest_path, label_map_path = _export_jsonl_manifest(
            session, project_id, train_dataset_id, test_dataset_id, val_ratio, output_dir,
        )

        # ── Create dataset snapshot (version management) ──
        _create_dataset_snapshot(
            session, train_dataset_id, experiment_id, manifest_path,
        )

        # Build complete Hydra config by merging user-provided config with defaults
        import yaml
        from app.models.project import Label, Project
        from sqlalchemy import select as sa_select

        project = session.get(Project, UUID(project_id))
        project_name = project.name if project else "gcf"
        task_type = project.task_type if project else "multiclass"

        label_count = session.execute(
            sa_select(Label).where(
                Label.project_id == UUID(project_id), Label.is_active == True
            )
        ).scalars().all()
        num_classes = len(label_count) if label_count else 2

        # Extract user overrides
        user_model = config.get("model", {})
        user_optim = config.get("optimizer", {})
        user_trainer = config.get("trainer", {})

        backbone = user_model.get("backbone", "mobilenet_v3_large")
        training_output = os.path.join(output_dir, "output")

        full_config = {
            "project": {
                "name": project_name,
                "output_dir": training_output,
                "seed": 42,
            },
            "model": {
                "backbone": backbone,
                "pretrained": user_model.get("pretrained", True),
                "freeze_backbone": user_model.get("freeze_backbone", False),
                "head": user_model.get("head", {
                    "type": "custom",
                    "hidden_dims": [512, 256],
                    "dropout": 0.3,
                    "batch_norm": True,
                }),
            },
            "optimizer": {
                "name": user_optim.get("name", "adamw"),
                "lr": user_optim.get("lr", 0.001),
                "weight_decay": user_optim.get("weight_decay", 0.01),
                "discriminative_lr": user_optim.get("discriminative_lr", {
                    "enabled": True,
                    "backbone_lr_factor": 0.1,
                }),
            },
            "scheduler": config.get("scheduler", {
                "name": "cosine_annealing",
                "T_max": user_trainer.get("epochs", 100),
                "eta_min": 1e-6,
            }),
            "trainer": {
                "epochs": user_trainer.get("epochs", 100),
                "batch_size": user_trainer.get("batch_size", 32),
                "num_workers": user_trainer.get("num_workers", 4),
                "device": user_trainer.get("device", "auto"),
                "mixed_precision": user_trainer.get("mixed_precision", True),
                "gradient_clip": user_trainer.get("gradient_clip", None),
                "early_stopping": user_trainer.get("early_stopping", {
                    "enabled": True,
                    "patience": 15,
                    "monitor": "val_f1",
                    "mode": "max",
                }),
                "checkpointing": user_trainer.get("checkpointing", {
                    "save_best": True,
                    "save_last": True,
                    "save_every_n_epochs": None,
                    "monitor": "val_f1",
                    "mode": "max",
                }),
            },
            "dataset": {
                "data_file": manifest_path,
                "label_map": label_map_path,
                "image_root": "",
                "num_classes": num_classes,
                "task_type": task_type,
                "class_weights": "auto",
            },
            "augmentation": config.get("augmentation", {
                "train": [
                    {"name": "RandomResizedCrop", "params": {"size": 224, "scale": [0.8, 1.0]}},
                    {"name": "RandomHorizontalFlip", "params": {"p": 0.5}},
                    {"name": "ColorJitter", "params": {"brightness": 0.2, "contrast": 0.2, "saturation": 0.1, "hue": 0.05}},
                    {"name": "ToTensor", "params": {}},
                    {"name": "Normalize", "params": {"mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225]}},
                ],
                "val": [
                    {"name": "Resize", "params": {"size": 256}},
                    {"name": "CenterCrop", "params": {"size": 224}},
                    {"name": "ToTensor", "params": {}},
                    {"name": "Normalize", "params": {"mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225]}},
                ],
            }),
        }

        config_path = os.path.join(output_dir, "config.yaml")
        with open(config_path, "w") as f:
            yaml.dump(full_config, f, default_flow_style=False, allow_unicode=True)

        self.update_state(state="PROGRESS", meta={"stage": "training", "progress": 5})

        # Build command
        train_script = str(TRAINER_DIR / "train.py")
        if gpu_count > 1:
            cmd = [
                sys.executable, "-m", "torch.distributed.run",
                f"--nproc_per_node={gpu_count}",
                train_script,
                f"--config-path={output_dir}",
                "--config-name=config",
            ]
        else:
            cmd = [
                sys.executable, train_script,
                f"--config-path={output_dir}",
                "--config-name=config",
            ]

        logger.info("Starting training: %s", " ".join(cmd))

        # Run subprocess
        log_path = os.path.join(output_dir, "training.log")
        with open(log_path, "w") as log_file:
            proc = subprocess.Popen(
                cmd,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                cwd=str(TRAINER_DIR),
                preexec_fn=os.setsid,
            )

            # Store PID for cancellation
            self.update_state(
                state="PROGRESS",
                meta={"stage": "training", "pid": proc.pid, "log_path": log_path, "progress": 10},
            )

            # Wait for completion
            returncode = proc.wait()

        if returncode != 0:
            exp.status = "failed"
            exp.completed_at = datetime.now(timezone.utc)
            session.commit()

            with open(log_path, "r") as f:
                tail = f.read()[-2000:]  # Last 2000 chars
            return {"status": "failed", "returncode": returncode, "log_tail": tail}

        # Success
        exp.status = "completed"
        exp.completed_at = datetime.now(timezone.utc)
        exp.output_dir = os.path.join(output_dir, "output")

        # Try to read metrics from output
        metrics_path = os.path.join(output_dir, "output", "metrics.json")
        if os.path.exists(metrics_path):
            with open(metrics_path) as f:
                exp.metrics = json.load(f)

        # Auto-register discovered checkpoints
        from app.models.experiment import ModelCheckpoint
        from uuid import uuid4 as _uuid4
        from pathlib import Path as _Path

        ckpt_dir = _Path(exp.output_dir)
        registered_ckpts = []
        if ckpt_dir.exists():
            for ext in ("*.pt", "*.pth"):
                for ckpt_path in ckpt_dir.rglob(ext):
                    name = ckpt_path.stem.lower()
                    if "best" in name:
                        ckpt_type = "best"
                    elif "last" in name:
                        ckpt_type = "last"
                    else:
                        ckpt_type = f"epoch_{name}"

                    ckpt = ModelCheckpoint(
                        id=_uuid4(),
                        experiment_id=exp.id,
                        checkpoint_type=ckpt_type,
                        file_path=str(ckpt_path),
                        is_registered=True,
                    )
                    session.add(ckpt)
                    registered_ckpts.append({"path": str(ckpt_path), "type": ckpt_type})
                    logger.info("Registered checkpoint: %s (%s)", ckpt_path.name, ckpt_type)

        session.commit()

        return {
            "status": "completed",
            "output_dir": exp.output_dir,
            "metrics": exp.metrics,
            "checkpoints": registered_ckpts,
        }

    except Exception as e:
        logger.exception("Training task failed")
        try:
            exp = session.get(Experiment, UUID(experiment_id))
            if exp:
                exp.status = "failed"
                session.commit()
        except Exception:
            pass
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="gcf.inference")
def run_inference(
    self,
    project_id: str,
    model_id: str,
    dataset_id: str | None = None,
    target: str = "dataset",  # "dataset" | "pool"
    iteration_id: str | None = None,
):
    """Run batch inference on a dataset or unlabeled pool.

    Loads model directly in-process (no subprocess needed).
    Writes results to predictions table.
    """
    import torch
    import numpy as np
    from PIL import Image as PILImage
    from torchvision import transforms
    from app.models.experiment import ModelCheckpoint, Experiment
    from app.models.image import Image
    from app.models.dataset import DatasetImage
    from app.models.prediction import Prediction
    from app.models.project import Label
    from sqlalchemy import select, delete

    session = _get_sync_session()

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "loading_model", "progress": 0, "message": "加载模型..."
        })

        checkpoint = session.get(ModelCheckpoint, UUID(model_id))
        if not checkpoint:
            raise ValueError(f"Model checkpoint {model_id} not found")

        experiment = session.get(Experiment, checkpoint.experiment_id)
        hydra_config = experiment.hydra_config if experiment else {}

        # Determine model params from experiment config
        backbone = hydra_config.get("model", {}).get("backbone", "mobilenet_v3_large")
        task_type = hydra_config.get("dataset", {}).get("task_type", "multiclass")
        head_config = hydra_config.get("model", {}).get("head", None)

        # Get labels
        labels = session.execute(
            select(Label)
            .where(Label.project_id == UUID(project_id), Label.is_active == True)
            .order_by(Label.sort_order)
        ).scalars().all()
        num_classes = len(labels) if labels else hydra_config.get("dataset", {}).get("num_classes", 2)
        idx_to_label = {i: l for i, l in enumerate(labels)}

        # Load model
        # Add trainer dir to path for imports
        trainer_dir = str(TRAINER_DIR)
        if trainer_dir not in sys.path:
            sys.path.insert(0, trainer_dir)

        from src.models.classifier import ClassificationModel

        # Force CPU in Celery worker — MPS crashes in forked processes
        device = torch.device("cpu")
        logger.info("Loading model: backbone=%s, num_classes=%d, device=%s", backbone, num_classes, device)

        model = ClassificationModel(
            backbone=backbone,
            num_classes=num_classes,
            pretrained=False,
            task_type=task_type,
            head_config=head_config,
        )

        state_dict = torch.load(checkpoint.file_path, map_location=device, weights_only=False)
        if "model_state_dict" in state_dict:
            state_dict = state_dict["model_state_dict"]
        model.load_state_dict(state_dict)
        model.to(device)
        model.eval()

        self.update_state(state="PROGRESS", meta={
            "stage": "loading_images", "progress": 5, "message": "加载图像列表..."
        })

        # Get image list
        if target == "dataset" and dataset_id:
            image_ids = [
                r[0] for r in session.execute(
                    select(DatasetImage.image_id)
                    .where(DatasetImage.dataset_id == UUID(dataset_id))
                ).all()
            ]
        elif target == "pool":
            assigned_ids = select(DatasetImage.image_id)
            image_ids = [
                r[0] for r in session.execute(
                    select(Image.id).where(
                        Image.project_id == UUID(project_id),
                        Image.status == "unlabeled",
                        ~Image.id.in_(assigned_ids),
                    )
                ).all()
            ]
        else:
            raise ValueError(f"Invalid target: {target}")

        if not image_ids:
            return {"status": "completed", "predicted": 0}

        total_images = len(image_ids)
        logger.info("Running inference on %d images", total_images)

        # Build transforms for inference
        val_transforms = transforms.Compose([
            transforms.Resize(256),
            transforms.CenterCrop(224),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ])

        # Clear old predictions for this model on THIS specific set of images
        # (not all predictions — other datasets' predictions should be preserved)
        session.execute(
            delete(Prediction).where(
                Prediction.model_id == UUID(model_id),
                Prediction.image_id.in_(image_ids),
            )
        )
        session.flush()

        # Run inference image by image (simple, robust)
        predicted_count = 0
        with torch.no_grad():
            for i, img_id in enumerate(image_ids):
                img_record = session.get(Image, img_id)
                if not img_record or not img_record.original_path:
                    continue

                try:
                    pil_img = PILImage.open(img_record.original_path).convert("RGB")
                    tensor = val_transforms(pil_img).unsqueeze(0).to(device)
                    logits = model(tensor)

                    if task_type in ("binary", "multilabel"):
                        probs = torch.sigmoid(logits)
                    else:
                        probs = torch.softmax(logits, dim=1)

                    prob_values = probs.squeeze().cpu().numpy().tolist()
                    if isinstance(prob_values, float):
                        prob_values = [prob_values, 1 - prob_values]

                    pred_label_idx = int(np.argmax(prob_values))
                    confidence = float(max(prob_values))

                    # Compute uncertainty scores
                    entropy = -sum(p * math.log(p + 1e-10) for p in prob_values)
                    sorted_probs = sorted(prob_values, reverse=True)
                    margin_score = sorted_probs[0] - sorted_probs[1] if len(sorted_probs) > 1 else 1.0
                    least_conf = 1.0 - sorted_probs[0] if sorted_probs else 1.0

                    label_obj = idx_to_label.get(pred_label_idx)

                    db_pred = Prediction(
                        model_id=UUID(model_id),
                        image_id=img_id,
                        iteration_id=UUID(iteration_id) if iteration_id else None,
                        predicted_label=label_obj.name if label_obj else str(pred_label_idx),
                        predicted_label_id=label_obj.id if label_obj else None,
                        confidence=confidence,
                        probabilities={str(k): round(float(v), 6) for k, v in enumerate(prob_values)},
                        uncertainty_entropy=round(entropy, 6),
                        uncertainty_margin=round(margin_score, 6),
                        uncertainty_least_conf=round(least_conf, 6),
                    )
                    session.add(db_pred)
                    predicted_count += 1

                except Exception as img_err:
                    logger.warning("Failed to process image %s: %s", img_id, img_err)
                    continue

                # Update progress every 10 images
                if (i + 1) % 10 == 0 or i == total_images - 1:
                    progress = int(5 + 90 * (i + 1) / total_images)
                    self.update_state(state="PROGRESS", meta={
                        "stage": "inference",
                        "progress": progress,
                        "current": i + 1,
                        "total": total_images,
                        "predicted": predicted_count,
                        "message": f"推理中 {i + 1}/{total_images}",
                    })

                # Flush every 100 images
                if (i + 1) % 100 == 0:
                    session.flush()

        session.commit()
        logger.info("Inference complete: %d/%d images predicted", predicted_count, total_images)

        return {"status": "completed", "predicted": predicted_count, "total": total_images}

    except Exception as e:
        logger.exception("Inference task failed")
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="gcf.prepare_refine_queues")
def prepare_refine_queues(
    self,
    project_id: str,
    model_id: str,
    train_dataset_id: str,
    session_id: str | None = None,
    max_per_queue: int = 50,
):
    """Combined task: run inference on training set (if needed) + generate refine queues.

    This solves the problem where refine queues are empty because the user
    only ran inference on the test set. The task:
    1. Checks if predictions exist for training images with this model
    2. If not, runs inference on all training images
    3. Generates multi-strategy refine queues
    4. Returns queue info
    """
    import torch
    import numpy as np
    from PIL import Image as PILImage
    from torchvision import transforms
    from uuid import uuid4
    from app.models.experiment import ModelCheckpoint, Experiment
    from app.models.image import Image
    from app.models.dataset import DatasetImage
    from app.models.prediction import Prediction
    from app.models.annotation import Annotation
    from app.models.project import Label
    from app.models.active_learning import AnnotationQueue, AnnotationQueueItem
    from sqlalchemy import select, delete, func

    session = _get_sync_session()

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "init", "progress": 0, "message": "初始化精炼队列生成...",
        })

        # ── Step 0: Get training image IDs ──
        train_image_ids = [
            r[0] for r in session.execute(
                select(DatasetImage.image_id)
                .where(DatasetImage.dataset_id == UUID(train_dataset_id))
            ).all()
        ]

        if not train_image_ids:
            return {"status": "error", "message": "训练集为空", "queues": []}

        # ── Step 1: Check if predictions already exist ──
        existing_pred_count = session.execute(
            select(func.count(Prediction.id)).where(
                Prediction.model_id == UUID(model_id),
                Prediction.image_id.in_(train_image_ids),
            )
        ).scalar() or 0

        logger.info(
            "Refine: %d/%d training images have predictions",
            existing_pred_count, len(train_image_ids),
        )

        need_inference = existing_pred_count < len(train_image_ids) * 0.5

        # ── Step 2: Run inference on training set if needed ──
        if need_inference:
            self.update_state(state="PROGRESS", meta={
                "stage": "inference", "progress": 5,
                "message": f"对训练集 {len(train_image_ids)} 张图像运行推理...",
            })

            checkpoint = session.get(ModelCheckpoint, UUID(model_id))
            if not checkpoint:
                raise ValueError(f"Model checkpoint {model_id} not found")

            experiment = session.get(Experiment, checkpoint.experiment_id)
            hydra_config = experiment.hydra_config if experiment else {}

            backbone = hydra_config.get("model", {}).get("backbone", "mobilenet_v3_large")
            task_type = hydra_config.get("dataset", {}).get("task_type", "multiclass")
            head_config = hydra_config.get("model", {}).get("head", None)

            labels = session.execute(
                select(Label)
                .where(Label.project_id == UUID(project_id), Label.is_active == True)
                .order_by(Label.sort_order)
            ).scalars().all()
            num_classes = len(labels) if labels else hydra_config.get("dataset", {}).get("num_classes", 2)
            idx_to_label = {i: l for i, l in enumerate(labels)}

            trainer_dir = str(TRAINER_DIR)
            if trainer_dir not in sys.path:
                sys.path.insert(0, trainer_dir)

            from src.models.classifier import ClassificationModel

            device = torch.device("cpu")
            model = ClassificationModel(
                backbone=backbone, num_classes=num_classes,
                pretrained=False, task_type=task_type, head_config=head_config,
            )
            state_dict = torch.load(checkpoint.file_path, map_location=device, weights_only=False)
            if "model_state_dict" in state_dict:
                state_dict = state_dict["model_state_dict"]
            model.load_state_dict(state_dict)
            model.to(device)
            model.eval()

            val_transforms = transforms.Compose([
                transforms.Resize(256),
                transforms.CenterCrop(224),
                transforms.ToTensor(),
                transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
            ])

            # Delete old predictions for these images only
            session.execute(
                delete(Prediction).where(
                    Prediction.model_id == UUID(model_id),
                    Prediction.image_id.in_(train_image_ids),
                )
            )
            session.flush()

            total = len(train_image_ids)
            predicted_count = 0

            with torch.no_grad():
                for i, img_id in enumerate(train_image_ids):
                    img_record = session.get(Image, img_id)
                    if not img_record or not img_record.original_path:
                        continue

                    try:
                        pil_img = PILImage.open(img_record.original_path).convert("RGB")
                        tensor = val_transforms(pil_img).unsqueeze(0).to(device)
                        logits = model(tensor)

                        if task_type in ("binary", "multilabel"):
                            probs = torch.sigmoid(logits)
                        else:
                            probs = torch.softmax(logits, dim=1)

                        prob_values = probs.squeeze().cpu().numpy().tolist()
                        if isinstance(prob_values, float):
                            prob_values = [prob_values, 1 - prob_values]

                        pred_label_idx = int(np.argmax(prob_values))
                        confidence = float(max(prob_values))
                        entropy = -sum(p * math.log(p + 1e-10) for p in prob_values)
                        sorted_probs = sorted(prob_values, reverse=True)
                        margin_score = sorted_probs[0] - sorted_probs[1] if len(sorted_probs) > 1 else 1.0
                        least_conf = 1.0 - sorted_probs[0] if sorted_probs else 1.0
                        label_obj = idx_to_label.get(pred_label_idx)

                        db_pred = Prediction(
                            model_id=UUID(model_id),
                            image_id=img_id,
                            predicted_label=label_obj.name if label_obj else str(pred_label_idx),
                            predicted_label_id=label_obj.id if label_obj else None,
                            confidence=confidence,
                            probabilities={str(k): round(float(v), 6) for k, v in enumerate(prob_values)},
                            uncertainty_entropy=round(entropy, 6),
                            uncertainty_margin=round(margin_score, 6),
                            uncertainty_least_conf=round(least_conf, 6),
                        )
                        session.add(db_pred)
                        predicted_count += 1
                    except Exception as img_err:
                        logger.warning("Failed to process training image %s: %s", img_id, img_err)
                        continue

                    if (i + 1) % 10 == 0 or i == total - 1:
                        progress = int(5 + 45 * (i + 1) / total)
                        self.update_state(state="PROGRESS", meta={
                            "stage": "inference",
                            "progress": progress,
                            "current": i + 1,
                            "total": total,
                            "message": f"推理训练集 {i + 1}/{total}",
                        })
                    if (i + 1) % 100 == 0:
                        session.flush()

            session.flush()
            logger.info("Training set inference: %d/%d predicted", predicted_count, total)

        # ── Step 3: Generate refine queues ──
        self.update_state(state="PROGRESS", meta={
            "stage": "generating_queues", "progress": 55,
            "message": "分析预测结果，生成精炼队列...",
        })

        # Clean up old refine queues
        old_queue_ids = [
            r[0] for r in session.execute(
                select(AnnotationQueue.id).where(
                    AnnotationQueue.project_id == UUID(project_id),
                    AnnotationQueue.status.in_(["active", "completed"]),
                    AnnotationQueue.queue_type.startswith("refine_"),
                )
            ).all()
        ]
        if old_queue_ids:
            session.execute(
                delete(AnnotationQueueItem).where(AnnotationQueueItem.queue_id.in_(old_queue_ids))
            )
            session.execute(
                delete(AnnotationQueue).where(AnnotationQueue.id.in_(old_queue_ids))
            )
            session.flush()
            logger.info("Cleaned up %d old refine queues", len(old_queue_ids))

        # Fetch fresh predictions
        preds = session.execute(
            select(Prediction).where(
                Prediction.model_id == UUID(model_id),
                Prediction.image_id.in_(train_image_ids),
            )
        ).scalars().all()
        pred_map = {p.image_id: p for p in preds}

        if not pred_map:
            session.commit()
            return {"status": "completed", "queues": [], "total_items": 0,
                    "message": "无法获取训练集预测结果"}

        # Build annotation map
        annotations_map = {}
        for img_id in train_image_ids:
            ann = session.execute(
                select(Annotation).where(Annotation.image_id == img_id)
                .order_by(Annotation.version.desc())
            ).scalars().first()
            if ann and not ann.is_ignored:
                annotations_map[img_id] = ann

        # Rank by strategy
        contradiction_all = []
        low_conf_all = []
        high_entropy_all = []

        for img_id in train_image_ids:
            pred = pred_map.get(img_id)
            ann = annotations_map.get(img_id)
            if not pred or not ann:
                continue

            if (pred.predicted_label_id and ann.label_id
                    and pred.predicted_label_id != ann.label_id):
                contradiction_all.append((img_id, pred.confidence or 0.0))

            low_conf_all.append((img_id, pred.uncertainty_least_conf or 0.0))
            high_entropy_all.append((img_id, pred.uncertainty_entropy or 0.0))

        contradiction_all.sort(key=lambda x: x[1], reverse=True)
        low_conf_all.sort(key=lambda x: x[1], reverse=True)
        high_entropy_all.sort(key=lambda x: x[1], reverse=True)

        assigned = set()
        min_items = 5

        def _pick(source, limit):
            items = []
            for img_id, score in source:
                if img_id not in assigned:
                    items.append((img_id, score))
                    assigned.add(img_id)
                    if len(items) >= limit:
                        break
            return items

        contradiction_items = _pick(contradiction_all, max_per_queue)
        low_conf_items = _pick(low_conf_all, max_per_queue)
        high_entropy_items = _pick(high_entropy_all, max_per_queue)

        self.update_state(state="PROGRESS", meta={
            "stage": "creating_queues", "progress": 80,
            "message": "创建队列...",
        })

        queue_specs = [
            ("预测矛盾", "refine_contradiction", contradiction_items),
            ("高不确定性", "refine_low_conf", low_conf_items),
            ("高熵样本", "refine_high_entropy", high_entropy_items),
        ]

        created_queues = []
        for name, qtype, items in queue_specs:
            if not items:
                continue
            take = max(min_items, len([it for it in items if it[1] > 0]))
            items = items[:min(take, max_per_queue)]
            if not items:
                continue

            q = AnnotationQueue(
                id=uuid4(),
                project_id=UUID(project_id),
                session_id=UUID(session_id) if session_id else None,
                name=name,
                queue_type=qtype,
                status="active",
                total_items=len(items),
            )
            session.add(q)
            session.flush()

            for img_id, score in items:
                qi = AnnotationQueueItem(
                    id=uuid4(),
                    queue_id=q.id,
                    image_id=img_id,
                    priority=score,
                    status="pending",
                )
                session.add(qi)

            created_queues.append({
                "id": str(q.id), "name": q.name,
                "queue_type": q.queue_type, "total_items": q.total_items,
            })

        # Fallback review queue
        if not created_queues and pred_map:
            all_scored = sorted(
                [(img_id, pred_map[img_id].uncertainty_entropy or 0.0)
                 for img_id in train_image_ids if img_id in pred_map],
                key=lambda x: x[1], reverse=True,
            )[:max_per_queue]
            if all_scored:
                q = AnnotationQueue(
                    id=uuid4(),
                    project_id=UUID(project_id),
                    session_id=UUID(session_id) if session_id else None,
                    name="综合审查",
                    queue_type="refine_review",
                    status="active",
                    total_items=len(all_scored),
                )
                session.add(q)
                session.flush()
                for img_id, score in all_scored:
                    qi = AnnotationQueueItem(
                        id=uuid4(), queue_id=q.id, image_id=img_id,
                        priority=score, status="pending",
                    )
                    session.add(qi)
                created_queues.append({
                    "id": str(q.id), "name": q.name,
                    "queue_type": q.queue_type, "total_items": q.total_items,
                })

        session.commit()

        total_items = sum(q["total_items"] for q in created_queues)
        logger.info(
            "Refine queues generated: %d queues, %d total items",
            len(created_queues), total_items,
        )

        return {
            "status": "completed",
            "queues": created_queues,
            "total_items": total_items,
            "inference_ran": need_inference,
        }

    except Exception as e:
        logger.exception("prepare_refine_queues failed")
        raise
    finally:
        session.close()
