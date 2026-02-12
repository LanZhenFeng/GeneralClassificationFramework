"""Training and dataset schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


# --- Dataset ---
class DatasetCreate(BaseModel):
    name: str = Field(..., max_length=255)
    dataset_type: str = "train"  # train|test
    image_ids: list[UUID] | None = None  # specific images to include
    sample_count: int | None = None  # random sample from pool
    sample_strategy: str = "random"  # random|stratified


class DatasetResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    dataset_type: str
    version: int
    parent_id: UUID | None
    stats: dict | None
    image_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class DatasetSplitRequest(BaseModel):
    train_ratio: float = 0.85
    seed: int = 42
    stratified: bool = True


# --- Dataset Snapshot ---
class DatasetSnapshotResponse(BaseModel):
    id: UUID
    dataset_id: UUID
    experiment_id: UUID | None
    version_tag: str
    al_iteration: int
    total_images: int
    labeled_images: int
    class_distribution: dict | None
    manifest_path: str | None
    notes: str | None
    # P0 新字段
    train_count: int = 0
    val_count: int = 0
    test_count: int = 0
    split_seed: int | None = None
    created_by: str = "training"
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


# --- Experiment ---
class ExperimentCreate(BaseModel):
    name: str = Field(..., max_length=255)
    dataset_id: UUID | None = None
    hydra_config: dict[str, Any] | None = None


class ExperimentResponse(BaseModel):
    id: UUID
    project_id: UUID
    dataset_id: UUID | None
    # P0: 补全溯源字段
    test_dataset_id: UUID | None = None
    train_snapshot_id: UUID | None = None
    test_snapshot_id: UUID | None = None
    split_seed: int | None = None
    full_config: dict | None = None

    name: str
    hydra_config: dict | None
    status: str
    metrics: dict | None
    output_dir: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ExperimentUpdate(BaseModel):
    status: str | None = None
    metrics: dict | None = None
    output_dir: str | None = None


class TrainingConfigGenerate(BaseModel):
    """Generate a Hydra training config."""

    model_backbone: str = "mobilenet_v3_large"
    pretrained: bool = True
    freeze_backbone: bool = False
    head_hidden_dims: list[int] = [512, 256]
    head_dropout: float = 0.3
    optimizer: str = "adamw"
    lr: float = 0.001
    weight_decay: float = 0.01
    discriminative_lr: bool = True
    backbone_lr_factor: float = 0.1
    scheduler: str = "cosine_annealing"
    epochs: int = 100
    batch_size: int = 32
    early_stopping_patience: int = 15
    augmentation: str = "standard"


# --- Model Checkpoint ---
class DiscoverModelsRequest(BaseModel):
    output_dir: str


class ModelCheckpointResponse(BaseModel):
    id: UUID
    experiment_id: UUID
    checkpoint_type: str
    file_path: str
    metrics: dict | None
    is_registered: bool
    is_exported_onnx: bool
    onnx_path: str | None
    # P0: 模型可识别性
    name: str | None = None
    description: str | None = None
    lifecycle_stage: str = "discovered"
    file_checksum: str | None = None
    created_at: datetime
    # 关联上下文（由 list API 填充，ORM 无对应字段）
    experiment_name: str | None = None
    experiment_status: str | None = None
    dataset_name: str | None = None

    model_config = {"from_attributes": True}


# --- Inference ---
class InferenceRequest(BaseModel):
    model_id: UUID
    dataset_id: UUID | None = None
    image_ids: list[UUID] | None = None
    batch_size: int = 64
