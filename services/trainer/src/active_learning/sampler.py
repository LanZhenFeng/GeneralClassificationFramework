"""Unified sampler interface for active learning."""
from __future__ import annotations

import numpy as np

from .strategies.uncertainty import entropy_sampling, least_confidence, margin_sampling
from .strategies.diversity import coreset_greedy
from .strategies.badge import badge_sampling
from .strategies.hybrid import hybrid_sampling


class ActiveLearningSampler:
    """Unified interface for all sampling strategies."""

    STRATEGIES = {
        "least_confidence",
        "margin",
        "entropy",
        "coreset",
        "badge",
        "hybrid",
        "random",
    }

    @staticmethod
    def sample(
        strategy: str,
        n_samples: int,
        probabilities: np.ndarray | None = None,
        embeddings: np.ndarray | None = None,
        gradient_embeddings: np.ndarray | None = None,
        labeled_indices: list[int] | None = None,
        **kwargs,
    ) -> list[int]:
        """Sample indices using the specified strategy."""
        labeled = labeled_indices or []

        if strategy == "random":
            n = (
                len(probabilities)
                if probabilities is not None
                else len(embeddings)
                if embeddings is not None
                else len(gradient_embeddings)
                if gradient_embeddings is not None
                else 0
            )
            pool = [i for i in range(n) if i not in labeled]
            np.random.shuffle(pool)
            return pool[:n_samples]

        if strategy in ("least_confidence", "margin", "entropy"):
            assert probabilities is not None
            if strategy == "least_confidence":
                scores = least_confidence(probabilities)
            elif strategy == "margin":
                scores = margin_sampling(probabilities)
            else:
                scores = entropy_sampling(probabilities)

            # Mask labeled
            for i in labeled:
                scores[i] = -np.inf
            return np.argsort(-scores)[:n_samples].tolist()

        if strategy == "coreset":
            assert embeddings is not None
            return coreset_greedy(embeddings, labeled, n_samples)

        if strategy == "badge":
            assert gradient_embeddings is not None
            return badge_sampling(gradient_embeddings, n_samples)

        if strategy == "hybrid":
            assert probabilities is not None and embeddings is not None
            return hybrid_sampling(
                probabilities, embeddings, labeled, n_samples, **kwargs
            )

        raise ValueError(f"Unknown strategy: {strategy}")
