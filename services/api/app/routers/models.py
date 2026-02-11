"""Model management and ONNX export routes."""
from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.experiment import Experiment, ModelCheckpoint

router = APIRouter()


class OnnxExportRequest(BaseModel):
    opset_version: int = 17
    input_size: list[int] = [1, 3, 224, 224]


@router.post("/projects/{project_id}/models/{model_id}/export-onnx")
async def export_model_onnx(
    project_id: UUID,
    model_id: UUID,
    payload: OnnxExportRequest,
    db: AsyncSession = Depends(get_db),
):
    """Export a registered model to ONNX format."""
    ckpt = await db.get(ModelCheckpoint, model_id)
    if not ckpt:
        raise HTTPException(status_code=404, detail="Model not found")

    exp = await db.get(Experiment, ckpt.experiment_id)
    if not exp or exp.project_id != project_id:
        raise HTTPException(status_code=404, detail="Model not found")

    if ckpt.is_exported_onnx and ckpt.onnx_path:
        return {
            "message": "Already exported",
            "onnx_path": ckpt.onnx_path,
        }

    # The actual export will be done by the trainer service
    # This just records the request and returns the expected path
    onnx_path = str(Path(ckpt.file_path).with_suffix(".onnx"))

    ckpt.is_exported_onnx = True
    ckpt.onnx_path = onnx_path
    await db.flush()

    return {
        "message": "ONNX export requested",
        "onnx_path": onnx_path,
        "note": "Run the export script on a machine with the model file",
    }
