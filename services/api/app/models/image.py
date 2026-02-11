"""DataSource, Image, ImageHash, ImageEmbedding, DedupGroup, and DedupGroupMember models."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.annotation import Annotation
    from app.models.project import Project


class DataSource(TimestampMixin, Base):
    """Data source for importing images into a project."""

    __tablename__ = "data_sources"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # directory|jsonl|manual
    source_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    field_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    total_images: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )  # pending|importing|completed|failed

    project: Mapped["Project"] = relationship("Project", back_populates="data_sources")
    images: Mapped[list["Image"]] = relationship(
        "Image",
        back_populates="data_source",
        foreign_keys="Image.source_id",
    )


class Image(TimestampMixin, Base):
    """Image record within a project."""

    __tablename__ = "images"

    __table_args__ = (
        Index("ix_images_project_id", "project_id"),
        Index("ix_images_md5_hash", "md5_hash"),
        Index("ix_images_status", "status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    original_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    managed_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    md5_hash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="unlabeled",
        nullable=False,
    )  # unlabeled|labeled|ignored

    project: Mapped["Project"] = relationship("Project", back_populates="images")
    data_source: Mapped["DataSource | None"] = relationship(
        "DataSource",
        back_populates="images",
        foreign_keys=[source_id],
    )


class ImageHash(TimestampMixin, Base):
    """Perceptual hash for an image (phash, dhash, ahash, whash)."""

    __tablename__ = "image_hashes"

    __table_args__ = (
        Index("uq_image_hashes_image_id_hash_type", "image_id", "hash_type", unique=True),
    )

    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    hash_type: Mapped[str] = mapped_column(String(20), nullable=False)  # phash|dhash|ahash|whash
    hash_value: Mapped[str] = mapped_column(String(64), nullable=False)


class ImageEmbedding(Base):
    """Embedding vector for an image from a specific model."""

    __tablename__ = "image_embeddings"

    __table_args__ = (
        Index("uq_image_embeddings_image_id_model_name", "image_id", "model_name", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    embedding: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class DedupGroup(TimestampMixin, Base):
    """Group of duplicate images identified by hash or embedding."""

    __tablename__ = "dedup_groups"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    group_type: Mapped[str] = mapped_column(String(20), nullable=False)  # hash|embedding
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # pending|reviewed|resolved


class DedupGroupMember(Base):
    """Member of a deduplication group."""

    __tablename__ = "dedup_group_members"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dedup_groups.id", ondelete="CASCADE"),
        nullable=False,
    )
    image_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # the one to keep
