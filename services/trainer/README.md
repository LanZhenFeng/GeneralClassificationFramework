# GCF Trainer — PyTorch Training Service

PyTorch-based training service with Hydra configuration management.

## Stack

- **Framework**: PyTorch 2.x + torchvision
- **Config**: Hydra + OmegaConf
- **Models**: MobileNet V2, MobileNet V3 (small/large)
- **Features**: Mixed precision (AMP), early stopping, discriminative learning rates

## Usage

### Direct Training

```bash
cd services/trainer
python train.py model=mobilenet_v3_large optimizer=adamw trainer.epochs=50
```

### Inference

```bash
python inference.py checkpoint_path=/path/to/checkpoint.pt data_file=/path/to/manifest.jsonl
```

### Via API

Training is typically launched through the API/Celery task system:
1. Configure training in the web UI
2. API creates experiment record + JSONL manifest
3. Celery task executes training subprocess
4. Results (checkpoints, metrics) are saved to experiment directory

## Configuration

Hydra configs in `src/configs/`:

```
configs/
├── train.yaml              # Main config (composes others)
├── inference.yaml          # Inference config
├── model/
│   ├── mobilenet_v2.yaml
│   ├── mobilenet_v3_large.yaml   # Default
│   └── mobilenet_v3_small.yaml
├── optimizer/
│   ├── adamw.yaml          # Default (lr=0.001, discriminative LR)
│   └── sgd.yaml
├── scheduler/
│   ├── cosine_annealing.yaml  # Default
│   └── step_lr.yaml
├── augmentation/
│   ├── standard.yaml       # Default
│   └── aggressive.yaml
└── trainer/
    └── default.yaml        # Epochs, batch size, early stopping, checkpointing
```

### Override Examples

```bash
# Change model
python train.py model=mobilenet_v2

# Adjust learning rate
python train.py optimizer.lr=0.001

# More epochs with aggressive augmentation
python train.py trainer.epochs=100 augmentation=aggressive

# Freeze backbone for transfer learning
python train.py model.freeze_backbone=true
```

## Structure

```
src/
├── configs/              # Hydra YAML configs
├── models/
│   ├── classifier.py     # ClassificationModel (backbone + configurable head)
│   └── heads.py          # Classification head architectures
├── datasets/
│   └── classification_dataset.py  # CSV/JSONL manifest dataset loader
├── trainer/
│   └── trainer.py        # Training loop, early stopping, AMP, metrics
├── inference/
│   └── engine.py         # Batch inference engine
├── transforms/           # Data augmentation pipelines (from YAML)
├── metrics/              # Classification metrics (accuracy, F1, AUC)
├── loss/                 # Loss functions (BCE, CrossEntropy, class weights)
└── utils/                # Device detection, seed management
```

## Supported Tasks

- Binary classification (BCEWithLogitsLoss)
- Multiclass classification (CrossEntropyLoss)
- Multilabel classification (BCEWithLogitsLoss)

## Device Support

- CUDA (NVIDIA GPU) — with AMP mixed precision
- MPS (Apple Silicon GPU)
- CPU (fallback)

## Training Output

Each training run produces:
- `checkpoint_best.pt` — Best model by val_f1
- `checkpoint_last.pt` — Last epoch model
- `metrics.json` — Per-epoch metrics history and best results
- `training.log` — Full training log
