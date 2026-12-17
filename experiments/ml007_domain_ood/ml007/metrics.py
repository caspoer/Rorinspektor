"""Classification metrics for fixed predictions and externally chosen thresholds.

This module never fits a model, chooses a threshold, or changes source data.
Macro metrics average defined class values only and expose the included classes.
"""
from __future__ import annotations

import numpy as np


def _inputs(y_true, probabilities, thresholds, class_names):
    names = tuple(class_names)
    if not names or any(not isinstance(n, str) or not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError("class_names must contain unique nonempty names")
    try:
        y = np.asarray(y_true, dtype=float)
        p = np.asarray(probabilities, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("labels and probabilities must be numeric") from exc
    if y.ndim != 2 or y.shape[0] == 0 or y.shape[1] != len(names) or p.shape != y.shape:
        raise ValueError("expected nonempty [observations, classes] matrices of equal shape")
    if not np.isfinite(y).all() or not np.isin(y, (0, 1)).all():
        raise ValueError("labels must be fully observed binary values")
    if not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("probabilities must be finite and in [0, 1]")
    try:
        if isinstance(thresholds, dict):
            if set(thresholds) != set(names):
                raise ValueError("threshold keys must match class names")
            t = np.asarray([thresholds[n] for n in names], dtype=float)
        else:
            t = np.asarray(thresholds, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid thresholds") from exc
    if t.shape != (len(names),) or not np.isfinite(t).all() or np.any((t < 0) | (t > 1)):
        raise ValueError("thresholds must be one finite value per class in [0, 1]")
    return y.astype(np.int8), p, t, names


def _average_precision(y, p):
    positives = int(y.sum())
    if not positives:
        return None
    # Include tied scores at once: precision-recall is independent of tie order.
    order = np.argsort(-p, kind="stable")
    sorted_p, sorted_y = p[order], y[order]
    ends = np.r_[np.flatnonzero(np.diff(sorted_p)), len(y) - 1]
    tp = np.cumsum(sorted_y)[ends]
    return float(np.sum(np.diff(np.r_[0, tp]) * tp / (ends + 1)) / positives)


def evaluate_multilabel(y_true, probabilities, thresholds, class_names=("TK", "RE"), bins=10):
    """Return fixed-threshold per-class results and macros over defined classes.

    PR-AUC is step-wise average precision, with tied scores grouped. A class
    without positives has undefined recall, F1 and AP, reported as None.
    Brier and uniform-bin ECE are defined whenever observations are present.
    """
    y, p, t, names = _inputs(y_true, probabilities, thresholds, class_names)
    if not isinstance(bins, int) or isinstance(bins, bool) or bins < 1:
        raise ValueError("bins must be a positive integer")
    per_class = {}
    for i, name in enumerate(names):
        truth = y[:, i].astype(bool)
        predicted = p[:, i] >= t[i]
        tp = int(np.sum(truth & predicted))
        fp = int(np.sum(~truth & predicted))
        fn = int(np.sum(truth & ~predicted))
        tn = int(np.sum(~truth & ~predicted))
        positives, negatives = tp + fn, tn + fp
        recall = tp / positives if positives else None
        f1 = 2 * tp / (2 * tp + fp + fn) if positives else None
        idx = np.minimum((p[:, i] * bins).astype(int), bins - 1)
        ece = sum(float(np.mean(idx == b)) * abs(float(p[idx == b, i].mean()) - float(y[idx == b, i].mean()))
                  for b in range(bins) if np.any(idx == b))
        per_class[name] = {
            "threshold": float(t[i]), "positive": positives, "negative": negatives,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "f1": f1, "recall": recall, "pr_auc": _average_precision(y[:, i], p[:, i]),
            "brier": float(np.mean((p[:, i] - y[:, i]) ** 2)), "ece": ece,
        }
    macro = {}
    for metric in ("f1", "recall", "pr_auc", "brier", "ece"):
        included = [name for name in names if per_class[name][metric] is not None]
        macro[metric] = float(np.mean([per_class[name][metric] for name in included])) if included else None
        macro[f"{metric}_included_classes"] = included
    return {"samples": len(y), "bins": bins, "per_class": per_class, "macro": macro}


def worst_group_f1(y_true, probabilities, thresholds, groups, class_names=("TK", "RE"), min_per_outcome=1):
    """Worst macro-F1 among groups with sufficient positives AND negatives per class.

    Excluded groups and supports are returned to make undefined groups visible.
    The grouping unit and minimum support must be defined before evaluation.
    """
    y, p, t, names = _inputs(y_true, probabilities, thresholds, class_names)
    if not isinstance(min_per_outcome, int) or isinstance(min_per_outcome, bool) or min_per_outcome < 1:
        raise ValueError("min_per_outcome must be a positive integer")
    group_list = list(groups)
    if len(group_list) != len(y) or any(not isinstance(g, str) or not g.strip() for g in group_list):
        raise ValueError("each observation must have a nonempty group ID")
    group_array = np.asarray(group_list)
    eligible, excluded = {}, {}
    for group in sorted(set(group_list)):
        mask = group_array == group
        result = evaluate_multilabel(y[mask], p[mask], t, names)
        insufficient = {name: {"positive": result["per_class"][name]["positive"],
                               "negative": result["per_class"][name]["negative"]}
                        for name in names
                        if min(result["per_class"][name]["positive"], result["per_class"][name]["negative"]) < min_per_outcome}
        if insufficient:
            excluded[group] = insufficient
        else:
            eligible[group] = result["macro"]["f1"]
    return {"worst_group_f1": min(eligible.values()) if eligible else None,
            "eligible": eligible, "excluded_insufficient_support": excluded,
            "min_per_outcome": min_per_outcome}


def generalization_gap(source_macro_f1, target_macro_f1):
    """Source minus target F1; undefined inputs propagate as None."""
    if source_macro_f1 is None or target_macro_f1 is None:
        return None
    try:
        source, target = float(source_macro_f1), float(target_macro_f1)
    except (TypeError, ValueError) as exc:
        raise ValueError("F1 values must be numeric") from exc
    if not np.isfinite([source, target]).all() or not (0 <= source <= 1 and 0 <= target <= 1):
        raise ValueError("F1 values must be finite and in [0, 1]")
    return source - target
