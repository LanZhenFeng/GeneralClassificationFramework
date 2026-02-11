"""Celery tasks for data import with progress reporting."""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from uuid import UUID, uuid4

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"}


def _get_sync_session():
    from sqlalchemy.orm import Session
    from app.database import sync_engine
    return Session(bind=sync_engine)


def _compute_md5(file_path: str, chunk_size: int = 8192) -> str:
    h = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def _is_valid_image(file_path: str) -> bool:
    try:
        from PIL import Image as PILImage
        with PILImage.open(file_path) as img:
            img.verify()
        return True
    except Exception:
        return False


def _get_image_info(file_path: str) -> dict:
    try:
        from PIL import Image as PILImage
        with PILImage.open(file_path) as img:
            return {"width": img.width, "height": img.height, "format": img.format.lower() if img.format else None}
    except Exception:
        return {"width": None, "height": None, "format": None}


def _scan_directory(dir_path: str, recursive: bool = True) -> list[str]:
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


@celery_app.task(bind=True, name="gcf.import_data")
def import_data_task(
    self,
    project_id: str,
    source_id: str,
    source_path: str,
    recursive: bool = True,
    copy_files: bool = False,
):
    """Import images from a directory as a background task with progress."""
    from app.models.image import DataSource, Image
    from app.config import get_settings
    from sqlalchemy import select
    import shutil

    settings = get_settings()
    session = _get_sync_session()

    try:
        source = session.get(DataSource, UUID(source_id))
        if not source:
            raise ValueError(f"DataSource {source_id} not found")

        source.status = "importing"
        session.commit()

        # Stage 1: Scan directory
        self.update_state(state="PROGRESS", meta={
            "stage": "scanning", "progress": 0, "current": 0, "total": 0,
            "message": "正在扫描目录...",
        })

        files = _scan_directory(source_path, recursive=recursive)
        total_files = len(files)

        if total_files == 0:
            source.total_images = 0
            source.status = "completed"
            session.commit()
            return {"status": "completed", "imported": 0, "total_scanned": 0}

        self.update_state(state="PROGRESS", meta={
            "stage": "scanning", "progress": 5, "current": 0, "total": total_files,
            "message": f"发现 {total_files} 个图像文件",
        })

        # Get existing MD5 hashes
        existing_hashes = set(
            r[0] for r in session.execute(
                select(Image.md5_hash).where(
                    Image.project_id == UUID(project_id),
                    Image.md5_hash.isnot(None),
                )
            ).all()
        )

        # Stage 2: Import images
        imported = 0
        skipped = 0

        for i, file_path in enumerate(files):
            # Update progress every 10 files or at the end
            if i % 10 == 0 or i == total_files - 1:
                progress = int(5 + 90 * (i + 1) / total_files)
                self.update_state(state="PROGRESS", meta={
                    "stage": "importing",
                    "progress": progress,
                    "current": i + 1,
                    "total": total_files,
                    "imported": imported,
                    "skipped": skipped,
                    "message": f"导入中 {i + 1}/{total_files}",
                })

            if not _is_valid_image(file_path):
                skipped += 1
                continue

            md5 = _compute_md5(file_path)
            if md5 in existing_hashes:
                skipped += 1
                continue

            info = _get_image_info(file_path)
            file_stat = os.stat(file_path)

            managed_path = None
            if copy_files:
                managed_dir = Path(settings.DATA_DIR) / project_id / "images"
                managed_dir.mkdir(parents=True, exist_ok=True)
                dest = managed_dir / f"{uuid4().hex}{Path(file_path).suffix}"
                shutil.copy2(file_path, dest)
                managed_path = str(dest)

            image = Image(
                id=uuid4(),
                project_id=UUID(project_id),
                source_id=UUID(source_id),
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
            session.add(image)
            existing_hashes.add(md5)
            imported += 1

            if imported % 100 == 0:
                session.flush()

        # Finalize
        source.total_images = imported
        source.status = "completed"
        session.commit()

        self.update_state(state="PROGRESS", meta={
            "stage": "completed", "progress": 100,
            "current": total_files, "total": total_files,
            "imported": imported, "skipped": skipped,
            "message": f"完成：导入 {imported} 张，跳过 {skipped} 张",
        })

        return {
            "status": "completed",
            "imported": imported,
            "skipped": skipped,
            "total_scanned": total_files,
        }

    except Exception as e:
        logger.exception("Import task failed")
        try:
            source = session.get(DataSource, UUID(source_id))
            if source:
                source.status = "failed"
                session.commit()
        except Exception:
            pass
        raise
    finally:
        session.close()
