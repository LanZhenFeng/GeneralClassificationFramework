"""ONNX model export with validation."""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

logger = logging.getLogger(__name__)


def export_to_onnx(
    model: nn.Module,
    output_path: str,
    input_size: tuple[int, ...] = (1, 3, 224, 224),
    opset_version: int = 17,
    dynamic_axes: dict | None = None,
    device: str = "cpu",
) -> str:
    """Export PyTorch model to ONNX format.

    Args:
        model: The PyTorch model to export.
        output_path: Path to save the .onnx file.
        input_size: Input tensor shape (batch, channels, height, width).
        opset_version: ONNX opset version.
        dynamic_axes: Dynamic axes for variable batch size.
        device: Device for export.

    Returns:
        Path to the exported ONNX file.
    """
    model.eval()
    model = model.to(device)

    dummy_input = torch.randn(*input_size, device=device)

    if dynamic_axes is None:
        dynamic_axes = {
            "input": {0: "batch_size"},
            "output": {0: "batch_size"},
        }

    output_path = str(Path(output_path).with_suffix(".onnx"))
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    torch.onnx.export(
        model,
        dummy_input,
        output_path,
        input_names=["input"],
        output_names=["output"],
        dynamic_axes=dynamic_axes,
        opset_version=opset_version,
        do_constant_folding=True,
    )

    logger.info("Exported ONNX model to %s", output_path)
    return output_path


def verify_onnx(
    pytorch_model: nn.Module,
    onnx_path: str,
    input_size: tuple[int, ...] = (1, 3, 224, 224),
    atol: float = 1e-5,
) -> bool:
    """Verify ONNX model produces same outputs as PyTorch model."""
    import onnx
    import onnxruntime as ort

    # Check model is valid
    onnx_model = onnx.load(onnx_path)
    onnx.checker.check_model(onnx_model)

    # Compare outputs
    pytorch_model.eval()
    dummy = torch.randn(*input_size)

    with torch.no_grad():
        pt_output = pytorch_model(dummy).numpy()

    ort_session = ort.InferenceSession(onnx_path)
    ort_output = ort_session.run(None, {"input": dummy.numpy()})[0]

    max_diff = np.max(np.abs(pt_output - ort_output))
    is_close = max_diff < atol

    logger.info("ONNX verification: max_diff=%.6f, passed=%s", max_diff, is_close)
    return is_close
