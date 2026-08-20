"""Render all comparison-test TK diagnostics at frozen and very-low confidence.

Official measurements use the frozen validation-selected threshold. The low
threshold panel is diagnostic only and must never be used for threshold tuning.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np


GT_COLOR = (40, 220, 40)          # green
FROZEN_COLOR = (255, 100, 20)     # blue
LOW_COLOR = (0, 165, 255)         # orange
NEAREST_COLOR = (255, 0, 255)     # magenta
TEXT_COLOR = (255, 255, 255)


def yolo_xywh_to_xyxy(box: list[float], width: int, height: int) -> tuple[int, int, int, int]:
    x, y, w, h = box
    return (
        int(round((x - w / 2) * width)),
        int(round((y - h / 2) * height)),
        int(round((x + w / 2) * width)),
        int(round((y + h / 2) * height)),
    )


def normalized_xyxy(box: list[float]) -> tuple[float, float, float, float]:
    x, y, w, h = box
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def center_distance(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax, ay = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return float(np.hypot(ax - bx, ay - by))


def result_boxes(result: object, gt: tuple[float, float, float, float]) -> list[dict[str, object]]:
    boxes = result.boxes  # type: ignore[attr-defined]
    if boxes is None or len(boxes) == 0:
        return []
    output: list[dict[str, object]] = []
    for xywh, conf, class_id in zip(
        boxes.xywhn.cpu().tolist(), boxes.conf.cpu().tolist(), boxes.cls.cpu().tolist()
    ):
        values = [float(value) for value in xywh]
        xyxy = normalized_xyxy(values)
        output.append(
            {
                "confidence": float(conf),
                "class_id": int(class_id),
                "xywhn": values,
                "xyxy": list(xyxy),
                "iou_to_tk": box_iou(xyxy, gt),
                "center_distance_to_tk": center_distance(xyxy, gt),
            }
        )
    return sorted(output, key=lambda row: float(row["confidence"]), reverse=True)


def draw_label(image: np.ndarray, text: str, x: int, y: int, color: tuple[int, int, int]) -> None:
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.56
    thickness = 2
    (tw, th), baseline = cv2.getTextSize(text, font, scale, thickness)
    x = max(0, min(x, image.shape[1] - tw - 4))
    y = max(th + 5, min(y, image.shape[0] - baseline - 2))
    cv2.rectangle(image, (x, y - th - 5), (x + tw + 4, y + baseline + 2), color, -1)
    cv2.putText(image, text, (x + 2, y - 2), font, scale, TEXT_COLOR, thickness, cv2.LINE_AA)


def draw_box(
    image: np.ndarray,
    xywhn: list[float],
    color: tuple[int, int, int],
    label: str | None,
    thickness: int = 3,
) -> None:
    h, w = image.shape[:2]
    x1, y1, x2, y2 = yolo_xywh_to_xyxy(xywhn, w, h)
    cv2.rectangle(image, (x1, y1), (x2, y2), color, thickness)
    if label:
        draw_label(image, label, x1, y1 - 3, color)


def nearest_by_iou(rows: list[dict[str, object]]) -> dict[str, object] | None:
    return max(rows, key=lambda row: float(row["iou_to_tk"]), default=None)


def provisional_classification(
    frozen_nearest: dict[str, object] | None,
    low_nearest: dict[str, object] | None,
) -> str:
    frozen_iou = float(frozen_nearest["iou_to_tk"]) if frozen_nearest else 0.0
    low_iou = float(low_nearest["iou_to_tk"]) if low_nearest else 0.0
    low_distance = float(low_nearest["center_distance_to_tk"]) if low_nearest else float("inf")
    if frozen_iou >= 0.5:
        return "5_evaluatorfeil_kandidat"
    if low_iou >= 0.5:
        return "2_lav_confidence_kandidat"
    if frozen_iou >= 0.10 or low_iou >= 0.10:
        return "3_lokaliseringsfeil_eller_4_feil_struktur_visuell_avgjorelse"
    if low_distance <= 0.20:
        return "3_lokaliseringsfeil_eller_6_fasitproblem_visuell_avgjorelse"
    return "1_ingen_respons_eller_4_feil_struktur_visuell_avgjorelse"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frozen-conf", type=float, required=True)
    parser.add_argument("--low-conf", type=float, default=0.001)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()

    dataset = args.dataset.resolve()
    output = args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)

    tk_rows = []
    with (dataset / "subtype_boxes.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] == "test" and row["subtype"] == "TK" and row["is_replica"] != "true":
                tk_rows.append(row)
    if not tk_rows:
        raise ValueError("No TK test boxes found")
    tk_total = len(tk_rows)

    from ultralytics import YOLO

    model = YOLO(str(args.model.resolve()))
    image_paths = [dataset / "images" / "test" / row["image"] for row in tk_rows]
    frozen_results = model.predict(
        source=[str(path) for path in image_paths], imgsz=args.imgsz,
        conf=args.frozen_conf, iou=0.7, max_det=300, device=args.device, verbose=False,
    )
    low_results = model.predict(
        source=[str(path) for path in image_paths], imgsz=args.imgsz,
        conf=args.low_conf, iou=0.7, max_det=300, device=args.device, verbose=False,
    )

    report_rows = []
    rendered_paths = []
    for index, (row, image_path, frozen_result, low_result) in enumerate(
        zip(tk_rows, image_paths, frozen_results, low_results), 1
    ):
        image = cv2.imread(str(image_path))
        if image is None:
            raise FileNotFoundError(image_path)
        h, w = image.shape[:2]
        gt_xywh = [float(row[key]) for key in ("x_center", "y_center", "width", "height")]
        gt_xyxy = normalized_xyxy(gt_xywh)

        frozen = result_boxes(frozen_result, gt_xyxy)
        low = result_boxes(low_result, gt_xyxy)
        frozen_nearest = nearest_by_iou(frozen)
        low_nearest = nearest_by_iou(low)

        left = image.copy()
        right = image.copy()
        draw_box(left, gt_xywh, GT_COLOR, "TK FASIT", 4)
        draw_box(right, gt_xywh, GT_COLOR, "TK FASIT", 4)

        frozen_nearest_xywh = frozen_nearest["xywhn"] if frozen_nearest else None
        for prediction in frozen:
            is_nearest = frozen_nearest_xywh is not None and prediction["xywhn"] == frozen_nearest_xywh
            color = NEAREST_COLOR if is_nearest else FROZEN_COLOR
            label = (
                f"FROZEN c={prediction['class_id']} conf={float(prediction['confidence']):.3f} IoU={float(prediction['iou_to_tk']):.3f}"
                if is_nearest else f"F c={prediction['class_id']} {float(prediction['confidence']):.3f}"
            )
            draw_box(left, prediction["xywhn"], color, label, 4 if is_nearest else 2)  # type: ignore[arg-type]

        low_nearest_xywh = low_nearest["xywhn"] if low_nearest else None
        for rank, prediction in enumerate(low):
            is_nearest = low_nearest_xywh is not None and prediction["xywhn"] == low_nearest_xywh
            # All low-threshold predictions are drawn. Only the nearest and the
            # five highest-confidence rows receive labels to keep the panel legible.
            label = None
            if is_nearest:
                label = f"LOW nearest c={prediction['class_id']} conf={float(prediction['confidence']):.3f} IoU={float(prediction['iou_to_tk']):.3f}"
            elif rank < 5:
                label = f"L c={prediction['class_id']} {float(prediction['confidence']):.3f}"
            draw_box(
                right, prediction["xywhn"], NEAREST_COLOR if is_nearest else LOW_COLOR,
                label, 4 if is_nearest else 1,
            )  # type: ignore[arg-type]

        header_height = 58
        footer_height = 130
        canvas = np.full((header_height + h + footer_height, w * 2, 3), 28, dtype=np.uint8)
        canvas[header_height:header_height + h, :w] = left
        canvas[header_height:header_height + h, w:] = right
        cv2.putText(
            canvas, f"OFFISIELL: frozen conf={args.frozen_conf:.6f}", (18, 38),
            cv2.FONT_HERSHEY_SIMPLEX, 0.85, FROZEN_COLOR, 2, cv2.LINE_AA,
        )
        cv2.putText(
            canvas, f"DIAGNOSTISK: low conf={args.low_conf:.3f}", (w + 18, 38),
            cv2.FONT_HERSHEY_SIMPLEX, 0.85, LOW_COLOR, 2, cv2.LINE_AA,
        )

        frozen_text = (
            f"Frozen nearest: conf={float(frozen_nearest['confidence']):.4f}, IoU={float(frozen_nearest['iou_to_tk']):.4f}, "
            f"center-dist={float(frozen_nearest['center_distance_to_tk']):.4f}"
            if frozen_nearest else "Frozen nearest: ingen prediksjoner"
        )
        low_text = (
            f"Low nearest: conf={float(low_nearest['confidence']):.4f}, IoU={float(low_nearest['iou_to_tk']):.4f}, "
            f"center-dist={float(low_nearest['center_distance_to_tk']):.4f}"
            if low_nearest else "Low nearest: ingen prediksjoner"
        )
        provisional = provisional_classification(frozen_nearest, low_nearest)
        footer_y = header_height + h
        lines = [
            f"{index}/{tk_total}  {row['image']}  gruppe={row['group']}",
            frozen_text,
            low_text,
            f"Maskinell kandidat: {provisional}",
        ]
        for line_index, text in enumerate(lines):
            cv2.putText(
                canvas, text, (18, footer_y + 27 + 27 * line_index),
                cv2.FONT_HERSHEY_SIMPLEX, 0.60, TEXT_COLOR, 1, cv2.LINE_AA,
            )

        rendered = output / f"tk_{index:02d}_{image_path.stem}.jpg"
        cv2.imwrite(str(rendered), canvas, [cv2.IMWRITE_JPEG_QUALITY, 94])
        rendered_paths.append(str(rendered))
        report_rows.append(
            {
                "index": index,
                "image": row["image"],
                "group": row["group"],
                "ground_truth_xywhn": gt_xywh,
                "frozen_threshold": args.frozen_conf,
                "low_threshold_diagnostic_only": args.low_conf,
                "frozen_prediction_count": len(frozen),
                "low_prediction_count": len(low),
                "frozen_nearest": frozen_nearest,
                "low_nearest": low_nearest,
                "official_iou_0_5_hit": bool(frozen_nearest and float(frozen_nearest["iou_to_tk"]) >= 0.5),
                "low_threshold_iou_0_5_hit": bool(low_nearest and float(low_nearest["iou_to_tk"]) >= 0.5),
                "provisional_machine_classification": provisional,
                "final_visual_classification": None,
                "visual_reason": None,
                "overlay": str(rendered),
            }
        )

    report = {
        "protocol": (
            "Frozen threshold is the official measurement and was selected from validation only. "
            "The 0.001 threshold is diagnostic only and must not be used to tune a threshold on test groups."
        ),
        "model": str(args.model.resolve()),
        "dataset": str(dataset),
        "frozen_threshold": args.frozen_conf,
        "low_threshold_diagnostic_only": args.low_conf,
        "legend": {
            "green": "TK ground-truth box",
            "blue": "prediction at frozen validation threshold",
            "orange": "prediction at diagnostic low threshold",
            "magenta": "prediction with highest IoU to TK ground truth",
        },
        "images": report_rows,
        "rendered_overlays": rendered_paths,
    }
    (output / "tk_miss_diagnostics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
