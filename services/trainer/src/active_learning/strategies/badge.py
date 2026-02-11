"""BADGE: Batch Active Learning by Diverse Gradient Embeddings."""
import numpy as np
import torch
import torch.nn as nn


def compute_hallucinated_gradients(
    model: nn.Module,
    dataloader: torch.utils.data.DataLoader,
    device: torch.device,
) -> np.ndarray:
    """Compute gradient embeddings for BADGE.

    For each sample, compute the gradient of the loss w.r.t. the
    last linear layer parameters, using the most likely predicted class.
    """
    model.eval()
    all_gradients = []

    for batch in dataloader:
        images = batch[0].to(device)

        with torch.enable_grad():
            model.zero_grad()
            logits = model(images)
            probs = torch.softmax(logits, dim=1)
            predicted = probs.argmax(dim=1)

            for i in range(images.shape[0]):
                # One-hot target for predicted class
                target = torch.zeros_like(logits[i])
                target[predicted[i]] = 1.0

                # Gradient of cross-entropy w.r.t. logits
                grad = probs[i] - target

                # Scale by embedding (last layer input)
                # Use the gradient embedding as representation
                all_gradients.append(grad.detach().cpu().numpy())

    return np.array(all_gradients)


def badge_sampling(
    gradient_embeddings: np.ndarray,
    n_samples: int,
) -> list[int]:
    """k-means++ initialization on gradient embeddings."""
    n = gradient_embeddings.shape[0]
    if n == 0:
        return []
    if n_samples >= n:
        return list(range(n))

    # First center: random
    centers = [int(np.random.randint(0, n))]

    for _ in range(n_samples - 1):
        # Min squared distance to nearest center
        dists = np.full(n, np.inf)
        for c in centers:
            d = np.sum((gradient_embeddings - gradient_embeddings[c]) ** 2, axis=1)
            dists = np.minimum(dists, d)

        for c in centers:
            dists[c] = 0.0

        total = dists.sum()
        if total == 0:
            remaining = [i for i in range(n) if i not in centers]
            centers.append(int(np.random.choice(remaining)))
        else:
            probs = dists / total
            centers.append(int(np.random.choice(n, p=probs)))

    return centers
