"""Paired physical-pipe bootstrap for already fixed event-level predictions.

This module never fits a model or chooses thresholds. Confidence intervals are
conditional on the observed pipes, supplied predictions and fixed thresholds.
They do not account for uncertainty in selecting adaptation examples or models.
"""
from __future__ import annotations

import numpy as np

from .metrics import _inputs


_UNKNOWN = {"unknown", "ukjent", "uavklart", "unresolved", "none", "null", "n/a", "na"}


def _identity(value, name):
    if not isinstance(value, str) or not value.strip() or value.strip().casefold() in _UNKNOWN:
        raise ValueError(f"{name} must be a known, non-empty string")
    return value.strip()


def _prepare(records, baseline_thresholds, adapted_thresholds, name):
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError(f"{name} must contain event records")
    event_ids, groups = [], []
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("every event must be a mapping")
        event_ids.append(_identity(row.get("event_id"), "event_id"))
        groups.append(_identity(row.get("pipe_id"), "pipe_id"))
    if len(set(event_ids)) != len(event_ids):
        raise ValueError("duplicate event IDs; aggregate frames before bootstrap")
    if len(set(groups)) < 2:
        raise ValueError(f"{name} needs at least two independent physical pipes")
    try:
        y, base, bt, names = _inputs([r["labels"] for r in records],
                                     [r["baseline_probabilities"] for r in records],
                                     baseline_thresholds, ("TK", "RE"))
        _, adapted, at, _ = _inputs(y, [r["adapted_probabilities"] for r in records],
                                     adapted_thresholds, names)
    except KeyError as exc:
        raise ValueError(f"missing event field: {exc}") from exc
    group_index = {g: np.flatnonzero(np.asarray(groups) == g) for g in sorted(set(groups))}
    return {"y": y, "base": base, "adapted": adapted, "bt": bt, "at": at,
            "groups": group_index, "events": set(event_ids), "pipes": set(groups)}


def _f1(y, probabilities, thresholds):
    # Both classes must have positive support; never average a partial macro.
    if (y.sum(axis=0) == 0).any():
        return None
    predictions = probabilities >= thresholds
    tp = ((y == 1) & predictions).sum(axis=0)
    fp = ((y == 0) & predictions).sum(axis=0)
    fn = ((y == 1) & ~predictions).sum(axis=0)
    return float(np.mean(2 * tp / (2 * tp + fp + fn)))


def _draw(dataset, rng):
    groups = list(dataset["groups"].values())
    choices = rng.integers(0, len(groups), size=len(groups))
    return np.concatenate([groups[i] for i in choices])


def _pair(dataset, indices):
    y = dataset["y"][indices]
    return (_f1(y, dataset["base"][indices], dataset["bt"]),
            _f1(y, dataset["adapted"][indices], dataset["at"]))


def _values(id_pair, ood_pair):
    id_base, id_adapted = id_pair
    ood_base, ood_adapted = ood_pair
    both = None not in (id_base, id_adapted, ood_base, ood_adapted)
    return {
        "id_baseline": id_base,
        "id_adapted": id_adapted,
        "id_delta": id_adapted - id_base if id_base is not None and id_adapted is not None else None,
        "ood_baseline": ood_base,
        "ood_adapted": ood_adapted,
        "ood_delta": ood_adapted - ood_base if ood_base is not None and ood_adapted is not None else None,
        "gap_baseline": id_base - ood_base if id_base is not None and ood_base is not None else None,
        "gap_adapted": id_adapted - ood_adapted if id_adapted is not None and ood_adapted is not None else None,
        "gap_delta": ((id_adapted - ood_adapted) - (id_base - ood_base)) if both else None,
    }


def paired_pipe_bootstrap(id_records, ood_records, *, baseline_thresholds, adapted_thresholds,
                          replicates=1000, seed=0, confidence=0.95):
    """Bootstrap ID/OOD pipes separately, paired across baseline and adaptation.

    Each record is an independent *event*, with `event_id`, `pipe_id`, `labels`,
    `baseline_probabilities`, and `adapted_probabilities`. All events from a
    sampled pipe travel together, including repeated copies if drawn again.
    The statistic weights events, while the resampling unit is the physical
    pipe. ID and OOD pipe and event IDs must be disjoint. Labels are never used
    to fit predictions or thresholds; caller supplies fixed, independent values.

    A replicate lacking positives in either TK or RE has an undefined macro F1
    in that role. Such values are excluded and their counts reported. A result
    with few defined replicates is descriptive and not a reliable interval.
    """
    if isinstance(replicates, bool) or not isinstance(replicates, int) or replicates < 1:
        raise ValueError("replicates must be a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not np.isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    id_data = _prepare(id_records, baseline_thresholds, adapted_thresholds, "id_records")
    ood_data = _prepare(ood_records, baseline_thresholds, adapted_thresholds, "ood_records")
    if id_data["pipes"] & ood_data["pipes"] or id_data["events"] & ood_data["events"]:
        raise ValueError("ID and OOD pipes and events must be disjoint")
    point = _values(_pair(id_data, np.arange(len(id_records))), _pair(ood_data, np.arange(len(ood_records))))
    draws = {key: [] for key in point}
    rng = np.random.default_rng(seed)
    for _ in range(replicates):
        values = _values(_pair(id_data, _draw(id_data, rng)), _pair(ood_data, _draw(ood_data, rng)))
        for key, value in values.items():
            if value is not None:
                draws[key].append(value)
    alpha = (1 - float(confidence)) / 2
    estimates = {}
    for key, values in draws.items():
        interval = [float(v) for v in np.quantile(values, [alpha, 1 - alpha])] if values else None
        estimates[key] = {"estimate": point[key], "ci": interval,
                          "defined_replicates": len(values), "undefined_replicates": replicates - len(values)}
    def support(data):
        return {"events": len(data["y"]), "pipes": len(data["pipes"]),
                "classes": {label: {"positive": int(data["y"][:, i].sum()),
                                    "negative": int(len(data["y"]) - data["y"][:, i].sum())}
                            for i, label in enumerate(("TK", "RE"))}}
    return {"method": "paired_pipe_cluster_percentile", "replicates": replicates,
            "seed": seed, "confidence": float(confidence), "support": {"id": support(id_data), "ood": support(ood_data)},
            "metrics": estimates, "note": "ID and OOD resampled separately; baseline/adapted paired; conditional on fixed predictions and thresholds"}
