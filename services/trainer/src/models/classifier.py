"""Classification model with configurable backbone and head."""
from typing import Any, Iterator, Optional

import torch
import torch.nn as nn
from omegaconf import DictConfig

from src.models.heads import build_head


def _get_backbone(
    backbone: str,
    pretrained: bool,
) -> tuple[nn.Module, int]:
    """Load backbone from torchvision and return (model, num_features)."""
    if backbone == "mobilenet_v2":
        from torchvision.models import mobilenet_v2
        m = mobilenet_v2(weights="DEFAULT" if pretrained else None)
        m.classifier = nn.Identity()
        return m, 1280
    if backbone == "mobilenet_v3_small":
        from torchvision.models import mobilenet_v3_small
        m = mobilenet_v3_small(weights="DEFAULT" if pretrained else None)
        m.classifier = nn.Identity()
        return m, 576
    if backbone == "mobilenet_v3_large":
        from torchvision.models import mobilenet_v3_large
        m = mobilenet_v3_large(weights="DEFAULT" if pretrained else None)
        m.classifier = nn.Identity()
        return m, 960
    raise ValueError(f"Unknown backbone: {backbone}")


class ClassificationModel(nn.Module):
    """Classification model with backbone and custom head."""

    def __init__(
        self,
        backbone: str,
        num_classes: int,
        pretrained: bool = True,
        head_config: Optional[DictConfig] = None,
        task_type: str = "multiclass",
        freeze_backbone: bool = False,
        freeze_layers_until: Optional[int] = None,
    ) -> None:
        super().__init__()
        self.task_type = task_type
        self.backbone, in_features = _get_backbone(backbone, pretrained)
        head_cfg = head_config or {}
        self.head = build_head(
            head_type=head_cfg.get("type", "custom"),
            in_features=in_features,
            num_classes=num_classes,
            hidden_dims=head_cfg.get("hidden_dims", [512, 256]),
            dropout=head_cfg.get("dropout", 0.3),
            batch_norm=head_cfg.get("batch_norm", True),
            task_type=task_type,
        )
        if freeze_backbone:
            for p in self.backbone.parameters():
                p.requires_grad = False
        elif freeze_layers_until is not None:
            for i, (n, p) in enumerate(self.backbone.named_parameters()):
                if i < freeze_layers_until:
                    p.requires_grad = False

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        features = self.backbone(x)
        return self.head(features)

    def get_backbone_params(self) -> Iterator[torch.nn.Parameter]:
        """Parameters for discriminative LR (lower LR)."""
        return self.backbone.parameters()

    def get_head_params(self) -> Iterator[torch.nn.Parameter]:
        """Parameters for discriminative LR (higher LR)."""
        return self.head.parameters()
