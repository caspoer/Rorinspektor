"""OOD scores from fixed embeddings or fixed multilabel probabilities.

Functions are pure: reference statistics use only the supplied reference array.
Higher scores always indicate greater distance, uncertainty, or disagreement.
No models are loaded, fitted or modified here.
"""

from __future__ import annotations

import numpy as np


def _matrix(value, name):
    x = np.asarray(value, dtype=np.float64)
    if x.ndim != 2 or not x.shape[0] or not x.shape[1] or not np.isfinite(x).all():
        raise ValueError(f"{name} must be a non-empty, finite 2D array")
    return x


def _pair(reference, query):
    ref, qry = _matrix(reference, "reference"), _matrix(query, "query")
    if ref.shape[1] != qry.shape[1]:
        raise ValueError("reference and query dimensions differ")
    return ref, qry


def _normalized(x):
    lengths = np.linalg.norm(x, axis=1, keepdims=True)
    if np.any(lengths <= 1e-12):
        raise ValueError("cosine distance is undefined for zero vectors")
    return x / lengths


def cosine_distance(reference, query):
    """Cosine distance to the normalized mean of normalized reference rows."""
    ref, qry = _pair(reference, query)
    prototype = _normalized(ref).mean(axis=0, keepdims=True)
    prototype = _normalized(prototype)
    return 1.0 - np.clip((_normalized(qry) @ prototype.T)[:, 0], -1, 1)


def knn_distance(reference, query, k=2):
    """Euclidean distance to the k-th closest reference embedding.

    The caller must exclude a query's own event/pipe from reference when
    evaluating reference data. Features are not automatically normalized.
    """
    ref, qry = _pair(reference, query)
    if isinstance(k, bool) or not isinstance(k, (int, np.integer)) or not 1 <= k <= len(ref):
        raise ValueError("k must be an integer between 1 and reference size")
    squared = ((qry[:, None, :] - ref[None, :, :]) ** 2).sum(axis=2)
    return np.sqrt(np.partition(squared, k - 1, axis=1)[:, k - 1])


def mahalanobis_distance(reference, query, regularization=0.1):
    """Distance to the reference mean with shrinkage and a positive ridge.

    Covariance = (1-r)*sample_cov + r*mean_variance*I + 1e-8*I.
    The ridge handles constant features and small, rank-deficient samples.
    """
    ref, qry = _pair(reference, query)
    if len(ref) < 2:
        raise ValueError("at least two reference rows are required")
    r = float(regularization)
    if not np.isfinite(r) or not 0 < r <= 1:
        raise ValueError("regularization must be in (0, 1]")
    center = ref.mean(axis=0)
    centered = ref - center
    covariance = centered.T @ centered / (len(ref) - 1)
    scale = float(np.trace(covariance) / ref.shape[1])
    regularized = (1 - r) * covariance + (r * scale + 1e-8) * np.eye(ref.shape[1])
    delta = qry - center
    solved = np.linalg.solve(regularized, delta.T).T
    return np.sqrt(np.maximum(np.einsum("ij,ij->i", delta, solved), 0.0))


def _probabilities(value, name):
    x = _matrix(value, name)
    if np.any((x < 0) | (x > 1)):
        raise ValueError(f"{name} must contain probabilities in [0, 1]")
    return x


def predictive_entropy(probabilities):
    """Mean Bernoulli entropy across independent labels, in natural units."""
    p = _probabilities(probabilities, "probabilities")
    # Explicitly define 0*log(0)=0 without clipping deterministic predictions.
    h = np.zeros_like(p)
    positive = p > 0
    negative = p < 1
    h[positive] -= p[positive] * np.log(p[positive])
    h[negative] -= (1 - p[negative]) * np.log1p(-p[negative])
    return h.mean(axis=1)


def model_disagreement(probabilities_a, probabilities_b):
    """Mean absolute difference of paired per-class probabilities."""
    a, b = _probabilities(probabilities_a, "probabilities_a"), _probabilities(probabilities_b, "probabilities_b")
    if a.shape != b.shape:
        raise ValueError("probability matrices must have the same shape and order")
    return np.abs(a - b).mean(axis=1)


def _scores(value, name):
    x = np.asarray(value, dtype=np.float64)
    if x.ndim != 1 or not x.size or not np.isfinite(x).all():
        raise ValueError(f"{name} must be a non-empty finite 1D array")
    return x


def ood_metrics(id_scores, ood_scores):
    """AUROC and FPR95 with OOD positive and high score indicating OOD.

    AUROC uses pairwise ranking with half credit for ties. FPR95 uses the
    highest observed OOD threshold that attains >=95% OOD recall. All ties
    at threshold are included (>=), without interpolation. This is a test-set
    descriptive metric, not a deployment threshold.
    """
    ins, outs = _scores(id_scores, "id_scores"), _scores(ood_scores, "ood_scores")
    comparisons = outs[:, None] - ins[None, :]
    auc = float(((comparisons > 0).sum() + 0.5 * (comparisons == 0).sum()) / comparisons.size)
    candidates = np.unique(outs)[::-1]
    threshold = next(float(t) for t in candidates if np.mean(outs >= t) >= 0.95)
    return {"auroc": auc, "fpr95": float(np.mean(ins >= threshold)),
            "fpr95_threshold": threshold, "ood_recall_at_threshold": float(np.mean(outs >= threshold)),
            "n_id": int(ins.size), "n_ood": int(outs.size),
            "threshold_rule": "highest_observed_ood_score_with_recall_at_least_0.95; ties_included; no_interpolation"}
