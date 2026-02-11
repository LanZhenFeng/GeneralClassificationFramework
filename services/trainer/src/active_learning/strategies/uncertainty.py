"""Uncertainty-based sampling strategies."""
import numpy as np


def least_confidence(probabilities: np.ndarray) -> np.ndarray:
    """1 - max(P(y|x))"""
    return 1.0 - np.max(probabilities, axis=1)


def margin_sampling(probabilities: np.ndarray) -> np.ndarray:
    """1 - (P1 - P2) where P1, P2 are top-2 probabilities."""
    sorted_probs = np.sort(probabilities, axis=1)
    return 1.0 - (sorted_probs[:, -1] - sorted_probs[:, -2])


def entropy_sampling(probabilities: np.ndarray) -> np.ndarray:
    """-sum(P * log(P))"""
    probs = np.clip(probabilities, 1e-10, 1.0)
    return -np.sum(probs * np.log(probs), axis=1)
