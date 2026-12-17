"""Learning-curve evaluation from externally supplied fixed predictions.

No training, weight loading, I/O, calibration or threshold fitting occurs here.
The caller owns the provenance of supplied scores and independent holdouts.
"""
from __future__ import annotations

from copy import deepcopy
from statistics import mean, stdev

import numpy as np

from .adaptation import select_nested_events
from .evaluate import evaluate_fold
from .preflight import validate_manifest
from .uncertainty import paired_pipe_bootstrap


def _scenario_values(result, model):
    classification = result["classification"][model]
    out = classification["test_ood"]
    return {"macro_f1": out["macro"]["f1"],
            "generalization_gap": classification["generalization_gap"],
            "worst_group_f1": out["worst_group"]["worst_group_f1"],
            "tk_recall": out["per_class"]["TK"]["recall"],
            "re_recall": out["per_class"]["RE"]["recall"],
            "tk_pr_auc": out["per_class"]["TK"]["pr_auc"],
            "re_pr_auc": out["per_class"]["RE"]["pr_auc"],
            "macro_brier": out["macro"]["brier"], "macro_ece": out["macro"]["ece"]}


def _aggregate(scenarios):
    """Summarize seed variation, never describe it as a confidence interval."""
    result = {}
    for model in ("dinov2", "resnet50"):
        values = [_scenario_values(s["evaluation"], model) for s in scenarios]
        result[model] = {}
        for name in values[0]:
            defined = [v[name] for v in values if v[name] is not None]
            result[model][name] = {"mean": mean(defined) if defined else None,
                                   "seed_std": stdev(defined) if len(defined) > 1 else None,
                                   "defined_seeds": len(defined), "total_seeds": len(values)}
    return result


