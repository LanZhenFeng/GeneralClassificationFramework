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
    split_seed: int = 42,
) -> tuple[str, str, list[dict]]:
    """Export JSONL manifest + label_map.json for training.

    Returns (manifest_path, label_map_path, snapshot_records).
    snapshot_records is a list of dicts for DB-level snapshot storage.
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

    # ── P0: 使用固定随机种子，确保可复现 ──
    rng = random.Random(split_seed)
    rng.shuffle(train_image_ids)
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

    # Get images + annotations, collect both file records and DB snapshot records
    manifest_path = os.path.join(output_dir, "manifest.jsonl")
    snapshot_records: list[dict] = []  # P0: for DB-level snapshot storage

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

            # ── P0: 收集快照记录（用 image_id 为核心引用） ──
            snapshot_records.append({
                "image_id": img_id_str,
                "label_id": str(ann.label_id) if ann.label_id else None,
                "label_name": label_name,
                "annotation_version": ann.version,
                "split": split,
            })

    return manifest_path, label_map_path, snapshot_records


def _create_dataset_snapshot(
    session,
    train_dataset_id: str,
    experiment_id: str,
    manifest_path: str,
    snapshot_records: list[dict] | None = None,
    split_seed: int | None = None,
    created_by: str = "training",
) -> str | None:
    """Create an immutable snapshot of the training dataset for reproducibility.

    Records: image count, labeled count, class distribution, manifest path,
    AND the full image_annotations JSON for DB-level reproducibility.

    Returns the snapshot ID (str) or None on failure.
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
            return None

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

        # ── P0: 计算 train/val/test 统计 ──
        train_count = val_count = test_count = 0
        if snapshot_records:
            for rec in snapshot_records:
                s = rec.get("split", "")
                if s == "train":
                    train_count += 1
                elif s == "val":
                    val_count += 1
                elif s == "test":
                    test_count += 1

        snapshot_id = uuid4()
        snapshot = DatasetSnapshot(
            id=snapshot_id,
            dataset_id=UUID(train_dataset_id),
            experiment_id=UUID(experiment_id),
            version_tag=f"v{version_num}",
            al_iteration=al_iter,
            total_images=total_images,
            labeled_images=labeled_count,
            class_distribution=class_counts if class_counts else None,
            manifest_path=manifest_path,
            notes=f"Auto-snapshot before experiment {experiment_id[:8]}",
            # ── P0 新字段 ──
            image_annotations=snapshot_records,
            train_count=train_count,
            val_count=val_count,
            test_count=test_count,
            split_seed=split_seed,
            created_by=created_by,
        )
        session.add(snapshot)
        session.commit()

        logger.info(
            "Dataset snapshot created: %s (v%d, %d images, %d labeled, "
            "train=%d, val=%d, test=%d, seed=%s)",
            train_dataset_id, version_num, total_images, labeled_count,
            train_count, val_count, test_count, split_seed,
        )
        return str(snapshot_id)
    except Exception as e:
        logger.warning("Failed to create dataset snapshot: %s", e)
        session.rollback()
        return None


