"""Active learning service - sampling strategies, session management, multi-strategy queue generation."""
from __future__ import annotations

import logging
import math
import random
from collections import defaultdict
from uuid import UUID, uuid4

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.active_learning import ALSession, ALIteration, AnnotationQueue, AnnotationQueueItem
from app.models.annotation import Annotation
from app.models.dataset import Dataset, DatasetImage
from app.models.experiment import Experiment, ModelCheckpoint
from app.models.image import Image
from app.models.prediction import Prediction
from app.models.project import Label

logger = logging.getLogger(__name__)


def uncertainty_sampling_least_confidence(probabilities: np.ndarray) -> np.ndarray:
    """Score = 1 - max(P(y|x)). Higher = more uncertain."""
    return 1.0 - np.max(probabilities, axis=1)


def uncertainty_sampling_margin(probabilities: np.ndarray) -> np.ndarray:
    """Score = 1 - (P(y1|x) - P(y2|x)). Higher = more uncertain."""
    sorted_probs = np.sort(probabilities, axis=1)
    return 1.0 - (sorted_probs[:, -1] - sorted_probs[:, -2])


def uncertainty_sampling_entropy(probabilities: np.ndarray) -> np.ndarray:
    """Score = -sum(P(y|x) * log(P(y|x))). Higher = more uncertain."""
    probs = np.clip(probabilities, 1e-10, 1.0)
    return -np.sum(probs * np.log(probs), axis=1)


def diversity_sampling_coreset(
    embeddings: np.ndarray,
    labeled_indices: list[int],
    n_samples: int,
) -> list[int]:
    """CoreSet (k-Center Greedy): select samples furthest from labeled set."""
    n = embeddings.shape[0]
    if not labeled_indices:
        labeled_indices = [random.randint(0, n - 1)]

    labeled_set = set(labeled_indices)
    selected = []

    # Compute min distances to labeled set
    labeled_embeddings = embeddings[labeled_indices]
    distances = np.full(n, np.inf)

    for labeled_emb in labeled_embeddings:
        dist = np.linalg.norm(embeddings - labeled_emb, axis=1)
        distances = np.minimum(distances, dist)

    for _ in range(n_samples):
        # Mask already labeled/selected
        mask = np.array([i not in labeled_set for i in range(n)])
        masked_distances = distances * mask + (-np.inf) * (~mask)

        idx = int(np.argmax(masked_distances))
        selected.append(idx)
        labeled_set.add(idx)

        # Update distances
        new_dist = np.linalg.norm(embeddings - embeddings[idx], axis=1)
        distances = np.minimum(distances, new_dist)

    return selected


def badge_sampling(
    gradients: np.ndarray,
    n_samples: int,
) -> list[int]:
    """BADGE: Batch Active Learning by Diverse Gradient Embeddings.
    Uses k-means++ initialization on gradient embeddings.
    """
    n = gradients.shape[0]
    if n_samples >= n:
        return list(range(n))

    # k-means++ initialization
    selected = [random.randint(0, n - 1)]

    for _ in range(n_samples - 1):
        # Compute squared distances to nearest selected center
        min_dists = np.full(n, np.inf)
        for idx in selected:
            dists = np.sum((gradients - gradients[idx]) ** 2, axis=1)
            min_dists = np.minimum(min_dists, dists)

        # Zero out already selected
        for idx in selected:
            min_dists[idx] = 0.0

        # Sample proportional to squared distance
        total = min_dists.sum()
        if total == 0:
            remaining = [i for i in range(n) if i not in selected]
            selected.append(random.choice(remaining))
        else:
            probs = min_dists / total
            chosen = int(np.random.choice(n, p=probs))
            selected.append(chosen)

    return selected


