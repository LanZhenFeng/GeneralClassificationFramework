"""Deduplication service - hash-based and embedding-based."""
from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import imagehash
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.image import (
    DedupGroup, DedupGroupMember, Image, ImageHash, ImageEmbedding,
)

logger = logging.getLogger(__name__)

# Lazy-loaded CLIP model singleton
_clip_model = None
_clip_preprocess = None
_clip_tokenizer = None

HASH_FUNCTIONS = {
    "phash": lambda img, sz: str(imagehash.phash(img, hash_size=sz)),
    "dhash": lambda img, sz: str(imagehash.dhash(img, hash_size=sz)),
    "ahash": lambda img, sz: str(imagehash.average_hash(img, hash_size=sz)),
    "whash": lambda img, sz: str(imagehash.whash(img, hash_size=sz)),
}


async def compute_hashes(
    db: AsyncSession,
    project_id: UUID,
    hash_types: list[str] | None = None,
    hash_size: int = 16,
) -> int:
    """Compute perceptual hashes for all images in project that don't have them yet."""
    hash_types = hash_types or ["phash", "dhash"]

    # Get images that need hashing
    result = await db.execute(
        select(Image).where(Image.project_id == project_id)
    )
    images = result.scalars().all()

    computed = 0
    for image in images:
        file_path = image.managed_path or image.original_path
        if not file_path or not Path(file_path).exists():
            continue

        try:
            pil_img = PILImage.open(file_path)
        except Exception:
            continue

        for ht in hash_types:
            if ht not in HASH_FUNCTIONS:
                continue

            # Check if hash already exists
            existing = await db.execute(
                select(ImageHash).where(
                    ImageHash.image_id == image.id,
                    ImageHash.hash_type == ht,
                )
            )
            if existing.scalar_one_or_none():
                continue

            try:
                hash_value = HASH_FUNCTIONS[ht](pil_img, hash_size)
                db.add(ImageHash(
                    id=uuid4(),
                    image_id=image.id,
                    hash_type=ht,
                    hash_value=hash_value,
                ))
                computed += 1
            except Exception as e:
                logger.warning("Hash computation failed for %s: %s", image.id, e)

        if computed % 50 == 0:
            await db.flush()

    await db.flush()
    return computed


async def find_hash_duplicates(
    db: AsyncSession,
    project_id: UUID,
    hash_type: str = "phash",
    max_distance: int = 6,
) -> list[dict]:
    """Find duplicate groups based on hash similarity."""
    # Get all hashes for this project
    result = await db.execute(
        select(ImageHash, Image.id, Image.filename, Image.original_path)
        .join(Image, ImageHash.image_id == Image.id)
        .where(
            Image.project_id == project_id,
            ImageHash.hash_type == hash_type,
        )
    )
    rows = result.all()

    if not rows:
        return []

    # Parse hashes and find duplicates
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

    # Group by similarity
    used = set()
    groups = []

    for i, item_a in enumerate(hash_data):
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
            groups.append({
                "images": [
                    {"image_id": g["image_id"], "filename": g["filename"], "path": g["original_path"]}
                    for g in group
                ],
                "hash_type": hash_type,
                "group_size": len(group),
            })

    return groups


async def save_dedup_groups(
    db: AsyncSession,
    project_id: UUID,
    groups: list[dict],
    group_type: str = "hash",
) -> int:
    """Save detected duplicate groups to the database."""
    saved = 0
    for group_data in groups:
        group = DedupGroup(
            id=uuid4(),
            project_id=project_id,
            group_type=group_type,
            status="pending",
        )
        db.add(group)
        await db.flush()

        for i, img_data in enumerate(group_data["images"]):
            member = DedupGroupMember(
                id=uuid4(),
                group_id=group.id,
                image_id=UUID(img_data["image_id"]),
                is_primary=(i == 0),  # first one as primary by default
            )
            db.add(member)

        saved += 1

    await db.flush()
    return saved


async def resolve_dedup_group(
    db: AsyncSession,
    group_id: UUID,
    keep_image_id: UUID,
    action: str = "ignore",  # ignore | delete
) -> None:
    """Resolve a dedup group by keeping one image and handling others."""
    result = await db.execute(
        select(DedupGroupMember).where(DedupGroupMember.group_id == group_id)
    )
    members = result.scalars().all()

    for member in members:
        if member.image_id == keep_image_id:
            member.is_primary = True
        else:
            if action == "ignore":
                image = await db.get(Image, member.image_id)
                if image:
                    image.status = "ignored"
            elif action == "delete":
                image = await db.get(Image, member.image_id)
                if image:
                    await db.delete(image)

    group = await db.get(DedupGroup, group_id)
    if group:
        group.status = "resolved"

    await db.flush()


# ============================================================
# Embedding-based deduplication (CLIP + FAISS)
# ============================================================

def _get_clip_model(model_name: str = "ViT-B-32", pretrained: str = "openai"):
    """Lazy-load CLIP model (CPU). Cached after first call."""
    global _clip_model, _clip_preprocess, _clip_tokenizer
    if _clip_model is not None:
        return _clip_model, _clip_preprocess

    import torch
    import open_clip

    logger.info("Loading CLIP model: %s (pretrained=%s) ...", model_name, pretrained)
    model, _, preprocess = open_clip.create_model_and_transforms(
        model_name, pretrained=pretrained
    )
    model.eval()
    _clip_model = model
    _clip_preprocess = preprocess
    logger.info("CLIP model loaded.")
    return model, preprocess


