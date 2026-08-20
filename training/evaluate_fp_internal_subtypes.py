"""Evaluate TK/RE internal classes as one operational FP concept.

The operational confidence threshold is selected by micro F1 on validation
predictions after class-agnostic NMS.  It is frozen before the comparison test
is loaded.  Matching for operational FP ignores the internal TK/RE class,
while the report also records subtype recall and TK/RE confusion.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def xywh_to_xyxy(box: list[float]) -> tuple[float, float, float, float]:
    x, y, width, height = box
    return x - width / 2, y - height / 2, x + width / 2, y + height / 2


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[2], b[2])
    bottom = min(a[3], b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def load_ground_truth(csv_path: Path, split: str) -> dict[str, list[dict[str, Any]]]:
    ground_truth: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] != split or row["is_replica"] == "true":
                continue
            coords = [float(row[key]) for key in ("x_center", "y_center", "width", "height")]
            ground_truth[row["image"]].append(
                {
                    "subtype": row["subtype"],
                    "internal_class_id": int(row["internal_class_id"]),
                    "box": xywh_to_xyxy(coords),
                    "group": row["group"],
                }
            )
    return ground_truth


def results_to_predictions(results: list[Any]) -> dict[str, list[dict[str, Any]]]:
    predictions: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        image_name = Path(result.path).name
        rows: list[dict[str, Any]] = []
        if result.boxes is not None and len(result.boxes):
            xywhn = result.boxes.xywhn.cpu().tolist()
            confidences = result.boxes.conf.cpu().tolist()
            classes = result.boxes.cls.cpu().tolist()
            rows = sorted(
                [
                    {
                        "confidence": float(confidence),
                        "class_id": int(class_id),
                        "box": xywh_to_xyxy([float(value) for value in box]),
                    }
                    for confidence, class_id, box in zip(confidences, classes, xywhn)
                ],
                key=lambda row: row["confidence"],
                reverse=True,
            )
        predictions[image_name] = rows
    return predictions


def match_dataset(
    predictions: dict[str, list[dict[str, Any]]],
    ground_truth: dict[str, list[dict[str, Any]]],
    image_names: list[str],
    confidence: float,
    match_iou: float,
    aggregate_only_model: bool = False,
) -> dict[str, Any]:
    gt_counts: Counter[str] = Counter()
    matched_counts: Counter[str] = Counter()
    correct_internal_counts: Counter[str] = Counter()
    gt_groups: dict[str, set[str]] = defaultdict(set)
    hit_groups: dict[str, set[str]] = defaultdict(set)
    internal_confusion: Counter[str] = Counter()
    total_predictions = 0
    false_positives = 0
    matched_total = 0
    positive_images = 0
    positive_images_hit = 0

    for image_name in image_names:
        targets = ground_truth.get(image_name, [])
        if targets:
            positive_images += 1
        for target in targets:
            subtype = str(target["subtype"])
            gt_counts[subtype] += 1
            gt_groups[subtype].add(str(target["group"]))

        rows = [row for row in predictions.get(image_name, []) if row["confidence"] >= confidence]
        total_predictions += len(rows)
        unmatched = set(range(len(targets)))
        image_hit = False
        for prediction in rows:
            candidates = [
                (iou(prediction["box"], targets[index]["box"]), index)
                for index in unmatched
            ]
            best_iou, best_index = max(candidates, default=(0.0, -1))
            if best_iou < match_iou:
                false_positives += 1
                continue
            target = targets[best_index]
            subtype = str(target["subtype"])
            predicted_subtype = "FP" if aggregate_only_model else ("TK" if prediction["class_id"] == 0 else "RE")
            matched_total += 1
            matched_counts[subtype] += 1
            hit_groups[subtype].add(str(target["group"]))
            internal_confusion[f"true_{subtype}__pred_{predicted_subtype}"] += 1
            if not aggregate_only_model and prediction["class_id"] == int(target["internal_class_id"]):
                correct_internal_counts[subtype] += 1
            unmatched.remove(best_index)
            image_hit = True
        if image_hit:
            positive_images_hit += 1

    gt_total = sum(gt_counts.values())
    precision = matched_total / total_predictions if total_predictions else 0.0
    recall = matched_total / gt_total if gt_total else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    subtype_metrics = {
        subtype: {
            "ground_truth_boxes": gt_counts[subtype],
            "operational_fp_matches": matched_counts[subtype],
            "operational_box_recall": matched_counts[subtype] / gt_counts[subtype] if gt_counts[subtype] else None,
            "correct_internal_class_matches": correct_internal_counts[subtype],
            "correct_internal_class_recall": (
                correct_internal_counts[subtype] / gt_counts[subtype] if gt_counts[subtype] else None
            ),
            "ground_truth_groups": len(gt_groups[subtype]),
            "groups_with_operational_match": len(hit_groups[subtype]),
            "operational_group_recall": (
                len(hit_groups[subtype]) / len(gt_groups[subtype]) if gt_groups[subtype] else None
            ),
        }
        for subtype in ("TK", "RE")
    }
    return {
        "confidence": confidence,
        "match_iou": match_iou,
        "images": len(image_names),
        "positive_images": positive_images,
        "positive_images_with_match": positive_images_hit,
        "ground_truth_boxes": gt_total,
        "predictions": total_predictions,
        "matched_boxes": matched_total,
        "false_positives": false_positives,
        "false_negatives": gt_total - matched_total,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positives_per_image": false_positives / len(image_names) if image_names else None,
        "subtypes": subtype_metrics,
        "internal_confusion": dict(sorted(internal_confusion.items())),
    }


def select_threshold(
    predictions: dict[str, list[dict[str, Any]]],
    ground_truth: dict[str, list[dict[str, Any]]],
    image_names: list[str],
    match_iou: float,
    low_conf: float,
    aggregate_only_model: bool = False,
) -> dict[str, Any]:
    candidates = sorted(
        {
            float(row["confidence"])
            for rows in predictions.values()
            for row in rows
            if row["confidence"] >= low_conf
        },
        reverse=True,
    )
    if not candidates:
        candidates = [low_conf]
    evaluations = [
        match_dataset(
            predictions, ground_truth, image_names, threshold, match_iou,
            aggregate_only_model=aggregate_only_model,
        )
        for threshold in candidates
    ]
    # Highest threshold wins exact F1 ties, yielding the more conservative frozen operating point.
    best = max(evaluations, key=lambda item: (item["f1"], item["confidence"]))
    return {
        "selection_split": "validation",
        "objective": "micro F1 after class-agnostic NMS and TK/RE aggregation to FP",
        "candidate_floor": low_conf,
        "candidate_count": len(candidates),
        "confidence": best["confidence"],
        "validation_metrics_at_selected_threshold": best,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--match-iou", type=float, default=0.5)
    parser.add_argument("--low-conf", type=float, default=0.001)
    parser.add_argument(
        "--frozen-conf",
        type=float,
        help="Use an already-frozen threshold instead of selecting one; intended for historical baseline re-evaluation.",
    )
    parser.add_argument(
        "--aggregate-only-model",
        action="store_true",
        help="Model has one FP class rather than internal TK/RE classes; skip class-specific mAP and report matches as pred_FP.",
    )
    args = parser.parse_args()

    model_path = args.model.resolve()
    dataset = args.dataset.resolve()
    data_yaml = dataset / "data.yaml"
    subtype_csv = dataset / "subtype_boxes.csv"
    if not model_path.is_file() or not data_yaml.is_file() or not subtype_csv.is_file():
        raise FileNotFoundError("Missing model, data.yaml, or subtype_boxes.csv")
    output_dir = args.project.resolve() / args.name
    if output_dir.exists():
        raise FileExistsError(f"Evaluation output already exists: {output_dir}")
    output_dir.mkdir(parents=True)

    from ultralytics import YOLO
    import torch
    import ultralytics

    model = YOLO(str(model_path))
    validation_internal = None
    if not args.aggregate_only_model:
        validation_internal = model.val(
            data=str(data_yaml), split="val", imgsz=args.imgsz, batch=args.batch,
            device=args.device, workers=args.workers, conf=args.low_conf, iou=0.7,
            project=str(output_dir), name="validation_internal", exist_ok=False,
            plots=True, verbose=True,
        )

    val_paths = sorted((dataset / "images" / "val").glob("*.jpg"))
    val_ground_truth = load_ground_truth(subtype_csv, "val")
    val_results = model.predict(
        source=[str(path) for path in val_paths], imgsz=args.imgsz, conf=args.low_conf,
        iou=0.7, agnostic_nms=True, device=args.device, batch=args.batch,
        save=False, verbose=False,
    )
    val_predictions = results_to_predictions(val_results)
    if args.frozen_conf is None:
        threshold = select_threshold(
            val_predictions, val_ground_truth, [path.name for path in val_paths],
            args.match_iou, args.low_conf, aggregate_only_model=args.aggregate_only_model,
        )
    else:
        threshold = {
            "selection_split": "historical_frozen_threshold",
            "objective": "threshold supplied by caller; not reselected",
            "candidate_floor": args.low_conf,
            "candidate_count": 0,
            "confidence": args.frozen_conf,
            "validation_metrics_at_selected_threshold": match_dataset(
                val_predictions, val_ground_truth, [path.name for path in val_paths],
                args.frozen_conf, args.match_iou, aggregate_only_model=args.aggregate_only_model,
            ),
        }

    # Test data is deliberately touched only after the operating point is frozen.
    test_internal = None
    if not args.aggregate_only_model:
        test_internal = model.val(
            data=str(data_yaml), split="test", imgsz=args.imgsz, batch=args.batch,
            device=args.device, workers=args.workers, conf=args.low_conf, iou=0.7,
            project=str(output_dir), name="comparison_test_internal", exist_ok=False,
            plots=True, verbose=True,
        )
    test_paths = sorted((dataset / "images" / "test").glob("*.jpg"))
    test_ground_truth = load_ground_truth(subtype_csv, "test")
    test_results = model.predict(
        source=[str(path) for path in test_paths], imgsz=args.imgsz,
        conf=float(threshold["confidence"]), iou=0.7, agnostic_nms=True,
        device=args.device, batch=args.batch,
        project=str(output_dir), name="comparison_test_predictions",
        exist_ok=False, save=True, verbose=False,
    )
    test_predictions = results_to_predictions(test_results)
    fixed_test = match_dataset(
        test_predictions, test_ground_truth, [path.name for path in test_paths],
        float(threshold["confidence"]), args.match_iou,
        aggregate_only_model=args.aggregate_only_model,
    )

    report = {
        "protocol": (
            "Operational threshold selected on validation only, then frozen before comparison-test loading. "
            "TK and RE predictions are merged with class-agnostic NMS for FP scoring. The comparison test was previously inspected."
        ),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": str(model_path),
        "dataset": str(dataset),
        "validation_selected_threshold": threshold,
        "internal_class_validation_map": None if validation_internal is None else {
            "precision": float(validation_internal.box.mp),
            "recall": float(validation_internal.box.mr),
            "map50": float(validation_internal.box.map50),
            "map50_95": float(validation_internal.box.map),
        },
        "internal_class_comparison_test_map": None if test_internal is None else {
            "precision": float(test_internal.box.mp),
            "recall": float(test_internal.box.mr),
            "map50": float(test_internal.box.map50),
            "map50_95": float(test_internal.box.map),
        },
        "fixed_threshold_operational_fp_test": fixed_test,
        "environment": {
            "ultralytics": ultralytics.__version__,
            "torch": torch.__version__,
            "cuda_build": torch.version.cuda,
            "cudnn": torch.backends.cudnn.version(),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        },
    }
    report_path = output_dir / "fp_internal_subtype_metrics.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("FP_INTERNAL_SUBTYPE_METRICS=" + json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
