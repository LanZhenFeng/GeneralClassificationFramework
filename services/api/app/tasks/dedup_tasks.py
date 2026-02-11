"""Celery tasks for deduplication with progress reporting."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

HASH_FUNCTIONS = None  # lazy-loaded


def _get_sync_session():
    from sqlalchemy.orm import Session
    from app.database import sync_engine
    return Session(bind=sync_engine)


def _get_hash_functions():
    global HASH_FUNCTIONS
    if HASH_FUNCTIONS is None:
        import imagehash
        HASH_FUNCTIONS = {
            "phash": lambda img, sz: str(imagehash.phash(img, hash_size=sz)),
            "dhash": lambda img, sz: str(imagehash.dhash(img, hash_size=sz)),
            "ahash": lambda img, sz: str(imagehash.average_hash(img, hash_size=sz)),
            "whash": lambda img, sz: str(imagehash.whash(img, hash_size=sz)),
        }
    return HASH_FUNCTIONS


@celery_app.task(bind=True, name="gcf.compute_hashes")
def compute_hashes_task(
    self,
    project_id: str,
    hash_types: list[str] | None = None,
    hash_size: int = 16,
):
    """Compute perceptual hashes for images in a project."""
    from PIL import Image as PILImage
    from app.models.image import Image, ImageHash
    from sqlalchemy import select

    hash_types = hash_types or ["phash", "dhash"]
    hash_fns = _get_hash_functions()
    session = _get_sync_session()

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "loading", "progress": 0, "current": 0, "total": 0,
            "message": "正在加载图像列表...",
        })

        images = session.execute(
            select(Image).where(Image.project_id == UUID(project_id))
        ).scalars().all()

        total = len(images)
        if total == 0:
            return {"status": "completed", "computed": 0}

        computed = 0
        for i, image in enumerate(images):
            if i % 10 == 0 or i == total - 1:
                progress = int(5 + 90 * (i + 1) / total)
                self.update_state(state="PROGRESS", meta={
                    "stage": "computing", "progress": progress,
                    "current": i + 1, "total": total, "computed": computed,
                    "message": f"计算 Hash {i + 1}/{total}",
                })

            file_path = image.managed_path or image.original_path
            if not file_path or not Path(file_path).exists():
                continue

            try:
                pil_img = PILImage.open(file_path)
            except Exception:
                continue

            for ht in hash_types:
                if ht not in hash_fns:
                    continue
                existing = session.execute(
                    select(ImageHash).where(
                        ImageHash.image_id == image.id,
                        ImageHash.hash_type == ht,
                    )
                ).scalar_one_or_none()
                if existing:
                    continue
                try:
                    hash_value = hash_fns[ht](pil_img, hash_size)
                    session.add(ImageHash(
                        id=uuid4(),
                        image_id=image.id,
                        hash_type=ht,
                        hash_value=hash_value,
                    ))
                    computed += 1
                except Exception as e:
                    logger.warning("Hash failed for %s: %s", image.id, e)

            if computed % 50 == 0 and computed > 0:
                session.flush()

        session.commit()
        return {"status": "completed", "computed": computed}

    except Exception as e:
        logger.exception("Compute hashes task failed")
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="gcf.scan_hash_duplicates")
def scan_hash_duplicates_task(
    self,
    project_id: str,
    hash_type: str = "phash",
    max_distance: int = 6,
):
    """Scan for hash-based duplicates."""
    import imagehash
    from app.models.image import Image, ImageHash, DedupGroup, DedupGroupMember
    from sqlalchemy import select

    session = _get_sync_session()

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "loading", "progress": 0,
            "message": "正在加载 Hash 数据...",
        })

        rows = session.execute(
            select(ImageHash, Image.id, Image.filename, Image.original_path)
            .join(Image, ImageHash.image_id == Image.id)
            .where(
                Image.project_id == UUID(project_id),
                ImageHash.hash_type == hash_type,
            )
        ).all()

        if not rows:
            return {"status": "completed", "groups_found": 0}

        self.update_state(state="PROGRESS", meta={
            "stage": "comparing", "progress": 10,
            "message": f"比较 {len(rows)} 个 Hash...",
        })

        hash_data = []
        for row in rows:
            ih = row[0]
            hash_data.append({
                "image_id": str(row[1]),
                "filename": row[2],
                "original_path": row[3],
                "hash_value": ih.hash_value,
                "hash_obj": imagehash.hex_to_hash(ih.hash_value),
            })

        total_pairs = len(hash_data)
        used = set()
        groups = []

        for i, item_a in enumerate(hash_data):
            if i % 50 == 0:
                progress = int(10 + 70 * (i + 1) / total_pairs)
                self.update_state(state="PROGRESS", meta={
                    "stage": "comparing", "progress": progress,
                    "current": i + 1, "total": total_pairs,
                    "groups_found": len(groups),
                    "message": f"扫描 {i + 1}/{total_pairs}，发现 {len(groups)} 组",
                })

            if item_a["image_id"] in used:
                continue
            group = [item_a]
            used.add(item_a["image_id"])

            for j in range(i + 1, len(hash_data)):
                item_b = hash_data[j]
                if item_b["image_id"] in used:
                    continue
                distance = item_a["hash_obj"] - item_b["hash_obj"]
                if distance <= max_distance:
                    group.append(item_b)
                    used.add(item_b["image_id"])

            if len(group) > 1:
                groups.append(group)

        # Save groups to DB
        self.update_state(state="PROGRESS", meta={
            "stage": "saving", "progress": 85,
            "message": f"保存 {len(groups)} 个重复组...",
        })

        saved = 0
        for group in groups:
            dedup_group = DedupGroup(
                id=uuid4(),
                project_id=UUID(project_id),
                group_type="hash",
                status="pending",
            )
            session.add(dedup_group)
            session.flush()

            for idx, item in enumerate(group):
                session.add(DedupGroupMember(
                    id=uuid4(),
                    group_id=dedup_group.id,
                    image_id=UUID(item["image_id"]),
                    is_primary=(idx == 0),
                ))
            saved += 1

        session.commit()

        return {"status": "completed", "groups_found": saved}

    except Exception as e:
        logger.exception("Scan hash duplicates task failed")
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="gcf.compute_embeddings")
def compute_embeddings_task(
    self,
    project_id: str,
    model_name: str = "ViT-B-32",
    pretrained: str = "openai",
    batch_size: int = 32,
):
    """Compute CLIP embeddings for images in a project."""
    import torch
    import open_clip
    from PIL import Image as PILImage
    from app.models.image import Image, ImageEmbedding
    from sqlalchemy import select

    session = _get_sync_session()
    db_model_name = f"clip-{model_name}"

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "loading_model", "progress": 0,
            "message": "正在加载 CLIP 模型...",
        })

        model, _, preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=pretrained
        )
        model.eval()

        self.update_state(state="PROGRESS", meta={
            "stage": "loading_images", "progress": 5,
            "message": "正在加载图像列表...",
        })

        images = session.execute(
            select(Image).where(Image.project_id == UUID(project_id))
        ).scalars().all()

        # Filter already computed
        existing_ids = set(
            r[0] for r in session.execute(
                select(ImageEmbedding.image_id).where(
                    ImageEmbedding.model_name == db_model_name,
                    ImageEmbedding.image_id.in_([img.id for img in images]),
                )
            ).all()
        ) if images else set()

        to_process = [img for img in images if img.id not in existing_ids]
        total = len(to_process)

        if total == 0:
            return {"status": "completed", "computed": 0}

        self.update_state(state="PROGRESS", meta={
            "stage": "computing", "progress": 10,
            "current": 0, "total": total,
            "message": f"需要计算 {total} 张图像的特征",
        })

        computed = 0
        batch_tensors = []
        batch_images = []

        for i, image in enumerate(to_process):
            file_path = image.managed_path or image.original_path
            if not file_path or not Path(file_path).exists():
                continue

            try:
                pil_img = PILImage.open(file_path).convert("RGB")
                tensor = preprocess(pil_img)
                batch_tensors.append(tensor)
                batch_images.append(image)
            except Exception:
                continue

            if len(batch_tensors) >= batch_size:
                batch = torch.stack(batch_tensors)
                with torch.no_grad():
                    features = model.encode_image(batch)
                    features = features / features.norm(dim=-1, keepdim=True)
                    features_np = features.cpu().numpy().astype(np.float32)

                for j, img in enumerate(batch_images):
                    session.add(ImageEmbedding(
                        id=uuid4(),
                        image_id=img.id,
                        model_name=db_model_name,
                        embedding=features_np[j].tobytes(),
                    ))

                computed += len(batch_images)
                session.flush()
                batch_tensors = []
                batch_images = []

                progress = int(10 + 85 * computed / total)
                self.update_state(state="PROGRESS", meta={
                    "stage": "computing", "progress": progress,
                    "current": computed, "total": total,
                    "message": f"提取特征 {computed}/{total}",
                })

        # Process remaining batch
        if batch_tensors:
            batch = torch.stack(batch_tensors)
            with torch.no_grad():
                features = model.encode_image(batch)
                features = features / features.norm(dim=-1, keepdim=True)
                features_np = features.cpu().numpy().astype(np.float32)

            for j, img in enumerate(batch_images):
                session.add(ImageEmbedding(
                    id=uuid4(),
                    image_id=img.id,
                    model_name=db_model_name,
                    embedding=features_np[j].tobytes(),
                ))
            computed += len(batch_images)

        session.commit()
        return {"status": "completed", "computed": computed}

    except Exception as e:
        logger.exception("Compute embeddings task failed")
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="gcf.scan_embedding_duplicates")
def scan_embedding_duplicates_task(
    self,
    project_id: str,
    model_name: str = "ViT-B-32",
    threshold: float = 0.92,
):
    """Scan for near-duplicates using CLIP embeddings + FAISS."""
    import faiss
    from app.models.image import Image, ImageEmbedding, DedupGroup, DedupGroupMember
    from sqlalchemy import select

    session = _get_sync_session()
    db_model_name = f"clip-{model_name}"

    try:
        self.update_state(state="PROGRESS", meta={
            "stage": "loading", "progress": 0,
            "message": "正在加载特征向量...",
        })

        rows = session.execute(
            select(ImageEmbedding, Image.id, Image.filename, Image.original_path)
            .join(Image, ImageEmbedding.image_id == Image.id)
            .where(
                Image.project_id == UUID(project_id),
                ImageEmbedding.model_name == db_model_name,
            )
        ).all()

        if len(rows) < 2:
            return {"status": "completed", "groups_found": 0}

        self.update_state(state="PROGRESS", meta={
            "stage": "building_index", "progress": 10,
            "message": f"构建 FAISS 索引 ({len(rows)} 向量)...",
        })

        image_ids = []
        filenames = []
        embeddings = []

        for emb, img_id, filename, _ in rows:
            vec = np.frombuffer(emb.embedding, dtype=np.float32).copy()
            embeddings.append(vec)
            image_ids.append(str(img_id))
            filenames.append(filename)

        embedding_matrix = np.stack(embeddings).astype(np.float32)
        faiss.normalize_L2(embedding_matrix)

        dim = embedding_matrix.shape[1]
        index = faiss.IndexFlatIP(dim)
        index.add(embedding_matrix)

        self.update_state(state="PROGRESS", meta={
            "stage": "searching", "progress": 30,
            "message": "正在搜索近重复...",
        })

        k = min(20, len(rows))
        similarities, indices = index.search(embedding_matrix, k)

        used = set()
        groups = []

        for i in range(len(rows)):
            if i % 100 == 0:
                progress = int(30 + 50 * (i + 1) / len(rows))
                self.update_state(state="PROGRESS", meta={
                    "stage": "grouping", "progress": progress,
                    "current": i + 1, "total": len(rows),
                    "groups_found": len(groups),
                    "message": f"分组 {i + 1}/{len(rows)}，发现 {len(groups)} 组",
                })

            if image_ids[i] in used:
                continue

            group = [{"image_id": image_ids[i], "filename": filenames[i]}]
            used.add(image_ids[i])

            for j_idx in range(1, k):
                j = indices[i][j_idx]
                sim = float(similarities[i][j_idx])
                if sim < threshold:
                    break
                if image_ids[j] in used:
                    continue
                group.append({"image_id": image_ids[j], "filename": filenames[j]})
                used.add(image_ids[j])

            if len(group) > 1:
                groups.append(group)

        # Save groups
        self.update_state(state="PROGRESS", meta={
            "stage": "saving", "progress": 85,
            "message": f"保存 {len(groups)} 个重复组...",
        })

        for group in groups:
            dedup_group = DedupGroup(
                id=uuid4(),
                project_id=UUID(project_id),
                group_type="embedding",
                status="pending",
            )
            session.add(dedup_group)
            session.flush()

            for idx, item in enumerate(group):
                session.add(DedupGroupMember(
                    id=uuid4(),
                    group_id=dedup_group.id,
                    image_id=UUID(item["image_id"]),
                    is_primary=(idx == 0),
                ))

        session.commit()
        return {"status": "completed", "groups_found": len(groups)}

    except Exception as e:
        logger.exception("Scan embedding duplicates task failed")
        raise
    finally:
        session.close()