async def compute_embeddings(
    db: AsyncSession,
    project_id: UUID,
    model_name: str = "ViT-B-32",
    pretrained: str = "openai",
    batch_size: int = 32,
) -> int:
    """Compute CLIP embeddings for all project images that don't have them yet."""
    import torch

    model, preprocess = _get_clip_model(model_name, pretrained)
    db_model_name = f"clip-{model_name}"

    # Get all images
    result = await db.execute(
        select(Image).where(Image.project_id == project_id)
    )
    images = result.scalars().all()

    # Filter out images that already have embeddings
    existing_result = await db.execute(
        select(ImageEmbedding.image_id).where(
            ImageEmbedding.model_name == db_model_name,
            ImageEmbedding.image_id.in_([img.id for img in images]),
        )
    )
    existing_ids = {row[0] for row in existing_result.all()}
    to_process = [img for img in images if img.id not in existing_ids]

    if not to_process:
        return 0

    computed = 0
    batch_tensors = []
    batch_images = []

    for image in to_process:
        file_path = image.managed_path or image.original_path
        if not file_path or not Path(file_path).exists():
            continue

        try:
            pil_img = PILImage.open(file_path).convert("RGB")
            tensor = preprocess(pil_img)
            batch_tensors.append(tensor)
            batch_images.append(image)
        except Exception as e:
            logger.warning("Failed to preprocess %s: %s", image.id, e)
            continue

        # Process in batches
        if len(batch_tensors) >= batch_size:
            computed += await _save_batch_embeddings(
                db, model, batch_tensors, batch_images, db_model_name
            )
            batch_tensors = []
            batch_images = []

    # Process remaining
    if batch_tensors:
        computed += await _save_batch_embeddings(
            db, model, batch_tensors, batch_images, db_model_name
        )

    await db.flush()
    return computed


async def _save_batch_embeddings(
    db: AsyncSession,
    model,
    batch_tensors: list,
    batch_images: list,
    model_name: str,
) -> int:
    """Compute and save a batch of embeddings."""
    import torch

    batch = torch.stack(batch_tensors)
    with torch.no_grad():
        features = model.encode_image(batch)
        features = features / features.norm(dim=-1, keepdim=True)  # L2 normalize
        features_np = features.cpu().numpy().astype(np.float32)

    for i, image in enumerate(batch_images):
        embedding_bytes = features_np[i].tobytes()
        db.add(ImageEmbedding(
            id=uuid4(),
            image_id=image.id,
            model_name=model_name,
            embedding=embedding_bytes,
        ))

    await db.flush()
    return len(batch_images)


async def find_embedding_duplicates(
    db: AsyncSession,
    project_id: UUID,
    model_name: str = "ViT-B-32",
    threshold: float = 0.92,
) -> list[dict]:
    """Find near-duplicate groups using FAISS similarity search on CLIP embeddings."""
    import faiss

    db_model_name = f"clip-{model_name}"

    # Load all embeddings
    result = await db.execute(
        select(ImageEmbedding, Image.id, Image.filename, Image.original_path)
        .join(Image, ImageEmbedding.image_id == Image.id)
        .where(
            Image.project_id == project_id,
            ImageEmbedding.model_name == db_model_name,
        )
    )
    rows = result.all()

    if len(rows) < 2:
        return []

    # Build numpy array of embeddings
    image_ids = []
    filenames = []
    paths = []
    embeddings = []

    for emb, img_id, filename, path in rows:
        vec = np.frombuffer(emb.embedding, dtype=np.float32).copy()
        embeddings.append(vec)
        image_ids.append(str(img_id))
        filenames.append(filename)
        paths.append(path)

    embedding_matrix = np.stack(embeddings).astype(np.float32)
    dim = embedding_matrix.shape[1]

    # Normalize (should already be normalized, but be safe)
    faiss.normalize_L2(embedding_matrix)

    # Build FAISS index (Inner Product = cosine similarity for normalized vectors)
    index = faiss.IndexFlatIP(dim)
    index.add(embedding_matrix)

    # Search: for each image, find neighbors above threshold
    k = min(20, len(rows))  # max neighbors to check
    similarities, indices = index.search(embedding_matrix, k)

    # Group by similarity
    used = set()
    groups = []

    for i in range(len(rows)):
        if image_ids[i] in used:
            continue

        group = [{
            "image_id": image_ids[i],
            "filename": filenames[i],
            "path": paths[i],
            "similarity": 1.0,
        }]
        used.add(image_ids[i])

        for j_idx in range(1, k):
            j = indices[i][j_idx]
            sim = float(similarities[i][j_idx])

            if sim < threshold:
                break
            if image_ids[j] in used:
                continue

            group.append({
                "image_id": image_ids[j],
                "filename": filenames[j],
                "path": paths[j],
                "similarity": round(sim, 4),
            })
            used.add(image_ids[j])

        if len(group) > 1:
            groups.append({
                "images": [
                    {"image_id": g["image_id"], "filename": g["filename"], "path": g["path"]}
                    for g in group
                ],
                "hash_type": "embedding",
                "group_size": len(group),
                "max_similarity": max(g["similarity"] for g in group[1:]),
            })

    return groups
