"""Training configuration and management service."""
from __future__ import annotations

import yaml
from pathlib import Path


def generate_hydra_config(
    project_name: str,
    num_classes: int,
    task_type: str,
    data_file: str,
    image_root: str,
    config: dict,
) -> dict:
    """Generate a complete Hydra training config."""
    return {
        "defaults": [
            {"model": config.get("model_backbone", "mobilenet_v3_large")},
            {"optimizer": config.get("optimizer", "adamw")},
            {"scheduler": config.get("scheduler", "cosine_annealing")},
            {"augmentation": config.get("augmentation", "standard")},
            {"trainer": "default"},
            "_self_",
        ],
        "project": {
            "name": project_name,
            "output_dir": "./outputs",
            "seed": 42,
        },
        "model": {
            "backbone": config.get("model_backbone", "mobilenet_v3_large"),
            "pretrained": config.get("pretrained", True),
            "freeze_backbone": config.get("freeze_backbone", False),
            "head": {
                "type": "custom",
                "hidden_dims": config.get("head_hidden_dims", [512, 256]),
                "dropout": config.get("head_dropout", 0.3),
                "batch_norm": True,
            },
        },
        "optimizer": {
            "name": config.get("optimizer", "adamw"),
            "lr": config.get("lr", 0.001),
            "weight_decay": config.get("weight_decay", 0.01),
            "discriminative_lr": {
                "enabled": config.get("discriminative_lr", True),
                "backbone_lr_factor": config.get("backbone_lr_factor", 0.1),
            },
        },
        "trainer": {
            "epochs": config.get("epochs", 100),
            "batch_size": config.get("batch_size", 32),
            "num_workers": 4,
            "device": "auto",
            "mixed_precision": True,
            "early_stopping": {
                "enabled": True,
                "patience": config.get("early_stopping_patience", 15),
                "monitor": "val_f1",
                "mode": "max",
            },
            "checkpointing": {
                "save_best": True,
                "save_last": True,
                "monitor": "val_f1",
            },
        },
        "dataset": {
            "data_file": data_file,
            "image_root": image_root,
            "num_classes": num_classes,
            "task_type": task_type,
            "class_weights": "auto",
        },
    }


def export_training_package(
    output_dir: str,
    config: dict,
    project_name: str,
) -> str:
    """Export a self-contained training package."""
    pkg_dir = Path(output_dir) / f"training_package_{project_name}"
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # Write config
    config_path = pkg_dir / "config.yaml"
    with open(config_path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True)

    # Write train script
    train_sh = pkg_dir / "train.sh"
    train_sh.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        'cd "$SCRIPT_DIR"\n'
        "echo '=== GCF Training Package ==='\n"
        "echo 'Config: config.yaml'\n"
        f"python -m src.trainer.trainer --config-path=\"$SCRIPT_DIR\" --config-name=config\n"
    )
    train_sh.chmod(0o755)

    # Write README
    readme = pkg_dir / "README.md"
    readme.write_text(
        f"# Training Package: {project_name}\n\n"
        "## Usage\n\n"
        "```bash\n./train.sh\n```\n\n"
        "Or manually:\n\n"
        "```bash\npython train.py --config-path=. --config-name=config\n```\n"
    )

    return str(pkg_dir)
