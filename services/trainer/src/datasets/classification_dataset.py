"""PyTorch Dataset for classification tasks."""
import csv
import json
from pathlib import Path
from typing import Any, Callable, Optional, Union

import torch
from PIL import Image
from torch.utils.data import Dataset


def _load_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(dict(row))
    return rows


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


class ClassificationDataset(Dataset[tuple[torch.Tensor, torch.Tensor, str]]):
    """Dataset for binary, multiclass, or multilabel classification."""

    def __init__(
        self,
        data_file: Union[str, Path],
        image_root: Optional[Union[str, Path]] = None,
        transform: Optional[Callable] = None,
        task_type: str = "multiclass",
        label_columns: Optional[list[str]] = None,
    ) -> None:
        self.data_file = Path(data_file)
        self.image_root = Path(image_root) if image_root else self.data_file.parent
        self.transform = transform
        self.task_type = task_type
        self.label_columns = label_columns or ["label"]
        self.samples: list[dict[str, Any]] = []
        self._load_samples()

    def _load_samples(self) -> None:
        suffix = self.data_file.suffix.lower()
        if suffix == ".csv":
            self.samples = _load_csv(self.data_file)
        elif suffix in (".jsonl", ".json"):
            self.samples = _load_jsonl(self.data_file)
        else:
            raise ValueError(f"Unsupported data file format: {suffix}")

    def _get_image_path(self, row: dict[str, Any]) -> Path:
        path = row.get("image_path") or row.get("path") or row.get("image", "")
        p = Path(path)
        if not p.is_absolute():
            p = self.image_root / p
        return p

    def _get_label(self, row: dict[str, Any]) -> torch.Tensor:
        # Prefer numeric label_id over string label name
        label_col = self.label_columns[0]
        val = row.get(label_col, None)

        # Fallback: if the primary column gives a non-numeric value, try label_id
        if val is not None and not isinstance(val, (int, float)):
            try:
                val = int(val)
            except (ValueError, TypeError):
                val = row.get("label_id", 0)

        if val is None:
            val = row.get("label_id", 0)

        if self.task_type == "binary":
            return torch.tensor(int(val), dtype=torch.float32).unsqueeze(0)
        if self.task_type == "multiclass":
            return torch.tensor(int(val), dtype=torch.long)
        # multilabel
        vals = []
        for c in self.label_columns:
            v = row.get(c, 0)
            if not isinstance(v, (int, float)):
                try:
                    v = int(v)
                except (ValueError, TypeError):
                    v = 0
            vals.append(int(v))
        return torch.tensor(vals, dtype=torch.float32)

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(
        self, idx: int
    ) -> tuple[torch.Tensor, torch.Tensor, str]:
        row = self.samples[idx]
        img_path = self._get_image_path(row)
        img = Image.open(img_path).convert("RGB")
        label = self._get_label(row)
        if self.transform:
            img = self.transform(img)
        return img, label, str(img_path)
