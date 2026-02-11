"""Diversity-based sampling strategies."""
import numpy as np


def coreset_greedy(
    embeddings: np.ndarray,
    labeled_indices: list[int],
    n_samples: int,
) -> list[int]:
    """k-Center Greedy (CoreSet) sampling."""
    n = embeddings.shape[0]
    if n == 0:
        return []
    labeled_set = set(labeled_indices) if labeled_indices else {0}

    # Initialize distances
    distances = np.full(n, np.inf)
    for idx in labeled_set:
        dist = np.linalg.norm(embeddings - embeddings[idx], axis=1)
        distances = np.minimum(distances, dist)

    selected = []
    for _ in range(n_samples):
        candidates = np.array([i for i in range(n) if i not in labeled_set])
        if len(candidates) == 0:
            break
        best = candidates[np.argmax(distances[candidates])]
        selected.append(int(best))
        labeled_set.add(int(best))
        dist = np.linalg.norm(embeddings - embeddings[best], axis=1)
        distances = np.minimum(distances, dist)

    return selected
