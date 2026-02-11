"""Transform builder for GCF."""
from typing import Any, List, Union

from torchvision import transforms
from omegaconf import DictConfig, ListConfig, OmegaConf


def _build_single_transform(name: str, params: dict[str, Any]) -> Any:
    """Build a single transform from name and params."""
    p = dict(params) if params else {}
    if name == "RandomResizedCrop":
        size = p.pop("size", 224)
        scale = p.pop("scale", [0.8, 1.0])
        return transforms.RandomResizedCrop(size, scale=tuple(scale), **p)
    if name == "RandomHorizontalFlip":
        return transforms.RandomHorizontalFlip(p=p.pop("p", 0.5))
    if name == "ColorJitter":
        return transforms.ColorJitter(
            brightness=p.pop("brightness", 0.2),
            contrast=p.pop("contrast", 0.2),
            saturation=p.pop("saturation", 0.1),
            hue=p.pop("hue", 0.05),
        )
    if name == "RandomRotation":
        return transforms.RandomRotation(degrees=p.pop("degrees", 15), **p)
    if name == "ToTensor":
        return transforms.ToTensor()
    if name == "Normalize":
        mean = p.pop("mean", [0.485, 0.456, 0.406])
        std = p.pop("std", [0.229, 0.224, 0.225])
        return transforms.Normalize(mean=mean, std=std)
    if name == "Resize":
        size = p.pop("size", 256)
        return transforms.Resize(size, **p)
    if name == "CenterCrop":
        size = p.pop("size", 224)
        return transforms.CenterCrop(size, **p)
    if name == "RandomAffine":
        return transforms.RandomAffine(**p)
    if name == "RandomPerspective":
        return transforms.RandomPerspective(**p)
    if name == "GaussianBlur":
        return transforms.GaussianBlur(**p)
    if name == "RandomErasing":
        return transforms.RandomErasing(**p)
    raise ValueError(f"Unknown transform: {name}")


def build_transforms(
    augmentation_config: Union[DictConfig, dict],
    split: str = "train",
) -> transforms.Compose:
    """Build a Compose pipeline from augmentation config."""
    cfg = OmegaConf.to_container(augmentation_config, resolve=True) if isinstance(augmentation_config, (DictConfig, ListConfig)) else augmentation_config
    cfg = cfg or {}
    items: List[Union[DictConfig, dict]] = cfg.get(split, [])
    if isinstance(items, (list, ListConfig)):
        tf_list = []
        for item in items:
            d = dict(item)
            name = d.pop("name")
            params = d.pop("params", {})
            tf_list.append(_build_single_transform(name, params))
        return transforms.Compose(tf_list)
    return transforms.Compose([])
