"""GCF Training Entry Point - Hydra-based configuration."""
import hydra
from omegaconf import DictConfig


@hydra.main(version_base=None, config_path="src/configs", config_name="train")
def main(cfg: DictConfig) -> None:
    """Main training function."""
    from src.trainer.trainer import Trainer
    trainer = Trainer(cfg)
    trainer.train()


if __name__ == "__main__":
    main()
