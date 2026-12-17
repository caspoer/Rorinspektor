"""Synthetic-only ML-007 dry-run: no files, models, downloads or training."""
from __future__ import annotations

import argparse
import hashlib
import json

from .adaptation import select_nested_events
from .evaluate import evaluate_fold
from .preflight import validate_manifest
from .splits import lodo_split


def _synthetic_records():
    # Four combinations of independent TK/RE labels per imaginary pipe ensure
    # each isolated role has positive and negative examples of both classes.
    records = []
    domain_sizes = (("source_a", 6), ("source_b", 6), ("target", 16))
    label_pairs = ((0, 0), (1, 0), (0, 1), (1, 1))
    for domain, pipe_count in domain_sizes:
        for pipe in range(pipe_count):
            for event, labels in enumerate(label_pairs):
                shift = 0.7 if domain == "target" else 0.0
                variation = pipe * .02 + event * .03
                event_id = f"{domain}-pipe-{pipe:02d}-event-{event}"
                records.append({
                    "event_id": event_id,
                    "pipe_id": f"{domain}-pipe-{pipe:02d}",
                    "camera": domain,
                    "qa_approved": True,
                    "physical_pipe_verified": True,
                    "overlay_reviewed": True,
                    "duplicate_reviewed": True,
                    "label_status": "positive" if any(labels) else "confirmed_negative",
                    # Identifier only: there are no corresponding image bytes.
                    "image_sha256": hashlib.sha256(event_id.encode("ascii")).hexdigest(),
                    "labels": list(labels),
                    "embeddings": {
                        "dinov2": [1.0 + shift, .1 + variation, .2 + event * .02],
                        "resnet50": [1.2 + shift, .2 + variation, .3 + event * .02, .5],
                    },
                    # These numbers are fabricated, not outputs of either backbone.
                    "probabilities": {
                        "dinov2": [.75 if labels[0] else .25, .72 if labels[1] else .28],
                        "resnet50": [.68 if labels[0] else .32, .8 if labels[1] else .2],
                    },
                })
    return records


def run_synthetic():
    """Execute one synthetic fold and return a JSON-serializable report."""
    records = _synthetic_records()
    preflight = validate_manifest(records, "camera")
    fold = lodo_split(records, "camera", "target", seed=7)
    # Role is added only to newly created synthetic records; no source is read.
    for role, rows in fold.items():
        for row in rows:
            row["role"] = role
    budgets = select_nested_events(fold["adapt"], seed=7)
    thresholds = {name: {"TK": .5, "RE": .5} for name in ("dinov2", "resnet50")}
    result = evaluate_fold(fold["train"], fold["validation"], fold["adapt"], fold["test"],
                           thresholds=thresholds, k=2, regularization=.1)
    roles = {role: {"events": len(rows), "pipes": len({row["pipe_id"] for row in rows})}
             for role, rows in fold.items()}
    pipe_sets = [{row["pipe_id"] for row in rows} for rows in fold.values()]
    event_sets = [{row["event_id"] for row in rows} for rows in fold.values()]
    return {
        "synthetic": True,
        "images_read": False,
        "model_weights_loaded": False,
        "model_training": False,
        "downloads": False,
        "preflight": preflight,
        "role_counts": roles,
        "pipe_roles_disjoint": all(not a & b for i, a in enumerate(pipe_sets) for b in pipe_sets[i + 1:]),
        "event_roles_disjoint": all(not a & b for i, a in enumerate(event_sets) for b in event_sets[i + 1:]),
        "adaptation_budgets": {str(n): len(events) if events is not None else None for n, events in budgets.items()},
        "evaluation": result,
        "note": "All predictions and embeddings are fabricated. No adaptation is trained or evaluated.",
    }


def main(argv=None):
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args(argv)
    print(json.dumps(run_synthetic(), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
