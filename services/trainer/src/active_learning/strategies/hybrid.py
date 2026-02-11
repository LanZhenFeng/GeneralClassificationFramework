"""Hybrid sampling strategies combining uncertainty and diversity."""
import numpy as np

from .uncertainty import least_confidence, entropy_sampling
from .diversity import coreset_greedy


def hybrid_sampling(
    probabilities: np.ndarray,
    embeddings: np.ndarray,
    labeled_indices: list[int],
    n_samples: int,
    uncertainty_weight: float = 0.5,
    uncertainty_method: str = "entropy",
) -> list[int]:
    """Combined uncertainty + diversity sampling.

    1. Score all samples by uncertainty
    2. Pre-filter top-k candidates (2x n_samples) by uncertainty
    3. Apply CoreSet on filtered candidates for diversity
    """
    # Uncertainty scores
    if uncertainty_method == "entropy":
        scores = entropy_sampling(probabilities)
    else:
        scores = least_confidence(probabilities)

    # Pre-filter by uncertainty
    pre_k = min(n_samples * 3, len(scores))
    candidates = np.argsort(-scores)[:pre_k].tolist()

    # Apply diversity on candidates
    candidate_embeddings = embeddings[candidates]
    candidate_labeled = [candidates.index(i) for i in labeled_indices if i in candidates]

    selected_in_candidates = coreset_greedy(
        candidate_embeddings, candidate_labeled, n_samples
    )

    return [candidates[i] for i in selected_in_candidates]