def balanced_sampling(
    scores: np.ndarray,
    predicted_labels: list[str],
    n_samples: int,
    min_per_class: int = 5,
) -> list[int]:
    """Sample with class balance constraints."""
    classes = list(set(predicted_labels))
    class_indices: dict[str, list[int]] = {c: [] for c in classes}

    for i, label in enumerate(predicted_labels):
        class_indices[label].append(i)

    selected = []
    # Ensure minimum per class
    for cls in classes:
        indices = class_indices[cls]
        if not indices:
            continue
        cls_scores = scores[indices]
        top_k = min(min_per_class, len(indices))
        top_indices = np.argsort(-cls_scores)[:top_k]
        selected.extend([indices[i] for i in top_indices])

    # Fill remaining with top scores
    remaining_budget = n_samples - len(selected)
    if remaining_budget > 0:
        selected_set = set(selected)
        all_sorted = np.argsort(-scores)
        for idx in all_sorted:
            if idx not in selected_set:
                selected.append(int(idx))
                selected_set.add(int(idx))
                if len(selected) >= n_samples:
                    break

    return selected[:n_samples]


async def create_al_session(
    db: AsyncSession,
    project_id: UUID,
    config: dict | None = None,
) -> ALSession:
    """Create a new active learning session."""
    session = ALSession(
        id=uuid4(),
        project_id=project_id,
        current_iteration=0,
        status="initialized",
        config=config or {},
    )
    db.add(session)
    await db.flush()
    return session


async def create_al_iteration(
    db: AsyncSession,
    session_id: UUID,
    iteration_number: int,
    train_dataset_id: UUID | None = None,
    test_dataset_id: UUID | None = None,
    model_id: UUID | None = None,
    metrics: dict | None = None,
    action_taken: str | None = None,
) -> ALIteration:
    """Record an active learning iteration."""
    iteration = ALIteration(
        id=uuid4(),
        session_id=session_id,
        iteration_number=iteration_number,
        train_dataset_id=train_dataset_id,
        test_dataset_id=test_dataset_id,
        model_id=model_id,
        metrics=metrics,
        action_taken=action_taken,
    )
    db.add(iteration)
    await db.flush()
    return iteration


async def generate_relabel_queue(
    db: AsyncSession,
    project_id: UUID,
    session_id: UUID | None,
    image_scores: list[tuple[UUID, float]],  # (image_id, score) - higher = more important
    queue_name: str = "Relabel Queue",
    max_items: int = 100,
) -> AnnotationQueue:
    """Generate a prioritized relabel queue from scored images."""
    queue = AnnotationQueue(
        id=uuid4(),
        project_id=project_id,
        session_id=session_id,
        name=queue_name,
        queue_type="relabel",
        status="active",
        total_items=min(max_items, len(image_scores)),
    )
    db.add(queue)
    await db.flush()

    # Sort by score descending, take top N
    sorted_scores = sorted(image_scores, key=lambda x: x[1], reverse=True)[:max_items]

    for img_id, score in sorted_scores:
        item = AnnotationQueueItem(
            id=uuid4(),
            queue_id=queue.id,
            image_id=img_id,
            priority=score,
            status="pending",
        )
        db.add(item)

    await db.flush()
    return queue


async def generate_expansion_queue(
    db: AsyncSession,
    project_id: UUID,
    session_id: UUID | None,
    n_samples: int = 200,
    strategy: str = "random",
    queue_name: str = "Expansion Queue",
) -> AnnotationQueue:
    """Generate a queue for dataset expansion from the unlabeled pool."""
    # Get unlabeled images not in any dataset
    result = await db.execute(
        select(Image.id).where(
            Image.project_id == project_id,
            Image.status == "unlabeled",
        )
    )
    pool_ids = [r[0] for r in result.all()]

    if not pool_ids:
        raise ValueError("No unlabeled images in pool")

    selected_ids = random.sample(pool_ids, min(n_samples, len(pool_ids)))

    queue = AnnotationQueue(
        id=uuid4(),
        project_id=project_id,
        session_id=session_id,
        name=queue_name,
        queue_type="al_sample",
        status="active",
        total_items=len(selected_ids),
    )
    db.add(queue)
    await db.flush()

    for i, img_id in enumerate(selected_ids):
        item = AnnotationQueueItem(
            id=uuid4(),
            queue_id=queue.id,
            image_id=img_id,
            priority=float(len(selected_ids) - i),
            status="pending",
        )
        db.add(item)

    await db.flush()
    return queue


