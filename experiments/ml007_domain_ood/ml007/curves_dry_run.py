"""Kun syntetisk læringskurve-dry-run; ingen vekter eller parameteroppdatering."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json

from .dry_run import _synthetic_records
from .learning_curves import evaluate_learning_curves
from .splits import lodo_split


def _records():
    # Alle data er oppdiktet. 256 ekstra målrør à fire hendelser gjør at
    # tilpasningsrollen har flere enn 500 separate hendelser.
    rows = _synthetic_records()
    templates = [r for r in rows if r["camera"] == "target" and r["pipe_id"] == "target-pipe-00"]
    for pipe in range(16, 272):
        for template in templates:
            row = deepcopy(template)
            event_index = row["event_id"].rsplit("-", 1)[1]
            row["pipe_id"] = f"target-pipe-{pipe:03d}"
            row["event_id"] = f"target-pipe-{pipe:03d}-event-{event_index}"
            row["image_sha256"] = hashlib.sha256(row["event_id"].encode("ascii")).hexdigest()
            rows.append(row)
    return rows


def _predefined_predictor_factory(selected_rows, *, seed, budget):
    """Syntetisk testdobbel: verken tilpasser eller benytter labels."""
    if len(selected_rows) != budget:
        raise ValueError("syntetisk budsjett avviker")

    def predict(inputs):
        if any(set(row) != {"event_id", "embeddings"} for row in inputs):
            raise ValueError("testdobbel skal bare motta ID og embeddings")
        # Ingen labels brukes, og verdiene er ikke resultater av en modell.
        return {row["event_id"]: {"dinov2": [0.6, 0.4], "resnet50": [0.55, 0.45]}
                for row in inputs}
    return predict


def run_synthetic_curves():
    records = _records()
    fold = lodo_split(records, "camera", "target", seed=7)
    for role, rows in fold.items():
        for row in rows:
            row["role"] = role
    thresholds = {m: {"TK": .5, "RE": .5} for m in ("dinov2", "resnet50")}
    result = evaluate_learning_curves(fold, domain_field="camera", holdout_domain="target",
                                      thresholds=thresholds, prediction_provider=_predefined_predictor_factory,
                                      seeds=(3, 7), bootstrap_replicates=20)
    return {"synthetic": True, "images_read": False, "weights_loaded": False, "training": False,
            "note": "Oppdiktede verdier fra en testdobbel; ingen modell er trent eller evaluert.",
            "roles": {role: {"events": len(rows), "pipes": len({r['pipe_id'] for r in rows})} for role, rows in fold.items()},
            "scenarios": [{"seed": r["seed"], "budget": r["budget"], "status": r["status"],
                           "selected_events": r.get("selected_events"), "selected_pipes": r.get("selected_pipes")}
                          for r in result["results"]],
            "budgets": result["budgets"], "bootstrap_replicates": 20}


def main(argv=None):
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args(argv)
    print(json.dumps(run_synthetic_curves(), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
