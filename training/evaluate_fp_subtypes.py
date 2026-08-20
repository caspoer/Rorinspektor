"""Evaluate a one-class FP model overall and separately on original TK/RE boxes.

The confidence threshold is selected only from the validation F1 curve. It is
then frozen before predictions are made on the comparison holdout.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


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


def load_ground_truth(csv_path: Path, split: str) -> dict[str, list[dict[str, object]]]:
    ground_truth: dict[str, list[dict[str, object]]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] != split or row["is_replica"] == "true":
                continue
            coords = [float(row[key]) for key in ("x_center", "y_center", "width", "height")]
            ground_truth[row["image"]].append(
                {"subtype": row["subtype"], "box": xywh_to_xyxy(coords), "group": row["group"]}
            )
    return ground_truth


def select_validation_threshold(metrics: object) -> dict[str, float]:
    import numpy as np

    box = metrics.box  # type: ignore[attr-defined]
    f1_curve = np.asarray(box.f1_curve)
    if f1_curve.ndim == 2:
        f1_values = f1_curve.mean(axis=0)
    else:
        f1_values = f1_curve
    thresholds = np.asarray(box.px)
    best_index = int(np.nanargmax(f1_values))
    return {
        "confidence": float(thresholds[best_index]),
        "validation_f1": float(f1_values[best_index]),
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
    args = parser.parse_args()

    model_path = args.model.resolve()
    dataset = args.dataset.resolve()
    data_yaml = dataset / "data.yaml"
    subtype_csv = dataset / "subtype_boxes.csv"
    if not model_path.is_file():
        raise FileNotFoundError(model_path)
    if not data_yaml.is_file() or not subtype_csv.is_file():
        raise FileNotFoundError("Dataset is missing data.yaml or subtype_boxes.csv")

    from ultralytics import YOLO

    model = YOLO(str(model_path))
    val_metrics = model.val(
        data=str(data_yaml), split="val", imgsz=args.imgsz, batch=args.batch,
        device=args.device, workers=args.workers, conf=0.001, iou=0.7,
        project=str(args.project.resolve()), name=f"{args.name}_threshold_val",
        exist_ok=False, plots=True, verbose=True,
    )
    threshold = select_validation_threshold(val_metrics)

    test_metrics = model.val(
        data=str(data_yaml), split="test", imgsz=args.imgsz, batch=args.batch,
        device=args.device, workers=args.workers, conf=0.001, iou=0.7,
        project=str(args.project.resolve()), name=f"{args.name}_comparison_test",
        exist_ok=False, plots=True, verbose=True,
    )

    test_images = sorted((dataset / "images" / "test").glob("*.jpg"))
    predictions = model.predict(
        source=[str(path) for path in test_images], imgsz=args.imgsz,
        conf=threshold["confidence"], iou=0.7, device=args.device,
        project=str(args.project.resolve()), name=f"{args.name}_predictions",
        exist_ok=False, save=True, verbose=False,
    )
    gt_by_image = load_ground_truth(subtype_csv, "test")

    gt_counts: Counter[str] = Counter()
    tp_counts: Counter[str] = Counter()
    gt_groups: dict[str, set[str]] = defaultdict(set)
    hit_groups: dict[str, set[str]] = defaultdict(set)
    total_predictions = 0
    false_positives = 0
    positive_images = 0
    positive_images_hit = 0

    for result in predictions:
        image_name = Path(result.path).name
        ground_truth = gt_by_image.get(image_name, [])
        if ground_truth:
            positive_images += 1
        for item in ground_truth:
            subtype = str(item["subtype"])
            gt_counts[subtype] += 1
            gt_groups[subtype].add(str(item["group"]))

        pred_boxes = []
        if result.boxes is not None and len(result.boxes):
            xywhn = result.boxes.xywhn.cpu().tolist()
            confidences = result.boxes.conf.cpu().tolist()
            pred_boxes = sorted(
                [(float(conf), xywh_to_xyxy([float(value) for value in box])) for conf, box in zip(confidences, xywhn)],
                reverse=True,
            )
        total_predictions += len(pred_boxes)

        unmatched = set(range(len(ground_truth)))
        image_had_match = False
        for _, predicted_box in pred_boxes:
            candidates = [
                (iou(predicted_box, ground_truth[index]["box"]), index)  # type: ignore[arg-type]
                for index in unmatched
            ]
            best_iou, best_index = max(candidates, default=(0.0, -1))
            if best_iou >= args.match_iou:
                item = ground_truth[best_index]
                subtype = str(item["subtype"])
                tp_counts[subtype] += 1
                hit_groups[subtype].add(str(item["group"]))
                unmatched.remove(best_index)
                image_had_match = True
            else:
                false_positives += 1
        if image_had_match:
            positive_images_hit += 1

    matched_total = sum(tp_counts.values())
    subtype_metrics = {
        subtype: {
            "ground_truth_boxes": gt_counts[subtype],
            "matched_boxes": tp_counts[subtype],
            "box_recall_at_iou_0_5": tp_counts[subtype] / gt_counts[subtype] if gt_counts[subtype] else None,
            "ground_truth_groups": len(gt_groups[subtype]),
            "groups_with_at_least_one_match": len(hit_groups[subtype]),
            "group_recall": len(hit_groups[subtype]) / len(gt_groups[subtype]) if gt_groups[subtype] else None,
        }
        for subtype in ("TK", "RE")
    }

    report = {
        "protocol": (
            "Confidence selected on validation only. Same preserved holdout as multiclass v3; because that holdout "
            "was already inspected through the prior experiment, this is a comparison holdout and not a pristine final test."
        ),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": str(model_path),
        "dataset": str(dataset),
        "validation_selected_threshold": threshold,
        "comparison_test_map": {
            "precision_curve_summary": float(test_metrics.box.mp),
            "recall_curve_summary": float(test_metrics.box.mr),
            "map50": float(test_metrics.box.map50),
            "map50_95": float(test_metrics.box.map),
        },
        "fixed_threshold_test": {
            "confidence": threshold["confidence"],
            "match_iou": args.match_iou,
            "images": len(test_images),
            "positive_images": positive_images,
            "positive_images_with_match": positive_images_hit,
            "image_recall": positive_images_hit / positive_images if positive_images else None,
            "ground_truth_boxes": sum(gt_counts.values()),
            "predictions": total_predictions,
            "matched_boxes": matched_total,
            "false_positives": false_positives,
            "precision": matched_total / total_predictions if total_predictions else 0.0,
            "recall": matched_total / sum(gt_counts.values()) if gt_counts else 0.0,
            "false_positives_per_image": false_positives / len(test_images) if test_images else None,
            "subtypes": subtype_metrics,
        },
    }
    report_path = args.project.resolve() / args.name / "fp_subtype_metrics.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("FP_SUBTYPE_METRICS=" + json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
