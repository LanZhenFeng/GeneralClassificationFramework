"""GCF Inference Entry Point."""
import hydra
from omegaconf import DictConfig


@hydra.main(version_base=None, config_path="src/configs", config_name="inference")
def main(cfg: DictConfig) -> None:
    """Main inference function."""
    from src.inference.engine import InferenceEngine
    engine = InferenceEngine(cfg)
    engine.run()


if __name__ == "__main__":
    main()