def _auto_create_al_iteration(
    session,
    project_id: str,
    experiment_id: str | None = None,
    train_dataset_id: str | None = None,
    test_dataset_id: str | None = None,
    train_snapshot_id: str | None = None,
    best_checkpoint_id: str | None = None,
    metrics: dict | None = None,
    status: str = "training_completed",
):
    """P1: Auto-create an ALIteration record when training/inference completes.

    Finds the active AL session for this project (if any), and appends
    a new iteration. If no AL session exists, silently skip.
    """
    from uuid import uuid4
    from sqlalchemy import select as sa_select
    from app.models.active_learning import ALSession, ALIteration
    from app.models.experiment import ModelCheckpoint

    try:
        # Find the active AL session for this project
        al_session = session.execute(
            sa_select(ALSession)
            .where(
                ALSession.project_id == UUID(project_id),
                ALSession.status.in_(["initialized", "in_progress"]),
            )
            .order_by(ALSession.created_at.desc())
        ).scalars().first()

        if not al_session:
            logger.debug("No active AL session for project %s, skipping iteration creation", project_id)
            return

        next_num = al_session.current_iteration + 1

        # Find the best checkpoint model_id
        model_id = None
        if best_checkpoint_id and experiment_id:
            best_ckpt = session.execute(
                sa_select(ModelCheckpoint)
                .where(
                    ModelCheckpoint.experiment_id == UUID(experiment_id),
                    ModelCheckpoint.checkpoint_type == "best",
                )
            ).scalars().first()
            if best_ckpt:
                model_id = best_ckpt.id

        iteration = ALIteration(
            id=uuid4(),
            session_id=al_session.id,
            iteration_number=next_num,
            train_dataset_id=UUID(train_dataset_id) if train_dataset_id else None,
            test_dataset_id=UUID(test_dataset_id) if test_dataset_id else None,
            model_id=model_id,
            experiment_id=UUID(experiment_id) if experiment_id else None,
            train_snapshot_id=UUID(train_snapshot_id) if train_snapshot_id else None,
            status=status,
            metrics=metrics,
        )
        session.add(iteration)
        al_session.current_iteration = next_num
        session.commit()

        logger.info(
            "ALIteration #%d created for session %s (status=%s, experiment=%s)",
            next_num, al_session.id, status, experiment_id,
        )
    except Exception as e:
        logger.warning("Failed to auto-create AL iteration: %s", e)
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

        # ── P0: 使用固定随机种子 ──
        split_seed = config.get("project", {}).get("seed", 42)

        manifest_path, label_map_path, snapshot_records = _export_jsonl_manifest(
            session, project_id, train_dataset_id, test_dataset_id, val_ratio, output_dir,
            split_seed=split_seed,
        )

        # ── P0: 创建数据集快照（双写: manifest 文件 + DB JSON 列） ──
        train_snapshot_id = _create_dataset_snapshot(
            session, train_dataset_id, experiment_id, manifest_path,
            snapshot_records=snapshot_records,
            split_seed=split_seed,
            created_by="training",
        )

        # ── P0: 回写溯源字段到 experiment ──
        exp.test_dataset_id = UUID(test_dataset_id) if test_dataset_id else None
        exp.split_seed = split_seed
        if train_snapshot_id:
            exp.train_snapshot_id = UUID(train_snapshot_id)
        session.commit()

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

        # ── P0: 保存完整配置到实验 ──
        exp.full_config = full_config

        # Auto-discover checkpoints (discovered → user registers via registry)
        from app.models.experiment import ModelCheckpoint
        from uuid import uuid4 as _uuid4
        from pathlib import Path as _Path
        import hashlib

        ckpt_dir = _Path(exp.output_dir)
        discovered_ckpts = []
        best_ckpt_id = None  # track best checkpoint UUID for AL iteration
        if ckpt_dir.exists():
            for ext in ("*.pt", "*.pth"):
                for ckpt_path in ckpt_dir.rglob(ext):
                    stem = ckpt_path.stem.lower()
                    if "best" in stem:
                        ckpt_type = "best"
                    elif "last" in stem:
                        ckpt_type = "last"
                    else:
                        ckpt_type = f"epoch_{stem}"

                    # 计算文件校验和
                    file_checksum = None
                    try:
                        sha256 = hashlib.sha256()
                        with open(ckpt_path, "rb") as cf:
                            for chunk in iter(lambda: cf.read(8192), b""):
                                sha256.update(chunk)
                        file_checksum = sha256.hexdigest()
                    except Exception:
                        pass

                    # 为 best 检查点提取指标
                    ckpt_metrics = None
                    if ckpt_type == "best" and exp.metrics:
                        best_epoch = exp.metrics.get("best_epoch", {})
                        if best_epoch:
                            ckpt_metrics = {
                                "val_accuracy": best_epoch.get("val_accuracy"),
                                "val_f1": best_epoch.get("val_f1"),
                                "val_loss": best_epoch.get("val_loss"),
                            }

                    # 可读名称
                    backbone = full_config.get("model", {}).get("backbone", "unknown")
                    ckpt_name = f"{exp.name}/{ckpt_type} ({backbone})"

                    ckpt_id = _uuid4()
                    ckpt = ModelCheckpoint(
                        id=ckpt_id,
                        experiment_id=exp.id,
                        checkpoint_type=ckpt_type,
                        file_path=str(ckpt_path),
                        # ── 修复: 发现≠注册，默认 discovered ──
                        is_registered=False,
                        name=ckpt_name,
                        metrics=ckpt_metrics,
                        lifecycle_stage="discovered",
                        file_checksum=file_checksum,
                    )
                    session.add(ckpt)
                    discovered_ckpts.append({
                        "id": str(ckpt_id),
                        "path": str(ckpt_path),
                        "type": ckpt_type,
                        "name": ckpt_name,
                    })
                    if ckpt_type == "best":
                        best_ckpt_id = ckpt_id
                    logger.info("Discovered checkpoint: %s (%s)", ckpt_path.name, ckpt_type)

        session.commit()

        # ── P1: 自动创建 ALIteration 记录 ──
        _auto_create_al_iteration(
            session,
            project_id=project_id,
            experiment_id=experiment_id,
            train_dataset_id=train_dataset_id,
            test_dataset_id=test_dataset_id,
            train_snapshot_id=train_snapshot_id,
            # ── 修复: 传 UUID 而非文件路径 ──
            best_checkpoint_id=str(best_ckpt_id) if best_ckpt_id else None,
            metrics=exp.metrics,
            status="training_completed",
        )

        # ── 自动评估：best checkpoint on 测试集 + 训练集 ──
        auto_eval_ids = []
        if best_ckpt_id:
            from app.models.experiment import EvaluationRun
            from app.models.dataset import Dataset as DatasetModel

            # 预查询 dataset version 和对应 snapshot
            # train_snapshot_id 在上面已经生成；test 暂无快照
            _snapshot_map = {
                train_dataset_id: UUID(train_snapshot_id) if train_snapshot_id else None,
            }
            for ds_id, ds_type in [(test_dataset_id, "test"), (train_dataset_id, "train")]:
                if ds_id:
                    ds_obj = session.get(DatasetModel, UUID(ds_id))
                    ds_version = ds_obj.version if ds_obj else None
                    snap_id = _snapshot_map.get(ds_id)
                    eval_run = EvaluationRun(
                        id=_uuid4(),
                        project_id=UUID(project_id),
                        experiment_id=UUID(experiment_id),
                        checkpoint_id=best_ckpt_id,
                        dataset_id=UUID(ds_id),
                        dataset_type=ds_type,
                        dataset_version=ds_version,
                        dataset_snapshot_id=snap_id,
                        status="pending",
                        triggered_by="auto",
                    )
                    session.add(eval_run)
                    session.flush()
                    auto_eval_ids.append(str(eval_run.id))
                    # Dispatch async eval task
                    run_auto_eval.delay(
                        project_id, str(best_ckpt_id), ds_id, str(eval_run.id),
                    )
                    logger.info(
                        "Auto-dispatched eval: checkpoint=%s dataset=%s(%s) v%s snap=%s",
                        best_ckpt_id, ds_id, ds_type, ds_version, snap_id,
                    )
            session.commit()

        return {
            "status": "completed",
            "output_dir": exp.output_dir,
            "metrics": exp.metrics,
            "checkpoints": discovered_ckpts,
            "auto_eval_ids": auto_eval_ids,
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
        # 修复: 优先使用 full_config（训练后合并的完整配置），回退到 hydra_config
        config = (experiment.full_config if experiment else None) or \
                 (experiment.hydra_config if experiment else None) or {}

        # Determine model params from experiment config
        backbone = config.get("model", {}).get("backbone", "mobilenet_v3_large")
        task_type = config.get("dataset", {}).get("task_type", "multiclass")
        head_config = config.get("model", {}).get("head", None)

        # Get labels
        labels = session.execute(
            select(Label)
            .where(Label.project_id == UUID(project_id), Label.is_active == True)
            .order_by(Label.sort_order)
        ).scalars().all()
        num_classes = len(labels) if labels else config.get("dataset", {}).get("num_classes", 2)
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


# ============================================================
# Internal helpers for reusable inference + eval logic
# ============================================================


def _run_inference_sync(
    session,
    project_id: str,
    model_id: str,
    dataset_id: str,
    progress_callback=None,
) -> dict:
    """Run inference on a dataset synchronously (for use inside Celery tasks).

    Returns {"predicted": int, "total": int}.
    Writes Prediction rows to DB via the provided session.
    Caller is responsible for commit.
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

    checkpoint = session.get(ModelCheckpoint, UUID(model_id))
    if not checkpoint:
        raise ValueError(f"Model checkpoint {model_id} not found")

    experiment = session.get(Experiment, checkpoint.experiment_id)
    config = (experiment.full_config if experiment else None) or \
             (experiment.hydra_config if experiment else None) or {}

    backbone = config.get("model", {}).get("backbone", "mobilenet_v3_large")
    task_type = config.get("dataset", {}).get("task_type", "multiclass")
    head_config = config.get("model", {}).get("head", None)

    labels = session.execute(
        select(Label)
        .where(Label.project_id == UUID(project_id), Label.is_active == True)
        .order_by(Label.sort_order)
    ).scalars().all()
    num_classes = len(labels) if labels else config.get("dataset", {}).get("num_classes", 2)
    idx_to_label = {i: l for i, l in enumerate(labels)}

    trainer_dir = str(TRAINER_DIR)
    if trainer_dir not in sys.path:
        sys.path.insert(0, trainer_dir)

    from src.models.classifier import ClassificationModel

    device = torch.device("cpu")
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

    image_ids = [
        r[0] for r in session.execute(
            select(DatasetImage.image_id)
            .where(DatasetImage.dataset_id == UUID(dataset_id))
        ).all()
    ]

    if not image_ids:
        return {"predicted": 0, "total": 0}

    total_images = len(image_ids)

    val_transforms = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    # Clear old predictions for this model on these images
    session.execute(
        delete(Prediction).where(
            Prediction.model_id == UUID(model_id),
            Prediction.image_id.in_(image_ids),
        )
    )
    session.flush()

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
                logger.warning("_run_inference_sync: Failed image %s: %s", img_id, img_err)
                continue

            if progress_callback and ((i + 1) % 10 == 0 or i == total_images - 1):
                progress_callback(stage="inference", current=i + 1, total=total_images)

            if (i + 1) % 100 == 0:
                session.flush()

    session.flush()
    return {"predicted": predicted_count, "total": total_images}


def _compute_eval_metrics_sync(
    session,
    project_id: str,
    model_id: str,
    dataset_id: str,
) -> dict:
    """Compute classification metrics synchronously.

    Requires Prediction rows to already exist for the given model+dataset.
    Returns dict with accuracy, precision_macro, recall_macro, f1_macro,
    per_class, confusion_matrix, total_samples.
    """
    from app.models.prediction import Prediction
    from app.models.dataset import DatasetImage
    from app.models.annotation import Annotation
    from app.models.project import Label
    from sqlalchemy import select

    ds_image_ids = [
        r[0] for r in session.execute(
            select(DatasetImage.image_id).where(DatasetImage.dataset_id == UUID(dataset_id))
        ).all()
    ]

    if not ds_image_ids:
        return {"error": "Dataset has no images", "total_samples": 0}

    preds = session.execute(
        select(Prediction).where(
            Prediction.model_id == UUID(model_id),
            Prediction.image_id.in_(ds_image_ids),
        )
    ).scalars().all()
    pred_map = {p.image_id: p for p in preds}

    if not preds:
        return {"error": "No predictions found", "total_samples": 0}

    # Ground truth
    gt_map = {}
    for img_id in ds_image_ids:
        ann = session.execute(
            select(Annotation)
            .where(Annotation.image_id == img_id, Annotation.is_ignored == False)
            .order_by(Annotation.version.desc())
            .limit(1)
        ).scalar_one_or_none()
        if ann and ann.label_id:
            gt_map[img_id] = ann.label_id

    labels = session.execute(
        select(Label)
        .where(Label.project_id == UUID(project_id), Label.is_active == True)
        .order_by(Label.sort_order)
    ).scalars().all()
    label_id_to_name = {l.id: l.name for l in labels}
    label_names = [l.name for l in labels]

    y_true, y_pred = [], []
    for img_id in ds_image_ids:
        pred = pred_map.get(img_id)
        gt_label_id = gt_map.get(img_id)
        if pred and gt_label_id:
            y_true.append(label_id_to_name.get(gt_label_id, "unknown"))
            y_pred.append(pred.predicted_label or "unknown")

    if not y_true:
        return {"error": "No matching prediction-annotation pairs", "total_samples": 0}

    total_samples = len(y_true)
    label_to_idx = {name: i for i, name in enumerate(label_names)}
    n = len(label_names)
    cm = [[0] * n for _ in range(n)]

    for t, p in zip(y_true, y_pred):
        ti, pi = label_to_idx.get(t), label_to_idx.get(p)
        if ti is not None and pi is not None:
            cm[ti][pi] += 1

    total_correct = sum(cm[i][i] for i in range(n))
    accuracy = total_correct / total_samples if total_samples else 0

    per_class = []
    for i, lname in enumerate(label_names):
        tp = cm[i][i]
        fp = sum(cm[j][i] for j in range(n)) - tp
        fn = sum(cm[i][j] for j in range(n)) - tp
        support = sum(cm[i][j] for j in range(n))
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0
        per_class.append({
            "label": lname, "precision": round(prec, 4),
            "recall": round(rec, 4), "f1": round(f1, 4), "support": support,
        })

    valid = [c for c in per_class if c["support"] > 0]
    nv = len(valid) or 1

    return {
        "accuracy": round(accuracy, 4),
        "precision_macro": round(sum(c["precision"] for c in valid) / nv, 4),
        "recall_macro": round(sum(c["recall"] for c in valid) / nv, 4),
        "f1_macro": round(sum(c["f1"] for c in valid) / nv, 4),
        "per_class": per_class,
        "confusion_matrix": {"labels": label_names, "matrix": cm},
        "total_samples": total_samples,
    }


# ============================================================
# Auto-eval Celery task (inference + metrics in one shot)
# ============================================================


@celery_app.task(bind=True, name="gcf.auto_eval")
def run_auto_eval(
    self,
    project_id: str,
    checkpoint_id: str,
    dataset_id: str,
    evaluation_run_id: str,
):
    """Run inference on a dataset then compute evaluation metrics.

    Updates the EvaluationRun record through its lifecycle:
    pending → running → completed/failed.
    """
    from app.models.experiment import EvaluationRun

    session = _get_sync_session()

    try:
        eval_run = session.get(EvaluationRun, UUID(evaluation_run_id))
        if not eval_run:
            raise ValueError(f"EvaluationRun {evaluation_run_id} not found")

        # Mark running
        eval_run.status = "running"
        eval_run.task_id = self.request.id
        session.commit()

        self.update_state(state="PROGRESS", meta={
            "stage": "inference", "progress": 0, "eval_run_id": evaluation_run_id,
        })

        # Step 1: Inference
        def _progress(stage, current, total):
            pct = int(80 * current / total) if total else 0
            self.update_state(state="PROGRESS", meta={
                "stage": stage, "progress": pct,
                "current": current, "total": total,
                "eval_run_id": evaluation_run_id,
            })

        infer_result = _run_inference_sync(
            session, project_id, checkpoint_id, dataset_id,
            progress_callback=_progress,
        )
        session.commit()

        logger.info(
            "Auto-eval inference done: %d/%d predicted",
            infer_result["predicted"], infer_result["total"],
        )

        # Step 2: Compute metrics
        self.update_state(state="PROGRESS", meta={
            "stage": "evaluating", "progress": 85,
            "eval_run_id": evaluation_run_id,
        })

        metrics = _compute_eval_metrics_sync(
            session, project_id, checkpoint_id, dataset_id,
        )

        # Step 3: Save results
        eval_run.metrics = metrics
        eval_run.status = "completed" if "error" not in metrics else "failed"
        if "error" in metrics:
            eval_run.error_message = metrics["error"]
        session.commit()

        logger.info("Auto-eval completed: eval_run=%s", evaluation_run_id)

        return {
            "status": eval_run.status,
            "evaluation_run_id": evaluation_run_id,
            "predicted": infer_result["predicted"],
            "metrics_summary": {
                k: metrics.get(k) for k in ("accuracy", "f1_macro", "total_samples")
            },
        }

    except Exception as e:
        logger.exception("Auto-eval task failed: eval_run=%s", evaluation_run_id)
        try:
            eval_run = session.get(EvaluationRun, UUID(evaluation_run_id))
            if eval_run:
                eval_run.status = "failed"
                eval_run.error_message = str(e)[:2000]
                session.commit()
        except Exception:
            session.rollback()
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
            ("预测矛盾", "refine_contradiction", contradiction_items, "contradiction"),
            ("高不确定性", "refine_low_conf", low_conf_items, "low_confidence"),
            ("高熵样本", "refine_high_entropy", high_entropy_items, "high_entropy"),
        ]

        created_queues = []
        for name, qtype, items, strategy_name in queue_specs:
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
                # ── P0: 队列溯源 ──
                model_id=UUID(model_id),
                strategy=strategy_name,
                strategy_config={"max_per_queue": max_per_queue},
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
                    # ── P0: 队列溯源 ──
                    model_id=UUID(model_id),
                    strategy="review_fallback",
                    strategy_config={"max_per_queue": max_per_queue},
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
