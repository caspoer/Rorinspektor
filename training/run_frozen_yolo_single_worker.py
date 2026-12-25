"""Train the formally frozen app dataset on Windows with DataLoader workers=0."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from candidate_evaluation import evaluate_candidate_run
from dataset_preparation import validate_frozen_manifest
from inference_contract import sha256_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=ROOT / "app_data" / "rorinspektor.sqlite")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--base", type=Path, default=ROOT / "server" / "best.pt")
    args = parser.parse_args()
    source = args.source_run.resolve()
    previous = json.loads((source / "training_metadata.json").read_text(encoding="utf-8"))
    summary = json.loads((source / "dataset_summary.json").read_text(encoding="utf-8"))
    dataset_id = previous["dataset"]["version_id"]
    with sqlite3.connect(args.database) as database:
        row = database.execute("SELECT status, source_fingerprint, split_seed, training_seed, split_manifest_json "
                               "FROM dataset_versions WHERE id=?", (dataset_id,)).fetchone()
    if not row or row[0] != "frozen" or row[1] != previous["dataset"]["fingerprint"]:
        raise SystemExit("The source run does not match a frozen app dataset")
    manifest = json.loads(row[4])
    validate_frozen_manifest(summary, manifest, row[2])
    if not summary["unique_images"] or row[3] is None:
        raise SystemExit("Frozen dataset size or training seed changed")

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    run = ROOT / "server" / "training_runs" / f"{stamp}_{dataset_id}_singleworker"
    run.mkdir(parents=True, exist_ok=False)
    for name in ("images", "labels"):
        shutil.copytree(source / name, run / name)
    for name in ("dataset_summary.json", "split_manifest.csv"):
        shutil.copy2(source / name, run / name)
    (run / "data.yaml").write_text(
        f"path: {run.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        "names:\n  0: stikkledning\n  1: retningsendring\n", encoding="utf-8")
    base = args.base.resolve()
    if not base.is_file():
        raise SystemExit("Base model is missing")
    metadata = {"status": "training", "dataset_version_id": dataset_id,
                "dataset_fingerprint": row[1], "split_seed": row[2], "training_seed": row[3],
                "source_run": source.name, "base_weights": str(base), "base_sha256": sha256_file(base),
                "workers": 0, "batch": 4, "epochs": args.epochs,
                "started_at_unix": time.time()}
    meta_path = run / "training_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps({"run": str(run), "status": "training", "epochs": args.epochs}), flush=True)

    from ultralytics import YOLO
    model = YOLO(str(base))
    try:
        result = model.train(data=str(run / "data.yaml"), epochs=args.epochs, imgsz=640,
                             batch=4, workers=0, device=0, project=str(run), name="run",
                             exist_ok=True, verbose=False, seed=row[3], deterministic=True)
        best = run / "run" / "weights" / "best.pt"
        if not best.is_file():
            raise RuntimeError("Training completed without best.pt")
        metadata.update({"status": "evaluating_candidate", "best_weights": str(best),
                         "best_weights_sha256": sha256_file(best)})
        meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        candidate = YOLO(str(best))
        evaluation = evaluate_candidate_run(candidate, run, {0: "stikkledning", 1: "retningsendring"},
                                            {"stikkledning": "TK", "retningsendring": "RE"})
        metrics = {}
        for key, value in (getattr(result, "results_dict", {}) or {}).items():
            try:
                metrics[str(key)] = float(value)
            except (TypeError, ValueError):
                metrics[str(key)] = str(value)
        metadata.update({"status": "candidate_ready", "finished_at_unix": time.time(),
                         "validation_threshold": evaluation["validation_threshold"],
                         "diagnostic_threshold": evaluation["diagnostic_threshold"],
                         "subtype_evaluation": evaluation["subtype_evaluation"],
                         "visual_miss_analysis": evaluation["visual_miss_analysis"],
                         "evaluation_artifacts": evaluation["artifacts"], "metrics": metrics,
                         "activation_status": "candidate_only"})
        meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "candidate_ready", "run": str(run),
                          "weights_sha256": metadata["best_weights_sha256"],
                          "validation_threshold": metadata["validation_threshold"]}), flush=True)
    except Exception as error:
        metadata.update({"status": "error", "error": str(error), "finished_at_unix": time.time()})
        meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
