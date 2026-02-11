# GCF Trainer — PyTorch Training Service

PyTorch-based training service with Hydra configuration management.

## Stack

- **Framework**: PyTorch 2.x + torchvision
- **Config**: Hydra + OmegaConf
- **Models**: MobileNet V2, MobileNet V3 (small/large)
- **Export**: ONNX
- **AL Strategies**: Uncertainty, Diversity, BADGE

## Usage

### Direct Training

```bash
cd services/trainer
python train.py model=mobilenet_v3_large optimizer=adamw trainer.epochs=50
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
├── model/
│   ├── mobilenet_v2.yaml
│   ├── mobilenet_v3_large.yaml   # Default
│   └── mobilenet_v3_small.yaml
├── optimizer/
│   ├── adamw.yaml          # Default
│   └── sgd.yaml
├── scheduler/
│   ├── cosine_annealing.yaml
│   └── step_lr.yaml
├── augmentation/
│   ├── standard.yaml       # Default
│   └── aggressive.yaml
└── export/
    └── onnx.yaml
```

### Override Examples

```bash
# Change model
python train.py model=mobilenet_v2

# Adjust learning rate
python train.py optimizer.lr=0.001

# More epochs with aggressive augmentation
python train.py trainer.epochs=100 augmentation=aggressive

# Export to ONNX after training
python train.py export=onnx
```

## Structure

```
src/
├── configs/              # Hydra YAML configs
├── models/
│   └── classifier.py     # ClassificationModel (backbone + head)
├── datasets/
│   └── classification_dataset.py  # JSONL manifest dataset
├── trainer/
│   └── trainer.py        # Training loop, early stopping, metrics
├── active_learning/
│   └── strategies/       # AL sampling strategies
├── transforms/           # Data augmentation pipelines
├── metrics/              # Metric computation
├── inference/            # Batch inference
├── loss/                 # Loss functions
├── export/               # ONNX export
└── utils/                # Device detection, logging
```

## Supported Tasks

- Binary classification
- Multiclass classification
- Multilabel classification

## Device Support

- CUDA (NVIDIA GPU)
- MPS (Apple Silicon GPU)
- CPU (fallback)
