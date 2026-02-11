"""Metrics computation for GCF classification."""
from typing import Optional, Union

import numpy as np
import torch
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


class ClassificationMetrics:
    """Compute accuracy, precision, recall, f1, auc for classification."""

    def __init__(
        self,
        task_type: str = "multiclass",
        num_classes: Optional[int] = None,
        average: str = "macro",
    ) -> None:
        self.task_type = task_type
        self.num_classes = num_classes
        self.average = average

    def compute(
        self,
        preds: Union[torch.Tensor, np.ndarray],
        labels: Union[torch.Tensor, np.ndarray],
        probs: Optional[Union[torch.Tensor, np.ndarray]] = None,
    ) -> dict[str, float]:
        """Return dict of metric name -> value."""
        preds_np = preds.cpu().numpy() if isinstance(preds, torch.Tensor) else preds
        labels_np = labels.cpu().numpy() if isinstance(labels, torch.Tensor) else labels
        preds_np = preds_np.squeeze()
        labels_np = labels_np.squeeze()
        probs_np = None
        if probs is not None:
            probs_np = probs.cpu().numpy() if isinstance(probs, torch.Tensor) else probs
            probs_np = probs_np.squeeze()
        else:
            p = torch.tensor(preds_np)
            if self.task_type == "binary":
                probs_np = torch.sigmoid(p).numpy()
            elif preds_np.ndim > 1:
                probs_np = torch.softmax(p, dim=-1).numpy()

        out: dict[str, float] = {}
        avg = self.average
        if self.task_type == "binary":
            preds_bin = (preds_np > 0.5).astype(int)
            out["accuracy"] = float(accuracy_score(labels_np, preds_bin))
            out["precision"] = float(precision_score(labels_np, preds_bin, zero_division=0))
            out["recall"] = float(recall_score(labels_np, preds_bin, zero_division=0))
            out["f1"] = float(f1_score(labels_np, preds_bin, zero_division=0))
            if probs_np is not None and len(np.unique(labels_np)) > 1:
                try:
                    out["auc"] = float(roc_auc_score(labels_np, probs_np))
                except Exception:
                    out["auc"] = 0.0
        elif self.task_type == "multiclass":
            preds_cls = preds_np.argmax(axis=1) if preds_np.ndim > 1 else preds_np
            out["accuracy"] = float(accuracy_score(labels_np, preds_cls))
            out["precision"] = float(precision_score(labels_np, preds_cls, average=avg, zero_division=0))
            out["recall"] = float(recall_score(labels_np, preds_cls, average=avg, zero_division=0))
            out["f1"] = float(f1_score(labels_np, preds_cls, average=avg, zero_division=0))
            if probs_np is not None and len(np.unique(labels_np)) > 1:
                try:
                    out["auc"] = float(roc_auc_score(labels_np, probs_np, multi_class="ovr", average=avg))
                except Exception:
                    out["auc"] = 0.0
        else:  # multilabel
            preds_bin = (preds_np > 0.5).astype(int)
            out["accuracy"] = float(accuracy_score(labels_np, preds_bin))
            out["precision"] = float(precision_score(labels_np, preds_bin, average=avg, zero_division=0))
            out["recall"] = float(recall_score(labels_np, preds_bin, average=avg, zero_division=0))
            out["f1"] = float(f1_score(labels_np, preds_bin, average=avg, zero_division=0))
            if probs_np is not None:
                try:
                    out["auc"] = float(roc_auc_score(labels_np, probs_np, average=avg))
                except Exception:
                    out["auc"] = 0.0
        return out