def evaluate_learning_curves(fold, *, domain_field, holdout_domain, thresholds,
                             prediction_provider, seeds=(0,), budgets=(25, 50, 100, 200, 500),
                             k=2, regularization=0.1, bootstrap_replicates=0, confidence=0.95):
    """Evaluate fixed predictions for baseline and nested adaptation budgets.

    ``fold`` has train/validation/adapt/test event rows from the same LODO split.
    Validation is an independent ID holdout untouched by threshold/model choice.
    Factory receives a deep copy of selected adapt rows ONLY as positional
    argument, plus keyword seed and budget, then returns a prediction callable.
    The callable receives only event IDs and embeddings (no holdout labels,
    group IDs or domains) and returns an event_id -> model probabilities mapping.
    The factory must produce these scores without seeing holdout labels;
    this function cannot enforce what a callback closure or external system saw.

    Fold membership, source reference embeddings, ID/test observations and
    caller-selected thresholds remain fixed across seeds and budgets. Adapt
    records are used only for selection/provider input, never OOD references.
    Budgets beyond available events are explicitly marked insufficient.
    """
    roles = ("train", "validation", "adapt", "test")
    if not isinstance(fold, dict) or set(fold) != set(roles):
        raise ValueError("fold must contain train, validation, adapt and test")
    if not callable(prediction_provider):
        raise ValueError("prediction_provider must be callable")
    if not isinstance(seeds, (list, tuple)) or not seeds or any(type(s) is not int or s < 0 for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("seeds must be unique non-negative integers")
    if type(bootstrap_replicates) is not int or bootstrap_replicates < 0:
        raise ValueError("bootstrap_replicates must be a non-negative integer")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if not isinstance(budgets, (list, tuple)) or not budgets or any(type(b) is not int or b <= 0 for b in budgets) or len(set(budgets)) != len(budgets):
        raise ValueError("budgets must be unique positive integers")
    all_rows = [row for role in roles for row in fold[role]]
    preflight = validate_manifest(all_rows, domain_field)
    if not isinstance(holdout_domain, str) or not holdout_domain.strip():
        raise ValueError("holdout_domain is required")
    for role in roles:
        for row in fold[role]:
            if row.get("role") != role:
                raise ValueError("explicit row role does not match fold")
            if (row[domain_field].strip() == holdout_domain.strip()) != (role in ("adapt", "test")):
                raise ValueError("row is assigned to wrong domain side")
    if bootstrap_replicates:
        for role in ("validation", "test"):
            if len({row["pipe_id"].strip() for row in fold[role]}) < 2:
                raise ValueError(f"bootstrap requires at least two independent pipes in {role}")
    fixed_thresholds = deepcopy(thresholds)
    fixed = deepcopy(fold)
    baseline = evaluate_fold(fixed["train"], fixed["validation"], fixed["adapt"], fixed["test"],
                             thresholds=fixed_thresholds, k=k, regularization=regularization)
    holdout_events = {row["event_id"] for role in ("validation", "test") for row in fixed[role]}
    baseline_check = "not_verified_external_provider"
    baseline_predictor = getattr(prediction_provider, "predict_baseline", None)
    if baseline_predictor is not None:
        if not callable(baseline_predictor):
            raise ValueError("predict_baseline must be callable")
        inputs = [{"event_id": row["event_id"], "embeddings": deepcopy(row["embeddings"])}
                  for role in ("validation", "test") for row in fixed[role]]
        predicted = baseline_predictor(inputs)
        if not isinstance(predicted, dict) or set(predicted) != holdout_events:
            raise ValueError("source-head baseline predictions do not cover holdout events")
        for role in ("validation", "test"):
            for row in fixed[role]:
                for model in ("dinov2", "resnet50"):
                    try:
                        actual = np.asarray(predicted[row["event_id"]][model], dtype=float)
                        expected = np.asarray(row["probabilities"][model], dtype=float)
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ValueError("invalid source-head baseline prediction") from exc
                    if actual.shape != (2,) or not np.isfinite(actual).all() or not np.allclose(actual, expected, rtol=1e-7, atol=1e-8):
                        raise ValueError("baseline predictions do not match the fixed source heads")
        baseline_check = "matched_source_heads"
    results = []
    for seed in seeds:
        selected = select_nested_events(fixed["adapt"], budgets, seed=seed)
        results.append({"seed": seed, "budget": 0, "status": "ok", "selected_events": 0,
                        "selected_pipes": 0, "event_ids": [], "evaluation": deepcopy(baseline)})
        for budget in budgets:
            event_ids = selected[budget]
            if event_ids is None:
                results.append({"seed": seed, "budget": budget, "status": "insufficient_events",
                                "available_events": len(fixed["adapt"]), "evaluation": None})
                continue
            by_id = {r["event_id"]: r for r in fixed["adapt"]}
            subset = [deepcopy(by_id[event]) for event in event_ids]
            predictor = prediction_provider(deepcopy(subset), seed=seed, budget=budget)
            if not callable(predictor):
                raise ValueError("prediction_provider must return a prediction callable")
            inputs = [{"event_id": row["event_id"], "embeddings": deepcopy(row["embeddings"])}
                      for role in ("validation", "test") for row in fixed[role]]
            predictions = predictor(inputs)
            if not isinstance(predictions, dict) or set(predictions) != holdout_events:
                raise ValueError("provider must return exactly one prediction for each ID/OOD holdout event")
            scenario = deepcopy(fixed)
            for role in ("validation", "test"):
                for row in scenario[role]:
                    row["probabilities"] = deepcopy(predictions[row["event_id"]])
            evaluation = evaluate_fold(scenario["train"], scenario["validation"], scenario["adapt"], scenario["test"],
                                       thresholds=deepcopy(fixed_thresholds), k=k, regularization=regularization)
            bootstrap = None
            if bootstrap_replicates:
                bootstrap = {}
                for model in ("dinov2", "resnet50"):
                    grouped = []
                    for role in ("validation", "test"):
                        grouped.append([{"event_id": base["event_id"], "pipe_id": base["pipe_id"],
                                         "labels": base["labels"],
                                         "baseline_probabilities": base["probabilities"][model],
                                         "adapted_probabilities": adapted["probabilities"][model]}
                                        for base, adapted in zip(fixed[role], scenario[role])])
                    bootstrap[model] = paired_pipe_bootstrap(*grouped,
                        baseline_thresholds=fixed_thresholds[model], adapted_thresholds=fixed_thresholds[model],
                        replicates=bootstrap_replicates, seed=seed, confidence=confidence)
            results.append({"seed": seed, "budget": budget, "status": "ok", "selected_events": len(event_ids),
                            "selected_pipes": len({r["pipe_id"] for r in subset}), "event_ids": list(event_ids),
                            "evaluation": evaluation, "paired_pipe_bootstrap": bootstrap})
    summaries = {}
    for budget in (0, *budgets):
        available = [row for row in results if row["budget"] == budget and row["status"] == "ok"]
        summaries[str(budget)] = _aggregate(available) if available else None
    return {"domain_field": domain_field, "holdout_domain": holdout_domain, "preflight": preflight,
            "baseline_identity_check": baseline_check,
            "seeds": list(seeds), "budgets": [0, *budgets], "thresholds": deepcopy(fixed_thresholds),
            "results": results, "summary": summaries,
            "limitations": ["External prediction provenance and holdout independence cannot be proven by this function.",
                            "Seed standard deviation is not a confidence interval.",
                            "Bootstrap intervals are conditional on the fixed predictions and do not capture training variability.",
                            "FPR95 is descriptive, not an operational threshold."]}
