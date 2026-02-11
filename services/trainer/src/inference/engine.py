"""Inference engine for batch prediction."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import torch
from omegaconf import DictConfig
from torch.utils.data import DataLoader

from src.datasets.classification_dataset import ClassificationDataset
from src.models.classifier import ClassificationModel
from src.transforms import build_transforms
from src.utils import get_device

logger = logging.getLogger(__name__)


class InferenceEngine:
    """Batch inference engine supporting PyTorch and ONNX models."""

    def __init__(self, cfg: DictConfig | None = None):
        self.cfg = cfg
        self.device = get_device(cfg.get("device", "auto") if cfg else "auto")
        self.model = None
        self.ort_session = None

    def load_pytorch_model(
        self,
        checkpoint_path: str,
        backbone: str = "mobilenet_v3_large",
        num_classes: int = 2,
        task_type: str = "multiclass",
        head_config: dict | None = None,
    ) -> None:
        """Load a PyTorch model from checkpoint."""
        self.model = ClassificationModel(
            backbone=backbone,
            num_classes=num_classes,
            pretrained=False,
            task_type=task_type,
            head_config=head_config,
        )
        state_dict = torch.load(checkpoint_path, map_location=self.device, weights_only=True)
        if "model_state_dict" in state_dict:
            state_dict = state_dict["model_state_dict"]
        self.model.load_state_dict(state_dict)
        self.model.to(self.device)
        self.model.eval()

    def load_onnx_model(self, onnx_path: str) -> None:
        """Load an ONNX model."""
        import onnxruntime as ort

        self.ort_session = ort.InferenceSession(onnx_path)

    @torch.no_grad()
    def predict_batch(
        self,
        images: torch.Tensor,
    ) -> np.ndarray:
        """Run prediction on a batch of images. Returns probabilities."""
        if self.model is not None:
            images = images.to(self.device)
            logits = self.model(images)
            if self.model.task_type in ("binary", "multilabel"):
                probs = torch.sigmoid(logits)
            else:
                probs = torch.softmax(logits, dim=1)
            return probs.cpu().numpy()
        elif self.ort_session is not None:
            output = self.ort_session.run(None, {"input": images.numpy()})[0]
            # Apply softmax/sigmoid
            if output.shape[1] == 1:
                probs = 1 / (1 + np.exp(-output))
            else:
                exp = np.exp(output - np.max(output, axis=1, keepdims=True))
                probs = exp / exp.sum(axis=1, keepdims=True)
            return probs
        else:
            raise RuntimeError("No model loaded")

    def predict_dataset(
        self,
        data_file: str,
        image_root: str = "",
        batch_size: int = 64,
        num_workers: int = 4,
        task_type: str = "multiclass",
    ) -> dict[str, Any]:
        """Run inference on a dataset file. Returns predictions dict."""
        aug_cfg = self.cfg.get("augmentation") if self.cfg else None
        if aug_cfg is None:
            aug_cfg = {
                "val": [
                    {"name": "Resize", "params": {"size": 256}},
                    {"name": "CenterCrop", "params": {"size": 224}},
                    {"name": "ToTensor", "params": {}},
                    {
                        "name": "Normalize",
                        "params": {
                            "mean": [0.485, 0.456, 0.406],
                            "std": [0.229, 0.224, 0.225],
                        },
                    },
                ]
            }
        transforms = build_transforms(aug_cfg, split="val")
        dataset = ClassificationDataset(
            data_file=data_file,
            image_root=image_root or Path(data_file).parent,
            transform=transforms,
            task_type=task_type,
        )
        dataloader = DataLoader(
            dataset,
            batch_size=batch_size,
            num_workers=num_workers,
            shuffle=False,
        )

        all_probs = []
        all_paths = []

        for batch in dataloader:
            images = batch[0]
            paths = batch[2] if len(batch) > 2 else []
            probs = self.predict_batch(images)
            all_probs.append(probs)
            all_paths.extend(paths)

        all_probs = np.concatenate(all_probs, axis=0)

        return {
            "probabilities": all_probs,
            "paths": all_paths,
            "predicted_labels": np.argmax(all_probs, axis=1).tolist(),
            "confidences": np.max(all_probs, axis=1).tolist(),
        }

    def run(self) -> None:
        """Run inference from Hydra config."""
        if self.cfg is None:
            raise RuntimeError("No config provided")

        self.load_pytorch_model(
            checkpoint_path=self.cfg.model_checkpoint,
            backbone=self.cfg.model.backbone,
            num_classes=self.cfg.get("num_classes", 2),
            task_type=self.cfg.get("task_type", "multiclass"),
        )

        results = self.predict_dataset(
            data_file=self.cfg.data_file,
            image_root=self.cfg.get("image_root", ""),
            batch_size=self.cfg.get("batch_size", 64),
            num_workers=self.cfg.get("num_workers", 4),
            task_type=self.cfg.get("task_type", "multiclass"),
        )

        if self.cfg.get("output_file"):
            import json

            output = {
                "predictions": [
                    {"path": p, "label": int(l), "confidence": float(c)}
                    for p, l, c in zip(
                        results["paths"],
                        results["predicted_labels"],
                        results["confidences"],
                    )
                ]
            }
            Path(self.cfg.output_file).parent.mkdir(parents=True, exist_ok=True)
            with open(self.cfg.output_file, "w") as f:
                json.dump(output, f, indent=2)
            logger.info("Saved predictions to %s", self.cfg.output_file)
