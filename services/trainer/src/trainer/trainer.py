"""GCF Trainer - main training loop with early stopping and mixed precision."""
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Optional

import torch
from omegaconf import DictConfig
from torch.utils.data import DataLoader

from src.datasets.classification_dataset import ClassificationDataset
from src.loss import get_loss_fn
from src.metrics import ClassificationMetrics
from src.models import ClassificationModel
from src.transforms import build_transforms
from src.utils import get_device, set_seed

# Setup logging to stdout so it gets captured in training.log
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("gcf.trainer")


class Trainer:
    """Trainer class with epochs, validation, checkpointing, early stopping."""

    def __init__(self, cfg: DictConfig) -> None:
        set_seed(cfg.project.get("seed", 42))
        self.cfg = cfg
        self.device = get_device(cfg.trainer.get("device", "auto"))

        logger.info("=" * 60)
        logger.info("GCF Trainer initializing")
        logger.info("  Project  : %s", cfg.project.get("name", "unknown"))
        logger.info("  Device   : %s", self.device)
        logger.info("  Task type: %s", cfg.dataset.task_type)
        logger.info("  Backbone : %s", cfg.model.backbone)
        logger.info("  Epochs   : %s", cfg.trainer.epochs)
        logger.info("  Batch    : %s", cfg.trainer.batch_size)
        logger.info("  LR       : %s", cfg.optimizer.lr)
        logger.info("=" * 60)

        self._setup_model()
        self._setup_optimizer_scheduler()
        self.loss_fn = get_loss_fn(
            cfg.dataset.task_type,
            cfg.dataset.get("num_classes"),
            cfg.dataset.get("class_weights"),
        )
        self.metrics = ClassificationMetrics(
            task_type=cfg.dataset.task_type,
            num_classes=cfg.dataset.get("num_classes"),
        )
        self._setup_dataloaders()
        self.best_metric = -float("inf") if cfg.trainer.checkpointing.mode == "max" else float("inf")
        self.steps_without_improvement = 0
        self._epoch_history: list[dict[str, Any]] = []

    def _setup_model(self) -> None:
        num_classes = self.cfg.dataset.num_classes or 2
        if self.cfg.dataset.task_type == "binary":
            num_classes = 2
        self.model = ClassificationModel(
            backbone=self.cfg.model.backbone,
            num_classes=num_classes,
            pretrained=self.cfg.model.pretrained,
            head_config=self.cfg.model.get("head"),
            task_type=self.cfg.dataset.task_type,
            freeze_backbone=self.cfg.model.get("freeze_backbone", False),
            freeze_layers_until=self.cfg.model.get("freeze_layers_until"),
        ).to(self.device)

    def _setup_optimizer_scheduler(self) -> None:
        opt_cfg = self.cfg.optimizer
        disc_lr = opt_cfg.get("discriminative_lr", {})
        if disc_lr.get("enabled"):
            backbone_params = list(self.model.get_backbone_params())
            head_params = list(self.model.get_head_params())
            factor = disc_lr.get("backbone_lr_factor", 0.1)
            param_groups = [
                {"params": backbone_params, "lr": opt_cfg.lr * factor},
                {"params": head_params, "lr": opt_cfg.lr},
            ]
        else:
            param_groups = self.model.parameters()
        name = opt_cfg.get("name", "adamw")
        if name == "sgd":
            self.optimizer = torch.optim.SGD(
                param_groups,
                lr=opt_cfg.lr,
                momentum=opt_cfg.get("momentum", 0.9),
                weight_decay=opt_cfg.get("weight_decay", 0.0001),
            )
        else:
            self.optimizer = torch.optim.AdamW(
                param_groups,
                lr=opt_cfg.lr,
                weight_decay=opt_cfg.get("weight_decay", 0.01),
            )
        sched_cfg = self.cfg.scheduler
        if sched_cfg.name == "cosine_annealing":
            self.scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                self.optimizer, T_max=sched_cfg.T_max, eta_min=sched_cfg.eta_min
            )
        elif sched_cfg.name == "step_lr":
            self.scheduler = torch.optim.lr_scheduler.StepLR(
                self.optimizer, step_size=sched_cfg.step_size, gamma=sched_cfg.gamma
            )
        else:
            self.scheduler = None

    def _setup_dataloaders(self) -> None:
        data_file = self.cfg.dataset.get("data_file")
        image_root = self.cfg.dataset.get("image_root", None)
        if not data_file:
            self.train_loader = None
            self.val_loader = None
            return
        train_tf = build_transforms(self.cfg.augmentation, "train")
        val_tf = build_transforms(self.cfg.augmentation, "val")
        train_ds = ClassificationDataset(
            data_file, image_root, train_tf, self.cfg.dataset.task_type
        )
        val_ds = ClassificationDataset(
            data_file, image_root, val_tf, self.cfg.dataset.task_type
        )
        split = self.cfg.dataset.get("train_val_split", 0.85)
        n = len(train_ds)
        n_train = int(n * split)
        indices = torch.randperm(n).tolist()
        train_indices = indices[:n_train]
        val_indices = indices[n_train:]
        train_sub = torch.utils.data.Subset(train_ds, train_indices)
        val_sub = torch.utils.data.Subset(val_ds, val_indices)
        batch_size = self.cfg.trainer.batch_size
        num_workers = self.cfg.trainer.num_workers
        self.train_loader = DataLoader(train_sub, batch_size, shuffle=True, num_workers=num_workers)
        self.val_loader = DataLoader(val_sub, batch_size, shuffle=False, num_workers=num_workers)
        logger.info("Data loaded: %d total samples → %d train, %d val (%d batches/epoch)",
                     n, len(train_indices), len(val_indices), len(self.train_loader))

    def train(self) -> None:
        """Main training loop."""
        if self.train_loader is None:
            raise ValueError("data_file must be set for training (train_loader is None)")
        epochs = self.cfg.trainer.epochs
        es_cfg = self.cfg.trainer.early_stopping
        total_start = time.time()

        logger.info("Starting training for %d epochs", epochs)

        for epoch in range(epochs):
            epoch_start = time.time()

            train_metrics = self._train_epoch()
            val_metrics = self._val_epoch()

            epoch_time = time.time() - epoch_start
            lr_now = self.optimizer.param_groups[0]["lr"]

            if self.scheduler:
                self.scheduler.step()

            # Log epoch summary
            t_loss = train_metrics.get("loss", 0)
            t_acc = train_metrics.get("accuracy", 0)
            t_f1 = train_metrics.get("f1", 0)
            v_loss = val_metrics.get("loss", 0)
            v_acc = val_metrics.get("accuracy", 0)
            v_f1 = val_metrics.get("f1", 0)

            improved = ""
            if es_cfg.enabled:
                # Monitor key may have "val_" prefix (convention), strip it for lookup
                monitor_key = es_cfg.monitor
                if monitor_key.startswith("val_"):
                    monitor_key = monitor_key[4:]  # "val_f1" -> "f1"
                mon = val_metrics.get(monitor_key, -float("inf"))
                if (es_cfg.mode == "max" and mon > self.best_metric) or \
                   (es_cfg.mode == "min" and mon < self.best_metric):
                    self.best_metric = mon
                    self.steps_without_improvement = 0
                    self._save_checkpoint("best")
                    improved = " ★ best"
                else:
                    self.steps_without_improvement += 1

            logger.info(
                "Epoch %3d/%d │ train loss=%.4f acc=%.4f f1=%.4f │ val loss=%.4f acc=%.4f f1=%.4f │ lr=%.2e │ %.1fs%s",
                epoch + 1, epochs,
                t_loss, t_acc, t_f1,
                v_loss, v_acc, v_f1,
                lr_now, epoch_time, improved,
            )

            # Store history
            self._epoch_history.append({
                "epoch": epoch + 1,
                "train_loss": round(t_loss, 6),
                "train_accuracy": round(t_acc, 6),
                "train_f1": round(t_f1, 6),
                "val_loss": round(v_loss, 6),
                "val_accuracy": round(v_acc, 6),
                "val_f1": round(v_f1, 6),
                "lr": lr_now,
                "time_seconds": round(epoch_time, 2),
            })

            # Early stopping check
            if es_cfg.enabled and self.steps_without_improvement >= es_cfg.patience:
                logger.info("Early stopping triggered after %d epochs without improvement", es_cfg.patience)
                break

            if self.cfg.trainer.checkpointing.save_every_n_epochs and (epoch + 1) % self.cfg.trainer.checkpointing.save_every_n_epochs == 0:
                self._save_checkpoint(f"epoch_{epoch + 1}")

        if self.cfg.trainer.checkpointing.save_last:
            self._save_checkpoint("last")

        total_time = time.time() - total_start
        final_epoch = len(self._epoch_history)
        logger.info("=" * 60)
        logger.info("Training complete: %d epochs in %.1fs (%.1fs/epoch)", final_epoch, total_time, total_time / max(final_epoch, 1))
        logger.info("Best %s: %.4f", es_cfg.monitor if es_cfg.enabled else "metric", self.best_metric)
        logger.info("=" * 60)

        # Write metrics.json for downstream consumption
        self._save_metrics(total_time)

    def _train_epoch(self) -> dict[str, float]:
        self.model.train()
        scaler = torch.amp.GradScaler("cuda") if self.cfg.trainer.mixed_precision and self.device.type == "cuda" else None
        all_preds, all_labels = [], []
        total_loss = 0.0
        for batch in self.train_loader:
            x, y, _ = batch
            x, y = x.to(self.device), y.to(self.device)
            self.optimizer.zero_grad()
            if scaler:
                with torch.amp.autocast("cuda"):
                    logits = self.model(x)
                    loss = self.loss_fn(logits, y)
                scaler.scale(loss).backward()
                if self.cfg.trainer.gradient_clip:
                    scaler.unscale_(self.optimizer)
                    torch.nn.utils.clip_grad_norm_(self.model.parameters(), self.cfg.trainer.gradient_clip)
                scaler.step(self.optimizer)
                scaler.update()
            else:
                logits = self.model(x)
                loss = self.loss_fn(logits, y)
                loss.backward()
                if self.cfg.trainer.gradient_clip:
                    torch.nn.utils.clip_grad_norm_(self.model.parameters(), self.cfg.trainer.gradient_clip)
                self.optimizer.step()
            total_loss += loss.item()
            all_preds.append(logits.detach())
            all_labels.append(y)
        preds = torch.cat(all_preds)
        labels = torch.cat(all_labels)
        metrics = self.metrics.compute(preds, labels)
        metrics["loss"] = total_loss / len(self.train_loader)
        return metrics

    def _val_epoch(self) -> dict[str, float]:
        self.model.eval()
        all_preds, all_labels = [], []
        total_loss = 0.0
        with torch.no_grad():
            for batch in self.val_loader:
                x, y, _ = batch
                x, y = x.to(self.device), y.to(self.device)
                logits = self.model(x)
                loss = self.loss_fn(logits, y)
                total_loss += loss.item()
                all_preds.append(logits)
                all_labels.append(y)
        preds = torch.cat(all_preds)
        labels = torch.cat(all_labels)
        metrics = self.metrics.compute(preds, labels)
        metrics["loss"] = total_loss / len(self.val_loader)
        return metrics

    def _save_metrics(self, total_time: float) -> None:
        """Write metrics.json with training history and final metrics."""
        out_dir = Path(self.cfg.project.get("output_dir", "./outputs"))
        out_dir.mkdir(parents=True, exist_ok=True)
        metrics_path = out_dir / "metrics.json"

        best_epoch = {}
        if self._epoch_history:
            # Find the epoch with best val metric
            es_cfg = self.cfg.trainer.early_stopping
            monitor = es_cfg.monitor if es_cfg.enabled else "val_f1"
            mode = es_cfg.mode if es_cfg.enabled else "max"
            if mode == "max":
                best_epoch = max(self._epoch_history, key=lambda e: e.get(monitor.replace("val_", "val_"), 0))
            else:
                best_epoch = min(self._epoch_history, key=lambda e: e.get(monitor.replace("val_", "val_"), float("inf")))

        metrics = {
            "total_epochs": len(self._epoch_history),
            "total_time_seconds": round(total_time, 2),
            "best_epoch": best_epoch,
            "final_epoch": self._epoch_history[-1] if self._epoch_history else {},
            "history": self._epoch_history,
        }

        with open(metrics_path, "w") as f:
            json.dump(metrics, f, indent=2, ensure_ascii=False)
        logger.info("Metrics saved to %s", metrics_path)

    def _save_checkpoint(self, name: str) -> None:
        out_dir = Path(self.cfg.project.get("output_dir", "./outputs"))
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"checkpoint_{name}.pt"
        torch.save(
            {
                "model_state_dict": self.model.state_dict(),
                "optimizer_state_dict": self.optimizer.state_dict(),
                "config": self.cfg,
            },
            path,
        )
        logger.info("Checkpoint saved: %s", path)

    def _load_checkpoint(self, path: str) -> None:
        ckpt = torch.load(path, map_location=self.device)
        self.model.load_state_dict(ckpt["model_state_dict"])
        if "optimizer_state_dict" in ckpt:
            self.optimizer.load_state_dict(ckpt["optimizer_state_dict"])
