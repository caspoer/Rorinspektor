"""Optional per-class Platt calibration using validation logits only.

Calibration and threshold selection on the same small validation set can
overfit severely. A fitted map must be frozen before test evaluation; neither
test labels nor test scores are used for fitting. Unknown labels are rejected.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def _class_names(names: list[str]) -> list[str]:
    if not isinstance(names, (list, tuple)) or not names or any(not isinstance(n, str) or not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError("class_names må være en ikke-tom, entydig liste av navn")
    return list(names)


def _matrix(values, names: list[str], *, probabilities: bool = False):
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 2 or not len(arr) or arr.shape[1] != len(names):
        raise ValueError("Verdier må ha form [ikke-tomme bilder, klasser]")
    if not np.isfinite(arr).all():
        raise ValueError("Verdiene må være endelige")
    if probabilities and np.any((arr < 0) | (arr > 1)):
        raise ValueError("Sannsynligheter må være mellom 0 og 1")
    return arr


def _labels(values, shape):
    arr = np.asarray(values)
    if arr.shape != shape or not np.all((arr == 0) | (arr == 1)):
        raise ValueError("Etiketter må ha samme form og være kjente binære verdier")
    return arr.astype(np.float64)


def probabilities_to_logits(probabilities, class_names: list[str], *, epsilon: float = 1e-6):
    """Convert probabilities to logits, clipping exact 0/1 by explicit epsilon."""
    names = _class_names(class_names)
    if not np.isfinite(epsilon) or not 0 < epsilon < 0.5:
        raise ValueError("epsilon må være mellom 0 og 0.5")
    values = np.clip(_matrix(probabilities, names, probabilities=True), epsilon, 1.0 - epsilon)
    return np.log(values) - np.log1p(-values)


def _sigmoid(logits):
    return np.exp(-np.logaddexp(0.0, -logits))


def _fit_one(x, y, *, l2: float, max_iter: int, tolerance: float):
    # Standardization is fit on val only and frozen as part of the map.
    center = float(np.mean(x))
    scale = float(np.std(x))
    if not np.isfinite(center) or not np.isfinite(scale):
        raise ValueError("Logitverdiene er for store til stabil kalibrering")
    if scale < 1e-12:
        scale = 1.0
    xs = (x - center) / scale
    design = np.column_stack((xs, np.ones_like(xs)))
    theta = np.zeros(2, dtype=np.float64)

    def objective(parameters):
        z = design @ parameters
        return float(np.mean(np.logaddexp(0.0, z) - y * z) + 0.5 * l2 * np.dot(parameters, parameters))

    for iteration in range(1, max_iter + 1):
        predicted = _sigmoid(design @ theta)
        grad = design.T @ (predicted - y) / len(y) + l2 * theta
        if np.linalg.norm(grad, ord=np.inf) <= tolerance:
            return {"slope": float(theta[0]), "intercept": float(theta[1]), "center": center,
                    "scale": scale, "iterations": iteration}
        weights = predicted * (1.0 - predicted)
        hessian = (design.T * weights) @ design / len(y) + l2 * np.eye(2)
        step = np.linalg.solve(hessian, grad)
        before = objective(theta)
        rate = 1.0
        for _ in range(40):
            trial = theta - rate * step
            if np.isfinite(trial).all() and objective(trial) <= before - 1e-4 * rate * np.dot(grad, step):
                theta = trial
                break
            rate *= 0.5
        else:
            raise ValueError("Platt-kalibrering konvergerte ikke under linjesøk")
    raise ValueError("Platt-kalibrering konvergerte ikke innen maks antall iterasjoner")


def fit_platt_validation(logits, labels, class_names: list[str], *, split: str,
                         l2: float = 0.01, max_iter: int = 100, tolerance: float = 1e-8) -> dict[str, Any]:
    """Fit independent regularized logistic maps; `split` must be `val`.

    Raises with all affected class names if either outcome is absent. The split
    argument records intended data provenance; callers must supply actual val
    data, since this function cannot independently prove their origin.
    """
    if split != "val":
        raise ValueError("Kalibrering kan bare tilpasses valideringssplitten ('val')")
    names = _class_names(class_names)
    x = _matrix(logits, names)
    y = _labels(labels, x.shape)
    if not np.isfinite(l2) or l2 <= 0 or not isinstance(max_iter, int) or isinstance(max_iter, bool) or max_iter <= 0 or not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("l2, max_iter og tolerance må være positive og endelige")
    missing = [name for i, name in enumerate(names) if len(np.unique(y[:, i])) != 2]
    if missing:
        raise ValueError("Mangler positive eller negative valideringseksempler for: " + ", ".join(missing))
    classes = []
    for i, name in enumerate(names):
        fitted = _fit_one(x[:, i], y[:, i], l2=float(l2), max_iter=max_iter, tolerance=float(tolerance))
        classes.append({"name": name, **fitted, "positive_count": int(y[:, i].sum()),
                        "negative_count": int(len(y) - y[:, i].sum())})
    return {"schema_version": 1, "method": "platt_logit_l2", "fit_split": "val", "l2": float(l2),
            "class_names": names, "classes": classes,
            "warning": "Små valideringssett og terskelvalg på samme sett kan gi overtilpasning."}


def apply_platt(logits, class_names: list[str], parameters: dict[str, Any]):
    """Apply a frozen, serialized map; never fit on the supplied data."""
    names = _class_names(class_names)
    x = _matrix(logits, names)
    if not isinstance(parameters, dict) or parameters.get("schema_version") != 1 or parameters.get("method") != "platt_logit_l2" or parameters.get("fit_split") != "val" or parameters.get("class_names") != names:
        raise ValueError("Kalibreringsparametere har feil format, splitt eller klasserekkefølge")
    classes = parameters.get("classes")
    if not isinstance(classes, list) or len(classes) != len(names):
        raise ValueError("Kalibreringsparametere mangler klasser")
    output = np.empty_like(x)
    for i, name in enumerate(names):
        item = classes[i]
        try:
            if not isinstance(item, dict) or item.get("name") != name:
                raise ValueError("Klasserekkefølgen stemmer ikke")
            slope, intercept, center, scale = (float(item[key]) for key in ("slope", "intercept", "center", "scale"))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Ugyldige parametere for {name}") from exc
        if not np.isfinite([slope, intercept, center, scale]).all() or scale <= 0:
            raise ValueError(f"Ugyldige parametere for {name}")
        transformed = slope * ((x[:, i] - center) / scale) + intercept
        if not np.isfinite(transformed).all():
            raise ValueError(f"Ikke-endelige kalibrerte logits for {name}")
        output[:, i] = _sigmoid(transformed)
    return output


def calibration_metrics(labels, probabilities, class_names: list[str], *, bins: int = 10) -> dict[str, Any]:
    """Per-class Brier and uniform-bin ECE; empty bins have zero weight.

    Brier is mean((p-y)^2). ECE is sum(n_bin/N * abs(mean(p)-mean(y))) over
    equally wide bins on [0,1], with 1.0 in the final bin. Descriptive only;
    ECE depends on binning and may be unreliable for small samples.
    """
    names = _class_names(class_names)
    p = _matrix(probabilities, names, probabilities=True)
    y = _labels(labels, p.shape)
    if not isinstance(bins, int) or isinstance(bins, bool) or bins < 1:
        raise ValueError("bins må være et positivt heltall")
    per_class = {}
    for i, name in enumerate(names):
        indices = np.minimum((p[:, i] * bins).astype(int), bins - 1)
        ece = 0.0
        for index in range(bins):
            selected = indices == index
            if selected.any():
                ece += selected.sum() / len(p) * abs(float(p[selected, i].mean() - y[selected, i].mean()))
        per_class[name] = {"brier": float(np.mean((p[:, i] - y[:, i]) ** 2)), "ece": float(ece),
                           "samples": len(p), "positive_count": int(y[:, i].sum())}
    return {"binning": "uniform_equal_width", "bins": bins, "per_class": per_class,
            "macro_brier": float(np.mean([v["brier"] for v in per_class.values()])),
            "macro_ece": float(np.mean([v["ece"] for v in per_class.values()]))}