# ==============================================================================
# AL Status Inference
# ==============================================================================


async def compute_al_status(db: AsyncSession, project_id: UUID) -> dict:
    """Automatically infer the current AL step based on project state.

    Steps (revised flow):
      1. import_data  - Need at least 1 image
      2. build_test   - Sample from pool, create test dataset, annotate it
      3. build_train  - Sample from pool, create train dataset, annotate it
      4. train        - Need at least 1 completed training
      5. evaluate     - Need inference results (predictions)
      6. decide       - Ready to analyze and decide next action

    Cycle paths:
      - Refine: 6 → 4 (relabel training set, retrain)
      - Expand: 6 → 3 (sample new data, annotate, merge, retrain)

    Returns dict with step info, completion status per step, and counts.
    """
    # Count images
    image_count = await db.scalar(
        select(func.count(Image.id)).where(Image.project_id == project_id)
    ) or 0

    # Check datasets
    train_datasets = (await db.execute(
        select(Dataset).where(
            Dataset.project_id == project_id, Dataset.dataset_type == "train"
        )
    )).scalars().all()

    test_datasets = (await db.execute(
        select(Dataset).where(
            Dataset.project_id == project_id, Dataset.dataset_type == "test"
        )
    )).scalars().all()

    has_train = len(train_datasets) > 0
    has_test = len(test_datasets) > 0

    # Count labeled images in test datasets
    test_labeled_count = 0
    test_total_count = 0
    for ds in test_datasets:
        ds_total = await db.scalar(
            select(func.count(DatasetImage.id)).where(DatasetImage.dataset_id == ds.id)
        ) or 0
        test_total_count += ds_total
        # Count images in this dataset that have annotations
        ds_labeled = await db.scalar(
            select(func.count(DatasetImage.id))
            .where(DatasetImage.dataset_id == ds.id)
            .where(
                DatasetImage.image_id.in_(
                    select(Image.id).where(
                        Image.project_id == project_id,
                        Image.status == "labeled",
                    )
                )
            )
        ) or 0
        test_labeled_count += ds_labeled

    # Count labeled images in train datasets
    train_labeled_count = 0
    train_total_count = 0
    for ds in train_datasets:
        ds_total = await db.scalar(
            select(func.count(DatasetImage.id)).where(DatasetImage.dataset_id == ds.id)
        ) or 0
        train_total_count += ds_total
        ds_labeled = await db.scalar(
            select(func.count(DatasetImage.id))
            .where(DatasetImage.dataset_id == ds.id)
            .where(
                DatasetImage.image_id.in_(
                    select(Image.id).where(
                        Image.project_id == project_id,
                        Image.status == "labeled",
                    )
                )
            )
        ) or 0
        train_labeled_count += ds_labeled

    # Test set "completed" means: has dataset AND all images labeled
    test_completed = has_test and test_total_count > 0 and test_labeled_count >= test_total_count
    # Train set "completed" means: has dataset AND all images labeled
    train_completed = has_train and train_total_count > 0 and train_labeled_count >= train_total_count

    # Check completed experiments
    completed_experiments = await db.scalar(
        select(func.count(Experiment.id)).where(
            Experiment.project_id == project_id,
            Experiment.status == "completed",
        )
    ) or 0

    # Check predictions (table may not exist if migrations haven't been run)
    prediction_count = 0
    if completed_experiments > 0:
        try:
            prediction_count = await db.scalar(
                select(func.count(Prediction.id))
                .join(ModelCheckpoint, Prediction.model_id == ModelCheckpoint.id)
                .join(Experiment, ModelCheckpoint.experiment_id == Experiment.id)
                .where(Experiment.project_id == project_id)
            ) or 0
        except Exception:
            await db.rollback()
            prediction_count = 0

    # Check AL sessions/iterations
    al_session = (await db.execute(
        select(ALSession)
        .where(ALSession.project_id == project_id)
        .order_by(ALSession.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()

    current_iteration = al_session.current_iteration if al_session else 0

    # Check active queues
    active_queues = (await db.execute(
        select(AnnotationQueue).where(
            AnnotationQueue.project_id == project_id,
            AnnotationQueue.status == "active",
        )
    )).scalars().all()

    # Infer current step (new flow)
    if image_count == 0:
        current_step = 1  # Need to import data
    elif not has_test:
        current_step = 2  # Need to build test set
    elif not test_completed:
        current_step = 2  # Need to finish annotating test set
    elif not has_train:
        current_step = 3  # Need to build train set
    elif not train_completed:
        current_step = 3  # Need to finish annotating train set
    elif completed_experiments == 0:
        current_step = 4  # Need to train
    elif prediction_count == 0:
        current_step = 5  # Need to run inference
    else:
        current_step = 6  # Ready to decide

    # Class distribution
    class_dist = await _get_class_distribution(db, project_id)

    return {
        "current_step": current_step,
        "current_iteration": current_iteration,
        "session_id": str(al_session.id) if al_session else None,
        "steps": {
            "import_data": {"completed": image_count > 0, "count": image_count},
            "build_test": {
                "completed": test_completed,
                "test_count": len(test_datasets),
                "total_images": test_total_count,
                "labeled_count": test_labeled_count,
            },
            "build_train": {
                "completed": train_completed,
                "train_count": len(train_datasets),
                "total_images": train_total_count,
                "labeled_count": train_labeled_count,
            },
            "train": {"completed": completed_experiments > 0, "count": completed_experiments},
            "evaluate": {"completed": prediction_count > 0, "count": prediction_count},
            "decide": {"completed": False},
        },
        "active_queues": [
            {
                "id": str(q.id),
                "name": q.name,
                "queue_type": q.queue_type,
                "total_items": q.total_items,
                "completed_items": q.completed_items,
            }
            for q in active_queues
        ],
        "class_distribution": class_dist,
    }


async def _get_class_distribution(db: AsyncSession, project_id: UUID) -> dict:
    """Get the class distribution of labeled images."""
    labels = (await db.execute(
        select(Label).where(Label.project_id == project_id, Label.is_active == True)
        .order_by(Label.sort_order)
    )).scalars().all()

    dist = {}
    for label in labels:
        count = await db.scalar(
            select(func.count(Annotation.id)).where(
                Annotation.label_id == label.id,
                Annotation.is_ignored == False,
            )
        ) or 0
        dist[label.name] = {"label_id": str(label.id), "count": count}

    total = sum(d["count"] for d in dist.values())
    for name, info in dist.items():
        info["ratio"] = round(info["count"] / total, 4) if total > 0 else 0

    if dist:
        ratios = [d["ratio"] for d in dist.values() if d["count"] > 0]
        imbalance_ratio = min(ratios) / max(ratios) if ratios and max(ratios) > 0 else 0
    else:
        imbalance_ratio = 0

    return {
        "labels": dist,
        "total_labeled": total,
        "imbalance_ratio": round(imbalance_ratio, 3),
        "is_severely_imbalanced": imbalance_ratio < 0.3 if total > 0 else False,
    }


# ==============================================================================
# Multi-Strategy Queue Generation
# ==============================================================================


async def _cleanup_old_queues(
    db: AsyncSession,
    project_id: UUID,
    queue_type_prefix: str,
) -> int:
    """Delete old active queues matching prefix.

    Items are cascade-deleted at DB level (AnnotationQueueItem.queue_id CASCADE).
    Returns the number of queues deleted.
    """
    from sqlalchemy import delete as sa_delete

    # Find IDs first
    old_ids = [
        r[0] for r in (await db.execute(
            select(AnnotationQueue.id).where(
                AnnotationQueue.project_id == project_id,
                AnnotationQueue.status.in_(["active", "completed"]),
                AnnotationQueue.queue_type.startswith(queue_type_prefix),
            )
        )).all()
    ]

    if not old_ids:
        return 0

    # Delete items explicitly (some DBs don't honour FK CASCADE via ORM delete)
    await db.execute(
        sa_delete(AnnotationQueueItem).where(
            AnnotationQueueItem.queue_id.in_(old_ids)
        )
    )
    result = await db.execute(
        sa_delete(AnnotationQueue).where(
            AnnotationQueue.id.in_(old_ids)
        )
    )
    await db.flush()

    count = result.rowcount  # type: ignore[union-attr]
    logger.info(
        "Cleaned up %d old '%s*' queues for project %s",
        count, queue_type_prefix, project_id,
    )
    return count


async def generate_refine_queues(
    db: AsyncSession,
    project_id: UUID,
    session_id: UUID | None,
    model_id: UUID,
    train_dataset_id: UUID,
    max_per_queue: int = 50,
) -> list[AnnotationQueue]:
    """Generate multiple strategy-based queues for the REFINE phase.

    Strategies (ranked by priority, each image goes to exactly one queue):
    1. Prediction Contradiction: model predicts different label than annotation
    2. Low Confidence: model is least confident on these training samples
    3. High Entropy: model prediction has highest entropy

    Uses top-N ranking (no hard thresholds) so queues are always non-empty
    as long as predictions exist. Minimum 5 items per queue when available.
    """
    # Clean up old refine queues first
    await _cleanup_old_queues(db, project_id, "refine_")

    train_image_ids = [
        r[0] for r in (await db.execute(
            select(DatasetImage.image_id)
            .where(DatasetImage.dataset_id == train_dataset_id)
        )).all()
    ]

    if not train_image_ids:
        return []

    preds = (await db.execute(
        select(Prediction).where(
            Prediction.model_id == model_id,
            Prediction.image_id.in_(train_image_ids),
        )
    )).scalars().all()
    pred_map = {p.image_id: p for p in preds}

    if not pred_map:
        logger.warning("No predictions found for model %s on training dataset %s", model_id, train_dataset_id)
        return []

    annotations_map: dict[UUID, Annotation] = {}
    for img_id in train_image_ids:
        ann = (await db.execute(
            select(Annotation).where(Annotation.image_id == img_id)
            .order_by(Annotation.version.desc())
        )).scalars().first()
        if ann and not ann.is_ignored:
            annotations_map[img_id] = ann

    # Collect ALL candidates per strategy (no threshold filtering, rank by score)
    contradiction_all: list[tuple[UUID, float]] = []
    low_conf_all: list[tuple[UUID, float]] = []
    high_entropy_all: list[tuple[UUID, float]] = []

    for img_id in train_image_ids:
        pred = pred_map.get(img_id)
        ann = annotations_map.get(img_id)
        if not pred or not ann:
            continue

        # Contradiction score: model prediction differs from annotation
        is_contradiction = (
            pred.predicted_label_id
            and ann.label_id
            and pred.predicted_label_id != ann.label_id
        )
        if is_contradiction:
            # Score by confidence (higher confidence + wrong = more problematic)
            contradiction_all.append((img_id, pred.confidence or 0.0))

        # Low confidence score (higher = more uncertain)
        lc = pred.uncertainty_least_conf or 0.0
        low_conf_all.append((img_id, lc))

        # High entropy score (higher = more uncertain)
        ent = pred.uncertainty_entropy or 0.0
        high_entropy_all.append((img_id, ent))

    # Sort each list by score descending, then assign to queues with exclusion
    contradiction_all.sort(key=lambda x: x[1], reverse=True)
    low_conf_all.sort(key=lambda x: x[1], reverse=True)
    high_entropy_all.sort(key=lambda x: x[1], reverse=True)

    assigned: set[UUID] = set()
    queues: list[AnnotationQueue] = []
    min_items = 5  # Always include at least this many (if available)

    # Queue 1: Contradictions (all of them — these are hard errors)
    contradiction_items = []
    for img_id, score in contradiction_all:
        if img_id not in assigned:
            contradiction_items.append((img_id, score))
            assigned.add(img_id)
            if len(contradiction_items) >= max_per_queue:
                break

    # Queue 2: Low confidence (top-N most uncertain, excluding already assigned)
    low_conf_items = []
    for img_id, score in low_conf_all:
        if img_id not in assigned:
            low_conf_items.append((img_id, score))
            assigned.add(img_id)
            if len(low_conf_items) >= max_per_queue:
                break

    # Queue 3: High entropy (top-N, excluding already assigned)
    high_entropy_items = []
    for img_id, score in high_entropy_all:
        if img_id not in assigned:
            high_entropy_items.append((img_id, score))
            assigned.add(img_id)
            if len(high_entropy_items) >= max_per_queue:
                break

    queue_specs = [
        ("预测矛盾", "refine_contradiction", contradiction_items),
        ("高不确定性", "refine_low_conf", low_conf_items),
        ("高熵样本", "refine_high_entropy", high_entropy_items),
    ]

    for name, qtype, items in queue_specs:
        if not items:
            continue
        # Take at least min_items even if scores are low
        take = max(min_items, len([i for i in items if i[1] > 0]))
        items = items[:min(take, max_per_queue)]
        if items:
            q = await _create_queue(db, project_id, session_id, name, qtype, items)
            queues.append(q)

    # Fallback: if no queues generated (very unlikely but possible with 0 preds),
    # create a single "review" queue with a random sample of training images
    if not queues and pred_map:
        all_scored = sorted(
            [(img_id, (pred_map[img_id].uncertainty_entropy or 0.0))
             for img_id in train_image_ids if img_id in pred_map],
            key=lambda x: x[1],
            reverse=True,
        )[:max_per_queue]
        if all_scored:
            q = await _create_queue(
                db, project_id, session_id, "综合审查",
                "refine_review", all_scored,
            )
            queues.append(q)

    await db.flush()
    return queues


async def generate_expansion_queues(
    db: AsyncSession,
    project_id: UUID,
    session_id: UUID | None,
    n_total_samples: int = 200,
    max_per_queue: int = 0,  # 0 = auto (no hard cap per queue)
) -> list[AnnotationQueue]:
    """Generate multiple strategy-based queues for the EXPANSION phase.

    Distribution-aware sampling with dynamic budget allocation.
    If no predictions exist on pool, allocates the full budget to
    diversity sampling (embedding-based if available, else random).

    max_per_queue=0 means each queue can use up to its full budget.
    """
    # Clean up old expansion queues first
    await _cleanup_old_queues(db, project_id, "expand_")

    assigned_ids_subq = select(DatasetImage.image_id)
    pool_result = await db.execute(
        select(Image.id).where(
            Image.project_id == project_id,
            Image.status == "unlabeled",
            ~Image.id.in_(assigned_ids_subq),
        )
    )
    pool_ids = [r[0] for r in pool_result.all()]

    if not pool_ids:
        raise ValueError("No unlabeled images in pool")

    logger.info(
        "Expansion pool: %d unlabeled images available, requesting %d samples",
        len(pool_ids), n_total_samples,
    )

    # Cap at available pool size
    n_total_samples = min(n_total_samples, len(pool_ids))

    # Check for existing predictions on pool
    pred_result = await db.execute(
        select(Prediction).where(Prediction.image_id.in_(pool_ids))
    )
    pool_preds = {p.image_id: p for p in pred_result.scalars().all()}
    has_predictions = len(pool_preds) >= len(pool_ids) * 0.3  # at least 30% coverage

    logger.info(
        "Pool predictions: %d/%d images (%.0f%% coverage, %s)",
        len(pool_preds), len(pool_ids),
        len(pool_preds) / max(len(pool_ids), 1) * 100,
        "sufficient" if has_predictions else "insufficient — using diversity-only",
    )

    class_dist = await _get_class_distribution(db, project_id)
    is_imbalanced = class_dist.get("is_severely_imbalanced", False)

    assigned: set[UUID] = set()
    queues: list[AnnotationQueue] = []

    if has_predictions:
        # ── Multi-strategy mode (predictions available) ──
        if is_imbalanced:
            uncertainty_budget = int(n_total_samples * 0.30)
            balance_budget = int(n_total_samples * 0.40)
            diversity_budget = n_total_samples - uncertainty_budget - balance_budget
        else:
            uncertainty_budget = int(n_total_samples * 0.45)
            balance_budget = int(n_total_samples * 0.15)
            diversity_budget = n_total_samples - uncertainty_budget - balance_budget

        cap = max_per_queue if max_per_queue > 0 else n_total_samples

        # 1. Uncertainty queue (margin-based: lower margin = more uncertain)
        uncertainty_items: list[tuple[UUID, float]] = []
        for img_id in pool_ids:
            pred = pool_preds.get(img_id)
            if pred and pred.uncertainty_margin is not None:
                uncertainty_items.append((img_id, 1.0 - pred.uncertainty_margin))

        uncertainty_items.sort(key=lambda x: x[1], reverse=True)
        selected = uncertainty_items[:min(uncertainty_budget, cap)]
        for img_id, _ in selected:
            assigned.add(img_id)

        if selected:
            q = await _create_queue(
                db, project_id, session_id, "不确定性采样",
                "expand_uncertainty", selected,
            )
            queues.append(q)
            logger.info("Uncertainty queue: %d items", len(selected))

        # 2. Balance queue (boost minority class)
        remaining_for_balance = [pid for pid in pool_ids if pid not in assigned]
        if class_dist.get("labels"):
            label_counts = class_dist["labels"]
            if label_counts:
                min_class = min(label_counts.values(), key=lambda x: x["count"])
                min_label_id = min_class.get("label_id")

                balance_items: list[tuple[UUID, float]] = []
                for img_id in remaining_for_balance:
                    pred = pool_preds.get(img_id)
                    if pred and pred.predicted_label_id and str(pred.predicted_label_id) == min_label_id:
                        balance_items.append((img_id, pred.confidence or 0.0))

                balance_items.sort(key=lambda x: x[1], reverse=True)
                selected = balance_items[:min(balance_budget, cap)]
                for img_id, _ in selected:
                    assigned.add(img_id)

                if selected:
                    q = await _create_queue(
                        db, project_id, session_id, f"平衡采样（补充少数类）",
                        "expand_balance", selected,
                    )
                    queues.append(q)
                    logger.info("Balance queue: %d items", len(selected))

        # 3. Diversity queue (remaining budget)
        diversity_budget = n_total_samples - len(assigned)  # recalculate remaining
        if diversity_budget > 0:
            diversity_items = await _diversity_sample(
                db, project_id, pool_ids, assigned, diversity_budget,
            )
            if diversity_items:
                q = await _create_queue(
                    db, project_id, session_id, "多样性采样",
                    "expand_diversity", diversity_items,
                )
                queues.append(q)
                logger.info("Diversity queue: %d items", len(diversity_items))
    else:
        # ── No-prediction mode: full budget to diversity ──
        diversity_items = await _diversity_sample(
            db, project_id, pool_ids, assigned, n_total_samples,
        )
        if diversity_items:
            q = await _create_queue(
                db, project_id, session_id, "多样性采样（全量）",
                "expand_diversity", diversity_items,
            )
            queues.append(q)
            logger.info("Diversity-only queue (no predictions): %d items", len(diversity_items))

    total_sampled = sum(q.total_items for q in queues)
    logger.info(
        "Expansion queues: %d queues, %d/%d total samples",
        len(queues), total_sampled, n_total_samples,
    )

    await db.flush()
    return queues


async def _diversity_sample(
    db: AsyncSession,
    project_id: UUID,
    pool_ids: list[UUID],
    already_assigned: set[UUID],
    budget: int,
) -> list[tuple[UUID, float]]:
    """Sample diverse images using embeddings (if available) or random fallback.

    Uses a greedy farthest-point strategy on CLIP embeddings to maximize
    coverage of the feature space.
    """
    from app.models.image import ImageEmbedding

    candidates = [pid for pid in pool_ids if pid not in already_assigned]
    if not candidates:
        return []

    budget = min(budget, len(candidates))

    # Try embedding-based diversity sampling
    emb_result = await db.execute(
        select(ImageEmbedding.image_id, ImageEmbedding.embedding)
        .where(ImageEmbedding.image_id.in_(candidates))
    )
    emb_rows = emb_result.all()

    if len(emb_rows) >= budget * 0.5:
        # Enough embeddings for diversity sampling
        logger.info(
            "Diversity: using %d embeddings (farthest-point sampling)",
            len(emb_rows),
        )
        emb_map: dict[UUID, np.ndarray] = {}
        for img_id, emb_bytes in emb_rows:
            try:
                vec = np.frombuffer(emb_bytes, dtype=np.float32)
                emb_map[img_id] = vec / (np.linalg.norm(vec) + 1e-8)
            except Exception:
                continue

        if len(emb_map) >= 2:
            # Greedy farthest-point sampling (vectorized for performance)
            ids_with_emb = list(emb_map.keys())

            # If pool is very large, pre-sample to cap computation
            MAX_CANDIDATES = 2000
            if len(ids_with_emb) > MAX_CANDIDATES:
                ids_with_emb = random.sample(ids_with_emb, MAX_CANDIDATES)

            # Build matrix for vectorized distance computation
            id_list = ids_with_emb
            mat = np.stack([emb_map[i] for i in id_list])  # (N, D)

            first_idx = random.randint(0, len(id_list) - 1)
            selected_ids = [id_list[first_idx]]
            selected_vecs = [mat[first_idx]]

            # Track min distance from each point to the selected set
            min_dists = np.full(len(id_list), np.inf)
            chosen_set = {first_idx}

            for _ in range(min(budget - 1, len(id_list) - 1)):
                # Update min distances with the last selected point
                last_vec = selected_vecs[-1]
                cos_sim = mat @ last_vec  # (N,)
                dists = 1.0 - cos_sim
                min_dists = np.minimum(min_dists, dists)

                # Mask already chosen
                masked = min_dists.copy()
                for ci in chosen_set:
                    masked[ci] = -np.inf

                best_idx = int(np.argmax(masked))
                if masked[best_idx] <= 0:
                    break

                chosen_set.add(best_idx)
                selected_ids.append(id_list[best_idx])
                selected_vecs.append(mat[best_idx])

            # Fill remaining budget with random candidates (no embedding)
            remaining_budget = budget - len(selected_ids)
            if remaining_budget > 0:
                no_emb = [c for c in candidates if c not in set(selected_ids)]
                extra = random.sample(no_emb, min(remaining_budget, len(no_emb)))
                selected_ids.extend(extra)

            # Score: higher index = less diverse (first picked = most diverse)
            items = [
                (img_id, round(1.0 - i / max(len(selected_ids), 1), 4))
                for i, img_id in enumerate(selected_ids)
            ]
            return items[:budget]

    # Fallback: random sampling
    logger.info("Diversity: fallback to random sampling (%d items)", budget)
    random_selected = random.sample(candidates, budget)
    return [(img_id, round(random.random(), 4)) for img_id in random_selected]


async def _create_queue(
    db: AsyncSession,
    project_id: UUID,
    session_id: UUID | None,
    name: str,
    queue_type: str,
    items: list[tuple[UUID, float]],
) -> AnnotationQueue:
    """Helper to create a queue with items."""
    queue = AnnotationQueue(
        id=uuid4(),
        project_id=project_id,
        session_id=session_id,
        name=name,
        queue_type=queue_type,
        status="active",
        total_items=len(items),
    )
    db.add(queue)
    await db.flush()

    for img_id, score in items:
        item = AnnotationQueueItem(
            id=uuid4(),
            queue_id=queue.id,
            image_id=img_id,
            priority=score,
            status="pending",
        )
        db.add(item)

    return queue
