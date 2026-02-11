"""Dataset management service."""
from __future__ import annotations

import logging
import os
import random
from collections import defaultdict
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset, DatasetImage
from app.models.image import Image

logger = logging.getLogger(__name__)


async def create_dataset(
    db: AsyncSession,
    project_id: UUID,
    name: str,
    dataset_type: str,
    image_ids: list[UUID] | None = None,
    sample_count: int | None = None,
    sample_strategy: str = "random",
    metadata_key: str | None = None,
) -> Dataset:
    """Create a new dataset, optionally with specific images or sampling.

    Sampling strategies:
      - random: Pure random sampling from the unlabeled pool.
      - balanced: Directory-structure-aware balanced sampling. Extracts the
        parent directory name from each image's `original_path` as a pseudo-label,
        then samples equally from each directory/class.
      - metadata: Stratified sampling based on a metadata JSON field. Requires
        `metadata_key` to specify which field to group by.
    """
    dataset = Dataset(
        id=uuid4(),
        project_id=project_id,
        name=name,
        dataset_type=dataset_type,
        version=1,
    )
    db.add(dataset)
    await db.flush()

    count = 0
    if image_ids:
        for img_id in image_ids:
            db.add(DatasetImage(id=uuid4(), dataset_id=dataset.id, image_id=img_id))
        count = len(image_ids)
    elif sample_count:
        # Get pool: unlabeled images not already assigned to any dataset
        already_assigned = select(DatasetImage.image_id)
        pool_query = select(Image).where(
            Image.project_id == project_id,
            Image.status == "unlabeled",
            ~Image.id.in_(already_assigned),
        )
        result = await db.execute(pool_query)
        pool_images = result.scalars().all()

        if not pool_images:
            dataset.stats = {"image_count": 0}
            await db.flush()
            return dataset

        selected: list[Image] = []

        if sample_strategy == "balanced":
            selected = _balanced_sample(pool_images, sample_count)
        elif sample_strategy == "metadata" and metadata_key:
            selected = _metadata_sample(pool_images, sample_count, metadata_key)
        else:
            # Default: random
            selected = random.sample(pool_images, min(sample_count, len(pool_images)))

        for img in selected:
            db.add(DatasetImage(id=uuid4(), dataset_id=dataset.id, image_id=img.id))
        count = len(selected)

    dataset.stats = {"image_count": count}
    await db.flush()

    return dataset


def _balanced_sample(images: list[Image], n: int) -> list[Image]:
    """Balance-aware sampling using directory structure as pseudo-labels.

    Groups images by the parent directory of their `original_path`, then
    samples equally from each group. Remaining budget is filled by
    round-robin from under-represented groups.
    """
    groups: dict[str, list[Image]] = defaultdict(list)
    for img in images:
        path = img.original_path or ""
        # Extract parent directory name as group key
        parent_dir = os.path.basename(os.path.dirname(path)) if path else "unknown"
        groups[parent_dir].append(img)

    if not groups:
        return random.sample(images, min(n, len(images)))

    group_keys = sorted(groups.keys())
    n_groups = len(group_keys)
    per_group = max(1, n // n_groups)

    selected: list[Image] = []
    leftover: list[Image] = []

    for key in group_keys:
        group_imgs = groups[key]
        random.shuffle(group_imgs)
        take = min(per_group, len(group_imgs))
        selected.extend(group_imgs[:take])
        leftover.extend(group_imgs[take:])

    # Fill remaining budget from leftover
    remaining = n - len(selected)
    if remaining > 0 and leftover:
        random.shuffle(leftover)
        selected.extend(leftover[:remaining])

    logger.info(
        "Balanced sampling: %d groups, %d per group, %d total selected",
        n_groups, per_group, len(selected),
    )
    return selected[:n]


def _metadata_sample(images: list[Image], n: int, key: str) -> list[Image]:
    """Stratified sampling based on a metadata JSON field.

    Groups images by the value of `metadata[key]`, then samples equally
    from each group.
    """
    groups: dict[str, list[Image]] = defaultdict(list)
    for img in images:
        meta = getattr(img, "metadata", None) or {}
        val = str(meta.get(key, "unknown")) if isinstance(meta, dict) else "unknown"
        groups[val].append(img)

    if not groups:
        return random.sample(images, min(n, len(images)))

    group_keys = sorted(groups.keys())
    n_groups = len(group_keys)
    per_group = max(1, n // n_groups)

    selected: list[Image] = []
    leftover: list[Image] = []

    for gk in group_keys:
        group_imgs = groups[gk]
        random.shuffle(group_imgs)
        take = min(per_group, len(group_imgs))
        selected.extend(group_imgs[:take])
        leftover.extend(group_imgs[take:])

    remaining = n - len(selected)
    if remaining > 0 and leftover:
        random.shuffle(leftover)
        selected.extend(leftover[:remaining])

    logger.info(
        "Metadata sampling (key=%s): %d groups, %d total selected",
        key, n_groups, len(selected),
    )
    return selected[:n]


async def split_dataset(
    db: AsyncSession,
    dataset_id: UUID,
    train_ratio: float = 0.85,
    seed: int = 42,
) -> dict:
    """Split a dataset into train/val."""
    result = await db.execute(
        select(DatasetImage).where(DatasetImage.dataset_id == dataset_id)
    )
    items = result.scalars().all()

    random.seed(seed)
    random.shuffle(items)
    split_idx = int(len(items) * train_ratio)

    for i, item in enumerate(items):
        item.split = "train" if i < split_idx else "val"

    await db.flush()
    return {"train": split_idx, "val": len(items) - split_idx}
