"""Import all models for Alembic discovery."""

from app.models.base import Base, TimestampMixin
from app.models.project import Label, Project
from app.models.image import (
    DataSource,
    DedupGroup,
    DedupGroupMember,
    Image,
    ImageEmbedding,
    ImageHash,
)
from app.models.annotation import Annotation
from app.models.dataset import Dataset, DatasetImage, DatasetSnapshot
from app.models.experiment import EvaluationRun, Experiment, ModelCheckpoint, ModelVersion, RegisteredModel, TrainingConfigTemplate
from app.models.prediction import Prediction
from app.models.active_learning import (
    ALIteration,
    ALSession,
    AnnotationQueue,
    AnnotationQueueItem,
)

__all__ = [
    "Base",
    "TimestampMixin",
    "Project",
    "Label",
    "DataSource",
    "Image",
    "ImageHash",
    "ImageEmbedding",
    "DedupGroup",
    "DedupGroupMember",
    "Annotation",
    "Dataset",
    "DatasetImage",
    "Experiment",
    "ModelCheckpoint",
    "RegisteredModel",
    "ModelVersion",
    "TrainingConfigTemplate",
    "EvaluationRun",
    "Prediction",
    "ALSession",
    "ALIteration",
    "AnnotationQueue",
    "AnnotationQueueItem",
]
