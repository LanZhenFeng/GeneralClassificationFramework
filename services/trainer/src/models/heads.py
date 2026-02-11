"""Classification head modules for GCF."""
from typing import Optional, Sequence

import torch
import torch.nn as nn


class SimpleHead(nn.Module):
    """Simple linear classification head."""

    def __init__(
        self,
        in_features: int,
        num_classes: int,
        task_type: str = "multiclass",
    ) -> None:
        super().__init__()
        self.task_type = task_type
        out_dim = 1 if task_type == "binary" else num_classes
        self.fc = nn.Linear(in_features, out_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(x)


class CustomHead(nn.Module):
    """Custom head with configurable hidden layers, BN, Dropout, ReLU."""

    def __init__(
        self,
        in_features: int,
        num_classes: int,
        hidden_dims: Sequence[int] = (512, 256),
        dropout: float = 0.3,
        batch_norm: bool = True,
        task_type: str = "multiclass",
    ) -> None:
        super().__init__()
        self.task_type = task_type
        out_dim = 1 if task_type == "binary" else num_classes

        layers: list[nn.Module] = []
        prev_dim = in_features
        for h_dim in hidden_dims:
            layers.append(nn.Linear(prev_dim, h_dim))
            if batch_norm:
                layers.append(nn.BatchNorm1d(h_dim))
            layers.append(nn.ReLU(inplace=True))
            layers.append(nn.Dropout(dropout))
            prev_dim = h_dim
        layers.append(nn.Linear(prev_dim, out_dim))
        self.head = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(x)


def build_head(
    head_type: str,
    in_features: int,
    num_classes: int,
    hidden_dims: Optional[Sequence[int]] = None,
    dropout: float = 0.3,
    batch_norm: bool = True,
    task_type: str = "multiclass",
) -> nn.Module:
    """Build a classification head from config."""
    if head_type == "simple":
        return SimpleHead(in_features, num_classes, task_type)
    if head_type == "custom":
        dims = hidden_dims or [512, 256]
        return CustomHead(
            in_features, num_classes, dims, dropout, batch_norm, task_type
        )
    raise ValueError(f"Unknown head type: {head_type}")
