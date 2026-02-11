"""Loss function registry for GCF."""
from typing import Optional, Union

import torch
import torch.nn as nn
import torch.nn.functional as F


def get_loss_fn(
    task_type: str,
    num_classes: Optional[int] = None,
    class_weights: Optional[Union[str, list[float], torch.Tensor]] = None,
) -> nn.Module:
    """Create loss function for binary, multiclass, or multilabel tasks."""
    weight = None
    if class_weights is not None and class_weights != "auto":
        # "auto" means let the trainer compute weights later; skip for now
        if isinstance(class_weights, torch.Tensor):
            weight = class_weights
        elif isinstance(class_weights, (list, tuple)):
            weight = torch.tensor(class_weights, dtype=torch.float32)
        # else: ignore unrecognized types (e.g. other strings)
    if task_type == "binary":
        return nn.BCEWithLogitsLoss(pos_weight=weight)
    if task_type == "multiclass":
        return nn.CrossEntropyLoss(weight=weight)
    if task_type == "multilabel":
        return nn.BCEWithLogitsLoss(pos_weight=weight)
    raise ValueError(f"Unknown task_type: {task_type}")
