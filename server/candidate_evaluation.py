"""Deterministic, split-safe evaluation for trained detection candidates.

The official confidence threshold is selected exclusively from validation
predictions.  The frozen test split is evaluated only after the threshold has
been selected.  This module is deliberately independent of Ultralytics so the
matching and threshold rules can be unit tested without a GPU.
"""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from PIL import Image, ImageDraw


DIAGNOSTIC_THRESHOLD = 0.001
IOU_THRESHOLD = 0.5


class CandidateEvaluationError(ValueError):
    """Raised when candidate evaluation input violates the frozen contract."""


@dataclass(frozen=True)
class ThresholdSelection:
    threshold: float
    macro_f1: float
    macro_precision: float
    macro_recall: float
    candidates_evaluated: int


def _number(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise CandidateEvaluationError(f"{field} er ikke et tall") from exc
    if not math.isfinite(number):
        raise CandidateEvaluationError(f"{field} er ikke endelig")
    return number


def normalise_box(value: Sequence[Any]) -> tuple[float, float, float, float]:
    """Validate one normalized YOLO (cx, cy, width, height) box."""
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or len(value) != 4:
        raise CandidateEvaluationError("boks må ha fire YOLO-koordinater")
    cx, cy, width, height = (_number(item, "bokskoordinat") for item in value)
    if not (0 < width <= 1 and 0 < height <= 1):
        raise CandidateEvaluationError("boksbredde og -høyde må være i intervallet (0, 1]")
    x1, x2 = cx - width / 2, cx + width / 2
    y1, y2 = cy - height / 2, cy + height / 2
    # Float32 predictions and six-decimal YOLO labels can cross an edge by a
    # fraction of a pixel. Keep the box strict beyond this rounding tolerance.
    tolerance = 1e-6
    if x1 < -tolerance or x2 > 1 + tolerance or y1 < -tolerance or y2 > 1 + tolerance:
        raise CandidateEvaluationError("boksen går utenfor bildet")
    x1, x2 = max(0.0, x1), min(1.0, x2)
    y1, y2 = max(0.0, y1), min(1.0, y2)
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


def _xyxy(box: Sequence[Any]) -> tuple[float, float, float, float]:
    cx, cy, width, height = normalise_box(box)
    return cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2


def box_iou(left: Sequence[Any], right: Sequence[Any]) -> float:
    left_x1, left_y1, left_x2, left_y2 = _xyxy(left)
    right_x1, right_y1, right_x2, right_y2 = _xyxy(right)
    intersection = max(0.0, min(left_x2, right_x2) - max(left_x1, right_x1)) * max(
        0.0, min(left_y2, right_y2) - max(left_y1, right_y1)
    )
    left_area = (left_x2 - left_x1) * (left_y2 - left_y1)
    right_area = (right_x2 - right_x1) * (right_y2 - right_y1)
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def _class_id(item: Mapping[str, Any], class_count: int, field: str) -> int:
    value = item.get("class_id")
    if isinstance(value, bool):
        raise CandidateEvaluationError(f"{field} har ugyldig klasse-ID")
    try:
        class_id = int(value)
    except (TypeError, ValueError) as exc:
        raise CandidateEvaluationError(f"{field} har ugyldig klasse-ID") from exc
    if class_id < 0 or class_id >= class_count:
        raise CandidateEvaluationError(f"{field} har klasse-ID utenfor klassekartet")
    return class_id


def _ground_truth(record: Mapping[str, Any], class_count: int) -> list[dict[str, Any]]:
    values = record.get("ground_truth")
    if not isinstance(values, list):
        raise CandidateEvaluationError("ground_truth må være en liste")
    return [
        {
            "class_id": _class_id(item, class_count, "fasitboks"),
            "box": normalise_box(item.get("box")),
        }
        for item in values
    ]


def _predictions(
    image_id: str,
    predictions_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
    class_count: int,
) -> list[dict[str, Any]]:
    values = predictions_by_image.get(image_id, [])
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise CandidateEvaluationError(f"prediksjoner for {image_id} må være en liste")
    result = []
    for item in values:
        confidence = _number(item.get("confidence"), "confidence")
        if not 0 <= confidence <= 1:
            raise CandidateEvaluationError("confidence må være i intervallet [0, 1]")
        result.append({
            "class_id": _class_id(item, class_count, "prediksjon"),
            "confidence": confidence,
            "box": normalise_box(item.get("box")),
        })
    return result


def _match_image(
    ground_truth: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
    threshold: float,
    iou_threshold: float = IOU_THRESHOLD,
) -> tuple[list[tuple[int, int, float]], list[int], list[int]]:
    eligible = [index for index, item in enumerate(predictions) if item["confidence"] >= threshold]
    candidates: list[tuple[float, float, int, int]] = []
    for prediction_index in eligible:
        prediction = predictions[prediction_index]
        for truth_index, truth in enumerate(ground_truth):
            if prediction["class_id"] != truth["class_id"]:
                continue
            iou = box_iou(prediction["box"], truth["box"])
            if iou >= iou_threshold:
                candidates.append((iou, prediction["confidence"], truth_index, prediction_index))
    candidates.sort(reverse=True)
    matched_truth: set[int] = set()
    matched_predictions: set[int] = set()
    matches: list[tuple[int, int, float]] = []
    for iou, _confidence, truth_index, prediction_index in candidates:
        if truth_index in matched_truth or prediction_index in matched_predictions:
            continue
        matched_truth.add(truth_index)
        matched_predictions.add(prediction_index)
        matches.append((truth_index, prediction_index, iou))
    unmatched_truth = [index for index in range(len(ground_truth)) if index not in matched_truth]
    unmatched_predictions = [index for index in eligible if index not in matched_predictions]
    return matches, unmatched_truth, unmatched_predictions


def evaluate_at_threshold(
    records: Iterable[Mapping[str, Any]],
    predictions_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
    threshold: float,
    class_map: Mapping[int, str],
) -> dict[str, Any]:
    threshold = _number(threshold, "terskel")
    if not 0 < threshold <= 1:
        raise CandidateEvaluationError("terskel må være i intervallet (0, 1]")
    class_count = len(class_map)
    if sorted(class_map) != list(range(class_count)):
        raise CandidateEvaluationError("klassekartet må ha sammenhengende ID-er fra 0")
    per_class = {
        class_id: {"tp": 0, "fp": 0, "fn": 0}
        for class_id in class_map
    }
    images: list[dict[str, Any]] = []
    seen_images: set[str] = set()
    groups: set[str] = set()
    for record in records:
        image_id = str(record.get("image_id") or "").strip()
        group = str(record.get("group") or "").strip()
        if not image_id or image_id in seen_images:
            raise CandidateEvaluationError("hvert evalueringsbilde må ha en unik image_id")
        if not group:
            raise CandidateEvaluationError(f"evalueringsbildet {image_id} mangler inspeksjonsgruppe")
        seen_images.add(image_id)
        groups.add(group)
        truth = _ground_truth(record, class_count)
        predictions = _predictions(image_id, predictions_by_image, class_count)
        matches, unmatched_truth, unmatched_predictions = _match_image(truth, predictions, threshold)
        for truth_index, _prediction_index, _iou in matches:
            per_class[truth[truth_index]["class_id"]]["tp"] += 1
        for truth_index in unmatched_truth:
            per_class[truth[truth_index]["class_id"]]["fn"] += 1
        for prediction_index in unmatched_predictions:
            per_class[predictions[prediction_index]["class_id"]]["fp"] += 1
        images.append({
            "image_id": image_id,
            "group": group,
            "ground_truth": truth,
            "predictions": predictions,
            "matches": matches,
            "unmatched_truth": unmatched_truth,
            "unmatched_predictions": unmatched_predictions,
        })

    for class_id, counts in per_class.items():
        precision_denominator = counts["tp"] + counts["fp"]
        recall_denominator = counts["tp"] + counts["fn"]
        counts["precision"] = counts["tp"] / precision_denominator if precision_denominator else 0.0
        counts["recall"] = counts["tp"] / recall_denominator if recall_denominator else 0.0
        denominator = counts["precision"] + counts["recall"]
        counts["f1"] = 2 * counts["precision"] * counts["recall"] / denominator if denominator else 0.0

    values = list(per_class.values())
    return {
        "threshold": threshold,
        "groups": sorted(groups),
        "per_class": per_class,
        "macro_precision": sum(item["precision"] for item in values) / len(values),
        "macro_recall": sum(item["recall"] for item in values) / len(values),
        "macro_f1": sum(item["f1"] for item in values) / len(values),
        "images": images,
    }


def select_validation_threshold(
    validation_records: Iterable[Mapping[str, Any]],
    validation_predictions: Mapping[str, Sequence[Mapping[str, Any]]],
    class_map: Mapping[int, str],
    diagnostic_threshold: float = DIAGNOSTIC_THRESHOLD,
) -> ThresholdSelection:
    """Select one official threshold using validation records only."""
    records = list(validation_records)
    if not records:
        raise CandidateEvaluationError("valideringssettet er tomt")
    diagnostic_threshold = _number(diagnostic_threshold, "diagnostisk terskel")
    if not 0 < diagnostic_threshold < 1:
        raise CandidateEvaluationError("diagnostisk terskel må være i intervallet (0, 1)")
    class_count = len(class_map)
    prepared = {}
    events = defaultdict(set)
    for record in records:
        image_id = str(record.get("image_id") or "").strip()
        group = str(record.get("group") or "").strip()
        if not image_id or image_id in prepared:
            raise CandidateEvaluationError("hvert evalueringsbilde må ha en unik image_id")
        if not group:
            raise CandidateEvaluationError(f"evalueringsbildet {image_id} mangler inspeksjonsgruppe")
        truth = _ground_truth(record, class_count)
        predictions = _predictions(image_id, validation_predictions, class_count)
        prepared[image_id] = (truth, predictions)
        for prediction in predictions:
            if prediction["confidence"] > diagnostic_threshold:
                events[prediction["confidence"]].add(image_id)

    def contribution(truth, predictions, threshold):
        matches, unmatched_truth, unmatched_predictions = _match_image(truth, predictions, threshold)
        counts = defaultdict(int)
        for truth_index, _, _ in matches:
            counts[(truth[truth_index]["class_id"], "tp")] += 1
        for truth_index in unmatched_truth:
            counts[(truth[truth_index]["class_id"], "fn")] += 1
        for prediction_index in unmatched_predictions:
            counts[(predictions[prediction_index]["class_id"], "fp")] += 1
        return counts

    candidates = sorted(events.keys() | {1.0}, reverse=True)
    current = {}
    totals = defaultdict(int)
    best = None
    best_key = None
    for threshold in candidates:
        changed = prepared.keys() if threshold == 1.0 else events[threshold]
        for image_id in changed:
            for key, count in current.get(image_id, {}).items():
                totals[key] -= count
            updated = contribution(*prepared[image_id], threshold)
            current[image_id] = updated
            for key, count in updated.items():
                totals[key] += count
        precision_values = []
        recall_values = []
        f1_values = []
        for class_id in class_map:
            tp, fp, fn = (totals[(class_id, key)] for key in ("tp", "fp", "fn"))
            precision = tp / (tp + fp) if tp + fp else 0.0
            recall = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            precision_values.append(precision)
            recall_values.append(recall)
            f1_values.append(f1)
        score = (sum(f1_values) / class_count, sum(recall_values) / class_count,
                 sum(precision_values) / class_count, threshold)
        if best_key is None or score > best_key:
            best_key = score
            best = threshold
    return ThresholdSelection(
        threshold=best,
        macro_f1=best_key[0],
        macro_precision=best_key[2],
        macro_recall=best_key[1],
        candidates_evaluated=len(candidates),
    )


def _nearby(left: Sequence[Any], right: Sequence[Any]) -> bool:
    left_cx, left_cy, left_width, left_height = normalise_box(left)
    right_cx, right_cy, _right_width, _right_height = normalise_box(right)
    distance = math.hypot(left_cx - right_cx, left_cy - right_cy)
    return distance <= max(0.15, 1.5 * max(left_width, left_height))


def build_test_evidence(
    test_records: Iterable[Mapping[str, Any]],
    test_predictions: Mapping[str, Sequence[Mapping[str, Any]]],
    official_threshold: float,
    class_map: Mapping[int, str],
    evaluation_key_by_class: Mapping[str, str],
    diagnostic_threshold: float = DIAGNOSTIC_THRESHOLD,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build subtype and structured miss evidence using the frozen threshold."""
    official = evaluate_at_threshold(test_records, test_predictions, official_threshold, class_map)
    evaluation_keys = []
    subtype_classes = {}
    for class_id, class_name in class_map.items():
        evaluation_key = str(evaluation_key_by_class.get(class_name) or "").strip()
        if not evaluation_key:
            raise CandidateEvaluationError(f"evalueringsnøkkel mangler for {class_name}")
        evaluation_keys.append(evaluation_key)
        counts = official["per_class"][class_id]
        subtype_classes[evaluation_key] = {
            "matches": counts["tp"],
            "groundTruth": counts["tp"] + counts["fn"],
        }

    subtype_report = {
        "schemaVersion": 1,
        "thresholdSource": "validation-frozen",
        "officialThreshold": official_threshold,
        "groupsEvaluated": len(official["groups"]),
        "inspectionGroups": official["groups"],
        "classes": subtype_classes,
    }

    miss_cases = []
    case_numbers: defaultdict[str, int] = defaultdict(int)
    for image in official["images"]:
        for truth_index in image["unmatched_truth"]:
            truth = image["ground_truth"][truth_index]
            class_name = class_map[truth["class_id"]]
            evaluation_key = evaluation_key_by_class[class_name]
            diagnostic_nearby = [
                prediction for prediction in image["predictions"]
                if prediction["confidence"] >= diagnostic_threshold
                and _nearby(truth["box"], prediction["box"])
            ]
            same_class = [
                prediction for prediction in diagnostic_nearby
                if prediction["class_id"] == truth["class_id"]
            ]
            relevant = same_class or diagnostic_nearby
            nearest = max(relevant, key=lambda item: box_iou(truth["box"], item["box"])) if relevant else None
            nearest_iou = box_iou(truth["box"], nearest["box"]) if nearest else None
            if not relevant:
                classification = "no_response"
            elif not same_class:
                classification = "wrong_structure"
            elif nearest_iou is not None and nearest_iou < IOU_THRESHOLD:
                classification = "localization_error"
            elif nearest["confidence"] < official_threshold:
                classification = "low_confidence"
            else:
                # A valid official prediction was present but the greedy evaluator did not
                # count it (typically duplicate assignment). Human review must resolve it.
                classification = "evaluator_error"
            case_numbers[evaluation_key] += 1
            miss_cases.append({
                "caseId": f"{evaluation_key}-MISS-{case_numbers[evaluation_key]:03d}",
                "evaluationKey": evaluation_key,
                "inspectionGroup": image["group"],
                "imageId": image["image_id"],
                "groundTruthBox": list(truth["box"]),
                "overlayPath": f"overlays/{evaluation_key}-MISS-{case_numbers[evaluation_key]:03d}.jpg",
                "classification": classification,
                "officialPredictions": sum(
                    prediction["confidence"] >= official_threshold for prediction in relevant
                ),
                "diagnosticPredictions": len(relevant),
                "nearestPrediction": None if nearest is None else {
                    "confidence": nearest["confidence"],
                    "iou": nearest_iou,
                },
            })

    miss_report = {
        "schemaVersion": 1,
        "targetEvaluationKeys": evaluation_keys,
        "officialThreshold": official_threshold,
        "diagnosticThreshold": diagnostic_threshold,
        "cases": miss_cases,
    }
    return subtype_report, miss_report


def load_split_records(root: Path, split: str, class_map: Mapping[int, str]) -> list[dict[str, Any]]:
    """Load one immutable YOLO split with its inspection-group provenance."""
    if split not in {"val", "test"}:
        raise CandidateEvaluationError("bare val- og testsett kan brukes til kandidatevaluering")
    manifest_path = root / "split_manifest.csv"
    if not manifest_path.is_file():
        raise CandidateEvaluationError("split_manifest.csv mangler")
    records = []
    with manifest_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("split") != split:
                continue
            image_id = str(row.get("image") or "").strip()
            group = str(row.get("group") or "").strip()
            image_path = root / image_id
            label_path = root / "labels" / split / f"{Path(image_id).stem}.txt"
            if not image_path.is_file() or not label_path.is_file():
                raise CandidateEvaluationError(f"bilde eller fasitlabel mangler for {image_id}")
            ground_truth = []
            for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                parts = line.split()
                if len(parts) != 5:
                    raise CandidateEvaluationError(f"ugyldig YOLO-label {label_path}:{line_number}")
                try:
                    class_id = int(parts[0])
                except ValueError as exc:
                    raise CandidateEvaluationError(f"ugyldig klasse-ID {label_path}:{line_number}") from exc
                if class_id not in class_map:
                    raise CandidateEvaluationError(f"ukjent klasse-ID {label_path}:{line_number}")
                ground_truth.append({"class_id": class_id, "box": normalise_box(parts[1:])})
            records.append({
                "image_id": image_id,
                "image_path": str(image_path.resolve()),
                "group": group,
                "ground_truth": ground_truth,
            })
    if not records:
        raise CandidateEvaluationError(f"{split}-settet er tomt")
    return records


def predict_records(
    model: Any,
    records: Sequence[Mapping[str, Any]],
    class_map: Mapping[int, str],
    diagnostic_threshold: float = DIAGNOSTIC_THRESHOLD,
) -> dict[str, list[dict[str, Any]]]:
    """Run one low-threshold prediction pass and retain all diagnostic boxes."""
    sources = [str(record["image_path"]) for record in records]
    results = list(model.predict(
        source=sources,
        conf=diagnostic_threshold,
        verbose=False,
        save=False,
        stream=True,
    ))
    if len(results) != len(records):
        raise CandidateEvaluationError("modellen returnerte feil antall evalueringsresultater")
    predictions_by_image: dict[str, list[dict[str, Any]]] = {}
    for record, result in zip(records, results):
        predictions = []
        boxes = getattr(result, "boxes", None)
        if boxes is not None and len(boxes):
            xywhn_values = boxes.xywhn.detach().cpu().tolist()
            class_values = boxes.cls.detach().cpu().tolist()
            confidence_values = boxes.conf.detach().cpu().tolist()
            for box, class_value, confidence in zip(xywhn_values, class_values, confidence_values):
                class_id = int(class_value)
                if class_id not in class_map:
                    raise CandidateEvaluationError(f"modellen predikerte ukjent klasse-ID {class_id}")
                if box[2] <= 0 or box[3] <= 0:
                    continue  # Clipped zero-area predictions cannot match any ground truth.
                predictions.append({
                    "class_id": class_id,
                    "confidence": float(confidence),
                    "box": normalise_box(box),
                })
        predictions_by_image[str(record["image_id"])] = predictions
    return predictions_by_image


def _pixel_box(box: Sequence[Any], width: int, height: int) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = _xyxy(box)
    return (
        round(x1 * width), round(y1 * height),
        round(x2 * width), round(y2 * height),
    )


def render_miss_overlays(
    records: Sequence[Mapping[str, Any]],
    predictions_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
    miss_report: dict[str, Any],
    class_map: Mapping[int, str],
    evaluation_key_by_class: Mapping[str, str],
    output_dir: Path,
) -> None:
    """Render GT, official and diagnostic predictions into every miss overlay."""
    output_dir.mkdir(parents=True, exist_ok=True)
    records_by_id = {str(record["image_id"]): record for record in records}
    official_threshold = float(miss_report["officialThreshold"])
    diagnostic_threshold = float(miss_report["diagnosticThreshold"])
    class_name_by_key = {value: key for key, value in evaluation_key_by_class.items()}

    for case in miss_report["cases"]:
        record = records_by_id.get(str(case.get("imageId")))
        if record is None:
            raise CandidateEvaluationError(f"overlay mangler testbilde for {case['caseId']}")
        class_name = class_name_by_key[case["evaluationKey"]]
        target_class_id = next(key for key, value in class_map.items() if value == class_name)
        with Image.open(record["image_path"]) as source:
            image = source.convert("RGB")
        draw = ImageDraw.Draw(image)
        truth_box = case.get("groundTruthBox")
        if truth_box is None:
            raise CandidateEvaluationError(f"fasitboks mangler for overlay {case['caseId']}")
        # Re-validate the stored box and class link before drawing the evidence.
        normalise_box(truth_box)
        if target_class_id not in class_map:
            raise CandidateEvaluationError(f"ukjent målklasse for overlay {case['caseId']}")
        draw.rectangle(_pixel_box(truth_box, image.width, image.height), outline=(40, 220, 70), width=5)
        draw.text((8, 8), f"GT {case['evaluationKey']} = green", fill=(40, 220, 70))

        for prediction in predictions_by_image.get(str(record["image_id"]), []):
            if prediction["confidence"] < diagnostic_threshold:
                continue
            is_official = prediction["confidence"] >= official_threshold
            color = (0, 190, 255) if is_official else (255, 165, 0)
            label = evaluation_key_by_class[class_map[prediction["class_id"]]]
            pixel_box = _pixel_box(prediction["box"], image.width, image.height)
            draw.rectangle(pixel_box, outline=color, width=3)
            draw.text((pixel_box[0], max(22, pixel_box[1] - 12)), f"{label} {prediction['confidence']:.3f}", fill=color)

        nearest = case.get("nearestPrediction")
        nearest_text = "none" if nearest is None else f"conf={nearest['confidence']:.4f} IoU={nearest['iou']:.4f}"
        draw.rectangle((4, image.height - 46, image.width - 4, image.height - 4), fill=(0, 0, 0))
        draw.text(
            (8, image.height - 40),
            f"official={official_threshold:.6f} cyan | diagnostic={diagnostic_threshold:.6f} orange",
            fill=(255, 255, 255),
        )
        draw.text((8, image.height - 24), f"{case['classification']} | nearest {nearest_text}", fill=(255, 255, 255))
        overlay_path = output_dir.parent / case["overlayPath"]
        overlay_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(overlay_path, "JPEG", quality=94)


def write_visual_miss_pdf(root: Path, miss_report: Mapping[str, Any]) -> Path:
    """Package all rendered overlays into one operator-readable PDF artifact."""
    pages = []
    for case in miss_report.get("cases", []):
        overlay_path = root / str(case["overlayPath"])
        if not overlay_path.is_file():
            raise CandidateEvaluationError(f"overlayfil mangler for {case['caseId']}")
        with Image.open(overlay_path) as source:
            pages.append(source.convert("RGB"))
    if not pages:
        page = Image.new("RGB", (1280, 720), (250, 250, 250))
        draw = ImageDraw.Draw(page)
        draw.text((48, 48), "Visual miss report", fill=(0, 0, 0))
        draw.text((48, 88), "No misses at the frozen official threshold.", fill=(0, 0, 0))
        draw.text(
            (48, 128),
            f"official={float(miss_report['officialThreshold']):.6f} | diagnostic={float(miss_report['diagnosticThreshold']):.6f}",
            fill=(0, 0, 0),
        )
        pages.append(page)
    pdf_path = root / "visual_miss_report.pdf"
    pages[0].save(pdf_path, "PDF", resolution=150.0, save_all=True, append_images=pages[1:])
    return pdf_path


def evaluate_candidate_run(
    model: Any,
    root: Path,
    class_map: Mapping[int, str],
    evaluation_key_by_class: Mapping[str, str],
    diagnostic_threshold: float = DIAGNOSTIC_THRESHOLD,
) -> dict[str, Any]:
    """Evaluate a trained candidate and write immutable registration evidence."""
    validation_records = load_split_records(root, "val", class_map)
    validation_predictions = predict_records(model, validation_records, class_map, diagnostic_threshold)
    selection = select_validation_threshold(
        validation_records, validation_predictions, class_map, diagnostic_threshold,
    )

    # The test split is not loaded or predicted until the validation threshold is frozen.
    test_records = load_split_records(root, "test", class_map)
    test_predictions = predict_records(model, test_records, class_map, diagnostic_threshold)
    subtype_report, miss_report = build_test_evidence(
        test_records,
        test_predictions,
        selection.threshold,
        class_map,
        evaluation_key_by_class,
        diagnostic_threshold,
    )
    render_miss_overlays(
        test_records,
        test_predictions,
        miss_report,
        class_map,
        evaluation_key_by_class,
        root / "overlays",
    )
    visual_miss_pdf = write_visual_miss_pdf(root, miss_report)
    threshold_report = {
        "schemaVersion": 1,
        "split": "validation",
        "frozen": True,
        "diagnosticOnly": True,
        "diagnosticThreshold": diagnostic_threshold,
        "validationThreshold": selection.threshold,
        "selectionMetric": "macro_f1_then_recall_precision_higher_threshold",
        "macroF1": selection.macro_f1,
        "macroPrecision": selection.macro_precision,
        "macroRecall": selection.macro_recall,
        "candidatesEvaluated": selection.candidates_evaluated,
    }
    artifacts = {
        "threshold_selection.json": threshold_report,
        "subtype_report.json": subtype_report,
        "visual_miss_report.json": miss_report,
    }
    for filename, payload in artifacts.items():
        (root / filename).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return {
        "validation_threshold": selection.threshold,
        "diagnostic_threshold": diagnostic_threshold,
        "threshold_selection": threshold_report,
        "subtype_evaluation": subtype_report,
        "visual_miss_analysis": miss_report,
        "artifacts": {
            **{name: str((root / name).resolve()) for name in artifacts},
            "visual_miss_report.pdf": str(visual_miss_pdf.resolve()),
        },
        "overlay_dir": str((root / "overlays").resolve()),
    }
