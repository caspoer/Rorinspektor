"""Avhengighetslette multilabel-metrikker med valideringsbasert terskelvalg."""

from __future__ import annotations

from typing import Any


def _arrays(y_true, scores):
    import numpy as np

    truth = np.asarray(y_true)
    probabilities = np.asarray(scores, dtype=np.float64)
    if truth.shape != probabilities.shape or truth.ndim != 1:
        raise ValueError(f"Forventet to 1D-arrays med lik form; fikk {truth.shape}/{probabilities.shape}")
    if not set(np.unique(truth)).issubset({0, 1}):
        raise ValueError("y_true må være binær")
    if not np.all(np.isfinite(probabilities)) or np.any((probabilities < 0) | (probabilities > 1)):
        raise ValueError("scores må være endelige sannsynligheter mellom 0 og 1")
    return truth.astype(np.int64), probabilities


def binary_confusion(y_true, scores, threshold: float) -> dict[str, int]:
    import numpy as np

    truth, probabilities = _arrays(y_true, scores)
    if not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("threshold må være endelig og mellom 0 og 1")
    predicted = probabilities >= threshold
    return {
        "tn": int(((truth == 0) & ~predicted).sum()),
        "fp": int(((truth == 0) & predicted).sum()),
        "fn": int(((truth == 1) & ~predicted).sum()),
        "tp": int(((truth == 1) & predicted).sum()),
    }


def score_confusion(confusion: dict[str, int]) -> dict[str, float]:
    tp, fp, fn = confusion["tp"], confusion["fp"], confusion["fn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def pr_auc(y_true, scores) -> float | None:
    """Gjennomsnittlig presisjon (step-wise PR-AUC), uten scikit-learn."""
    import numpy as np

    truth, probabilities = _arrays(y_true, scores)
    positives = int(truth.sum())
    if positives == 0:
        return None
    order = np.argsort(-probabilities, kind="mergesort")
    ranked = truth[order]
    sorted_scores = probabilities[order]
    # A threshold includes every observation tied at that score.
    group_ends = np.r_[np.flatnonzero(np.diff(sorted_scores)), len(ranked) - 1]
    cumulative_tp = np.cumsum(ranked)[group_ends]
    group_positives = np.diff(np.r_[0, cumulative_tp])
    precision = cumulative_tp / (group_ends + 1)
    return float(np.sum(group_positives * precision) / positives)


THRESHOLD_SELECTION_RULE = "max_f1_then_recall_precision_higher_threshold"
# Navnet configene skal bruke i `evaluation.threshold_selection` (per klasse).
CONFIG_THRESHOLD_SELECTION = f"per_class_{THRESHOLD_SELECTION_RULE}"


def validate_threshold_selection(config: dict[str, Any]) -> None:
    """Stopp hvis configen beskriver en annen terskelregel enn koden bruker."""
    declared = config.get("evaluation", {}).get("threshold_selection")
    if declared is not None and declared != CONFIG_THRESHOLD_SELECTION:
        raise ValueError(
            f"evaluation.threshold_selection er {declared!r}, men koden velger terskel med "
            f"{CONFIG_THRESHOLD_SELECTION!r}. Rett configen eller koden før kjøring."
        )


def choose_threshold(y_true, scores) -> dict[str, Any]:
    """Velg terskel på valideringsdata.

    Rangering, i denne rekkefølgen: høyest F1, så høyest recall, så høyest
    precision, og til slutt høyest terskel. Recall går foran terskel med vilje:
    i rørinspeksjon er et oversett funn (TK/RE) verre enn en falsk alarm.
    Samme prioritering brukes i YOLO-sporet (`macro_f1_then_recall_precision_
    higher_threshold`).
    """
    import numpy as np

    truth, probabilities = _arrays(y_true, scores)
    if set(np.unique(truth)) != {0, 1}:
        raise ValueError("Terskelvalg krever både positive og negative valideringseksempler")
    candidates = sorted({0.0, 1.0, *(float(value) for value in probabilities)})
    ranked: list[tuple[float, float, float, float, dict[str, int]]] = []
    for threshold in candidates:
        confusion = binary_confusion(truth, probabilities, threshold)
        scored = score_confusion(confusion)
        # F1 først, deretter recall, precision og til slutt høyere terskel.
        ranked.append((scored["f1"], scored["recall"], scored["precision"], threshold, confusion))
    f1, recall, precision, threshold, confusion = max(ranked, key=lambda item: item[:4])
    return {
        "threshold": threshold,
        "selection_split": "validation",
        "selection_rule": THRESHOLD_SELECTION_RULE,
        "f1": f1,
        "precision": precision,
        "recall": recall,
        "confusion": confusion,
    }


def evaluate_multilabel(y_true, scores, class_names: list[str], thresholds: dict[str, float]) -> dict[str, Any]:
    import numpy as np

    truth = np.asarray(y_true)
    probabilities = np.asarray(scores, dtype=np.float64)
    if truth.shape != probabilities.shape or truth.ndim != 2 or truth.shape[1] != len(class_names):
        raise ValueError("y_true/scores må være [bilder, klasser] og samsvare med class_names")
    per_class: dict[str, Any] = {}
    precision_values: list[float] = []
    recall_values: list[float] = []
    f1_values: list[float] = []
    ap_values: list[float] = []
    ap_included: list[str] = []
    ap_excluded: list[str] = []
    for index, label in enumerate(class_names):
        threshold = float(thresholds[label])
        confusion = binary_confusion(truth[:, index], probabilities[:, index], threshold)
        scored = score_confusion(confusion)
        average_precision = pr_auc(truth[:, index], probabilities[:, index])
        per_class[label] = {
            "threshold": threshold,
            "support_positive": int(truth[:, index].sum()),
            "support_negative": int((truth[:, index] == 0).sum()),
            "binary_confusion": confusion,
            **scored,
            "pr_auc": average_precision,
        }
        precision_values.append(scored["precision"])
        recall_values.append(scored["recall"])
        f1_values.append(scored["f1"])
        if average_precision is not None:
            ap_values.append(average_precision)
            ap_included.append(label)
        else:
            ap_excluded.append(label)
    return {
        "images": int(truth.shape[0]),
        "per_class": per_class,
        "macro": {
            "precision": float(np.mean(precision_values)) if precision_values else None,
            "recall": float(np.mean(recall_values)) if recall_values else None,
            "f1": float(np.mean(f1_values)) if f1_values else None,
            "pr_auc": float(np.mean(ap_values)) if ap_values else None,
            "pr_auc_included_class_count": len(ap_included),
            "pr_auc_excluded_class_count": len(ap_excluded),
            "pr_auc_included_classes": ap_included,
            "pr_auc_excluded_classes_no_positive": ap_excluded,
        },
    }
