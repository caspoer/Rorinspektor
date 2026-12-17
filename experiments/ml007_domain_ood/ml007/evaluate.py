"""Evaluate one already-defined fold without training or mutating its inputs."""
from __future__ import annotations

import numpy as np

from . import metrics, ood


_MODELS = ("dinov2", "resnet50")
_ROLES = ("train", "validation", "adapt", "test")
_UNKNOWN = {"unknown", "ukjent", "uavklart", "unresolved", "none", "null", "n/a", "na"}


def _id(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or value.strip().casefold() in _UNKNOWN:
        raise ValueError(f"{key} must be a documented nonempty identifier")
    return value.strip()


def _validated_rows(roles):
    pipes, events = {}, {}
    for role, rows in roles.items():
        if not isinstance(rows, (list, tuple)) or (not rows and role != "adapt"):
            raise ValueError(f"{role} must be a nonempty list (adapt may be empty)")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("each record must be a mapping")
            pipe, event = _id(row, "pipe_id"), _id(row, "event_id")
            if pipe in pipes and pipes[pipe] != role:
                raise ValueError(f"pipe {pipe!r} crosses roles")
            if event in events:
                raise ValueError(f"event {event!r} is duplicated or crosses roles; provide one row per event")
            pipes[pipe], events[event] = role, role
            labels = np.asarray(row.get("labels"), dtype=float)
            if labels.shape != (2,) or not np.isfinite(labels).all() or not np.isin(labels, (0, 1)).all():
                raise ValueError("each event needs fully observed binary TK/RE labels")
            for key in ("embeddings", "probabilities"):
                if not isinstance(row.get(key), dict) or set(row[key]) != set(_MODELS):
                    raise ValueError(f"{key} must contain exactly dinov2 and resnet50")
                for model in _MODELS:
                    array = np.asarray(row[key][model], dtype=float)
                    if array.ndim != 1 or not array.size or not np.isfinite(array).all():
                        raise ValueError(f"{key} must contain finite nonempty vectors")
                    if key == "probabilities" and (array.shape != (2,) or np.any((array < 0) | (array > 1))):
                        raise ValueError("probabilities must contain TK and RE values in [0,1]")


def _matrix(rows, field, model=None):
    try:
        return np.stack([np.asarray(row[field] if model is None else row[field][model], dtype=float) for row in rows])
    except ValueError as exc:
        raise ValueError(f"inconsistent {field} vector dimensions") from exc


def evaluate_fold(train, validation, adapt, test, *, thresholds, k=2, regularization=0.1):
    """Evaluate supplied fixed predictions/embeddings; never fit a classifier.

    train embeddings alone define reference distributions. validation is the
    independent ID comparison, untouched by model/hyperparameter/threshold
    selection, and test is held-out OOD. Adapt is checked for
    overlap but not used for scoring. FPR95 is descriptive, not a fitted
    deployment threshold. Each row must represent one QA'd event; the caller
    remains responsible for provenance, domain membership and preselection of
    hyperparameters, thresholds, embeddings and predictions.
    """
    roles = dict(zip(_ROLES, (train, validation, adapt, test)))
    _validated_rows(roles)
    if not isinstance(thresholds, dict) or set(thresholds) != set(_MODELS):
        raise ValueError("thresholds must be fixed for both dinov2 and resnet50")
    result = {"roles": {name: {"events": len(rows), "pipes": len({_id(row, 'pipe_id') for row in rows})}
                        for name, rows in roles.items()},
              "classification": {}, "ood": {},
              "scope": "fixed_predictions; train_reference_only; adapt_excluded; FPR95_descriptive"}
    truth_id, truth_out = _matrix(validation, "labels"), _matrix(test, "labels")
    for model in _MODELS:
        reference = _matrix(train, "embeddings", model)
        embeddings_id = _matrix(validation, "embeddings", model)
        embeddings_out = _matrix(test, "embeddings", model)
        prob_id = _matrix(validation, "probabilities", model)
        prob_out = _matrix(test, "probabilities", model)
        cls_id = metrics.evaluate_multilabel(truth_id, prob_id, thresholds[model])
        cls_out = metrics.evaluate_multilabel(truth_out, prob_out, thresholds[model])
        cls_id["worst_group"] = metrics.worst_group_f1(truth_id, prob_id, thresholds[model], [_id(r, "pipe_id") for r in validation])
        cls_out["worst_group"] = metrics.worst_group_f1(truth_out, prob_out, thresholds[model], [_id(r, "pipe_id") for r in test])
        included_id = cls_id["macro"]["f1_included_classes"]
        included_out = cls_out["macro"]["f1_included_classes"]
        same_classes = included_id == included_out and len(included_id) == 2
        result["classification"][model] = {"validation_id": cls_id, "test_ood": cls_out,
            "generalization_gap": metrics.generalization_gap(cls_id["macro"]["f1"], cls_out["macro"]["f1"]) if same_classes else None,
            "gap_note": "validation ID macro F1 minus test OOD macro F1" if same_classes else "undefined: both classes need positive support in both roles"}
        methods = {
            "cosine": (ood.cosine_distance(reference, embeddings_id), ood.cosine_distance(reference, embeddings_out)),
            "knn": (ood.knn_distance(reference, embeddings_id, k=k), ood.knn_distance(reference, embeddings_out, k=k)),
            "mahalanobis": (ood.mahalanobis_distance(reference, embeddings_id, regularization=regularization), ood.mahalanobis_distance(reference, embeddings_out, regularization=regularization)),
            "entropy": (ood.predictive_entropy(prob_id), ood.predictive_entropy(prob_out)),
        }
        result["ood"][model] = {name: ood.ood_metrics(a, b) for name, (a, b) in methods.items()}
    result["ood"]["disagreement"] = ood.ood_metrics(
        ood.model_disagreement(_matrix(validation, "probabilities", "dinov2"), _matrix(validation, "probabilities", "resnet50")),
        ood.model_disagreement(_matrix(test, "probabilities", "dinov2"), _matrix(test, "probabilities", "resnet50")))
    return result
