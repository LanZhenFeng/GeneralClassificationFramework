"""Data import service - handles directory scanning, JSONL import, validation."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from pathlib import Path
from uuid import UUID, uuid4

from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.image import DataSource, Image

logger = logging.getLogger(__name__)
settings = get_settings()

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"}


def _compute_md5(file_path: str, chunk_size: int = 8192) -> str:
    """Compute MD5 hash of a file."""
    h = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def _get_image_info(file_path: str) -> dict:
    """Extract image metadata using PIL."""
    try:
        with PILImage.open(file_path) as img:
            return {
                "width": img.width,
                "height": img.height,
                "format": img.format.lower() if img.format else None,
            }
    except Exception:
        return {"width": None, "height": None, "format": None}


def _is_valid_image(file_path: str) -> bool:
    """Check if file is a valid image."""
    try:
        with PILImage.open(file_path) as img:
            img.verify()
        return True
    except Exception:
        return False


def _scan_directory(
    dir_path: str,
    recursive: bool = True,
    glob_pattern: str = "*",
) -> list[str]:
    """Scan directory for image files."""
    path = Path(dir_path)
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Directory not found: {dir_path}")

    files = []
    if recursive:
        for p in path.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
                files.append(str(p.resolve()))
    else:
        for p in path.iterdir():
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
                files.append(str(p.resolve()))

    return sorted(files)


async def import_from_directory(
    db: AsyncSession,
    project_id: UUID,
    source: DataSource,
) -> int:
    """Import images from a directory. Returns count of imported images."""
    source_path = source.source_path
    if not source_path:
        raise ValueError("source_path is required for directory import")

    field_mapping = source.field_mapping or {}
    recursive = field_mapping.get("recursive", True)
    copy_files = field_mapping.get("copy_files", False)

    source.status = "importing"
    await db.flush()

    try:
        files = _scan_directory(source_path, recursive=recursive)

        # Get existing MD5 hashes in this project to skip duplicates
        result = await db.execute(
            select(Image.md5_hash).where(
                Image.project_id == project_id,
                Image.md5_hash.isnot(None),
            )
        )
        existing_hashes = set(r[0] for r in result.all())

        imported = 0
        for file_path in files:
            if not _is_valid_image(file_path):
                logger.warning("Skipping invalid image: %s", file_path)
                continue

            md5 = _compute_md5(file_path)
            if md5 in existing_hashes:
                logger.debug("Skipping duplicate (MD5): %s", file_path)
                continue

            info = _get_image_info(file_path)
            file_stat = os.stat(file_path)

            # Optional: copy to managed storage
            managed_path = None
            if copy_files:
                managed_dir = Path(settings.DATA_DIR) / str(project_id) / "images"
                managed_dir.mkdir(parents=True, exist_ok=True)
                dest = managed_dir / f"{uuid4().hex}{Path(file_path).suffix}"
                shutil.copy2(file_path, dest)
                managed_path = str(dest)

            image = Image(
                id=uuid4(),
                project_id=project_id,
                source_id=source.id,
                original_path=file_path,
                managed_path=managed_path,
                filename=Path(file_path).name,
                width=info["width"],
                height=info["height"],
                file_size=file_stat.st_size,
                format=info["format"],
                md5_hash=md5,
                status="unlabeled",
            )
            db.add(image)
            existing_hashes.add(md5)
            imported += 1

            # Batch commit every 100 images
            if imported % 100 == 0:
                await db.flush()

        source.total_images = imported
        source.status = "completed"
        await db.flush()

        return imported

    except Exception as e:
        source.status = "failed"
        await db.flush()
        logger.error("Import failed: %s", e)
        raise


async def import_from_jsonl(
    db: AsyncSession,
    project_id: UUID,
    source: DataSource,
) -> int:
    """Import images from a JSONL file with custom field mapping."""
    source_path = source.source_path
    if not source_path or not Path(source_path).exists():
        raise ValueError(f"JSONL file not found: {source_path}")

    field_mapping = source.field_mapping or {}
    path_field = field_mapping.get("image_path", "image_path")
    image_root = field_mapping.get("image_root", "")

    source.status = "importing"
    await db.flush()

    try:
        # Get existing hashes
        result = await db.execute(
            select(Image.md5_hash).where(
                Image.project_id == project_id,
                Image.md5_hash.isnot(None),
            )
        )
        existing_hashes = set(r[0] for r in result.all())

        imported = 0
        with open(source_path, encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    logger.warning("Invalid JSON at line %d", line_num)
                    continue

                rel_path = record.get(path_field)
                if not rel_path:
                    continue

                file_path = os.path.join(image_root, rel_path) if image_root else rel_path
                if not os.path.isabs(file_path):
                    file_path = os.path.join(os.path.dirname(source_path), file_path)

                if not os.path.exists(file_path) or not _is_valid_image(file_path):
                    continue

                md5 = _compute_md5(file_path)
                if md5 in existing_hashes:
                    continue

                info = _get_image_info(file_path)
                file_stat = os.stat(file_path)

                image = Image(
                    id=uuid4(),
                    project_id=project_id,
                    source_id=source.id,
                    original_path=file_path,
                    filename=Path(file_path).name,
                    width=info["width"],
                    height=info["height"],
                    file_size=file_stat.st_size,
                    format=info["format"],
                    md5_hash=md5,
                    status="unlabeled",
                )
                db.add(image)
                existing_hashes.add(md5)
                imported += 1

                if imported % 100 == 0:
                    await db.flush()

        source.total_images = imported
        source.status = "completed"
        await db.flush()
        return imported

    except Exception as e:
        source.status = "failed"
        await db.flush()
        raise
