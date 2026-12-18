"""Complete validation/test evaluation of a trained frozen-dataset candidate."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from candidate_evaluation import evaluate_candidate_run
from inference_contract import sha256_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=ROOT / "app_data" / "rorinspektor.sqlite")
    args = parser.parse_args()
    run = args.run.resolve()
    meta_path = run / "training_metadata.json"
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    with sqlite3.connect(args.database) as database:
        row = database.execute("SELECT status, source_fingerprint FROM dataset_versions WHERE id=?",
                               (metadata["dataset_version_id"],)).fetchone()
    if not row or row != ("frozen", metadata["dataset_fingerprint"]):
        raise SystemExit("Frozen dataset provenance differs")
    best = run / "run" / "weights" / "best.pt"
    if not best.is_file() or sha256_file(best) != metadata["best_weights_sha256"]:
        raise SystemExit("Trained weights differ from the recorded SHA-256")
    from ultralytics import YOLO
    evaluation = evaluate_candidate_run(YOLO(str(best)), run,
                                        {0: "stikkledning", 1: "retningsendring"},
                                        {"stikkledning": "TK", "retningsendring": "RE"})
    metadata.update({"status": "candidate_ready", "finished_at_unix": time.time(),
                     "validation_threshold": evaluation["validation_threshold"],
                     "diagnostic_threshold": evaluation["diagnostic_threshold"],
                     "subtype_evaluation": evaluation["subtype_evaluation"],
                     "visual_miss_analysis": evaluation["visual_miss_analysis"],
                     "evaluation_artifacts": evaluation["artifacts"],
                     "activation_status": "candidate_only"})
    metadata.pop("error", None)
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    classes = evaluation["subtype_evaluation"]["classes"]
    print(json.dumps({"status": "candidate_ready", "validation_threshold": metadata["validation_threshold"],
                      "classes": classes, "weights_sha256": metadata["best_weights_sha256"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
