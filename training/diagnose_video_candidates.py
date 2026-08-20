"""Run a frozen YOLO TK/RE model diagnostically over reviewed video frames.

Predictions are ranking aids only.  This tool never writes labels and never
changes a confidence threshold using the candidate videos.  It records both
the official frozen threshold and a very low diagnostic threshold so that a
human reviewer can distinguish no response from weak model evidence.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
from ultralytics import YOLO


def draw_box(image, box, colour, label: str) -> None:
    x1, y1, x2, y2 = (int(value) for value in box)
    cv2.rectangle(image, (x1, y1), (x2, y2), colour, 3)
    cv2.putText(image, label, (max(0, x1), max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 2, cv2.LINE_AA)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--intake", type=Path, required=True, help="Output folder from extract_review_video_frames.py")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frozen-confidence", type=float, required=True)
    parser.add_argument("--diagnostic-confidence", type=float, default=0.001)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--top-per-class", type=int, default=24)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()
    if not 0 < args.frozen_confidence <= 1 or not 0 < args.diagnostic_confidence <= args.frozen_confidence:
        raise SystemExit("Tersklene må oppfylle 0 < diagnostisk <= frosset <= 1")
    intake, output = args.intake.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    with (intake / "video_manifest.csv").open(encoding="utf-8-sig", newline="") as handle:
        frames = list(csv.DictReader(handle))
    if not frames:
        raise SystemExit("Video-manifestet er tomt")
    paths = [str(intake / row["relative_frame"]) for row in frames]
    model = YOLO(str(args.model.resolve()))
    predictions = model.predict(
        source=paths, conf=args.diagnostic_confidence, imgsz=args.imgsz, batch=args.batch,
        device=args.device, verbose=False, max_det=30,
    )
    if len(predictions) != len(frames):
        raise RuntimeError(f"Forventet {len(frames)} resultater, fikk {len(predictions)}")
    names = {int(key): str(value) for key, value in model.names.items()}
    detections: list[dict[str, object]] = []
    summaries: list[dict[str, object]] = []
    for frame, result in zip(frames, predictions):
        max_conf = {name: 0.0 for name in names.values()}
        frozen_count = {name: 0 for name in names.values()}
        boxes = result.boxes
        if boxes is not None:
            for index, (coordinates, confidence, class_id) in enumerate(zip(boxes.xyxy.cpu().tolist(), boxes.conf.cpu().tolist(), boxes.cls.cpu().tolist()), start=1):
                class_name = names[int(class_id)]
                max_conf[class_name] = max(max_conf[class_name], float(confidence))
                is_frozen = float(confidence) >= args.frozen_confidence
                if is_frozen:
                    frozen_count[class_name] += 1
                detections.append({
                    "group": frame["group"], "frame": frame["frame"], "seconds": frame["seconds"],
                    "rank_in_frame": index, "class_id": int(class_id), "class_name": class_name,
                    "confidence": f"{float(confidence):.6f}", "frozen_threshold_hit": str(is_frozen).lower(),
                    "x1": f"{coordinates[0]:.2f}", "y1": f"{coordinates[1]:.2f}", "x2": f"{coordinates[2]:.2f}", "y2": f"{coordinates[3]:.2f}",
                })
        summaries.append({
            **frame,
            **{f"max_{name.lower()}_confidence": f"{max_conf[name]:.6f}" for name in names.values()},
            **{f"frozen_{name.lower()}_count": frozen_count[name] for name in names.values()},
        })

    selected: set[str] = set()
    for class_name in names.values():
        field = f"max_{class_name.lower()}_confidence"
        ranked = sorted(summaries, key=lambda row: float(row[field]), reverse=True)
        selected.update(str(row["frame"]) for row in ranked[:args.top_per_class] if float(row[field]) > 0)
    for row in summaries:
        if any(int(row[f"frozen_{name.lower()}_count"]) for name in names.values()):
            selected.add(str(row["frame"]))
    for row in summaries:
        row["selected_for_visual_review"] = str(row["frame"] in selected).lower()

    output.mkdir(parents=True, exist_ok=True)
    fields = ["group", "frame", "seconds", "rank_in_frame", "class_id", "class_name", "confidence", "frozen_threshold_hit", "x1", "y1", "x2", "y2"]
    with (output / "diagnostic_detections.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(detections)
    summary_fields = list(summaries[0])
    with (output / "frame_diagnostic_summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_fields)
        writer.writeheader()
        writer.writerows(summaries)

    by_frame: dict[str, list[dict[str, object]]] = {}
    for row in detections:
        by_frame.setdefault(str(row["frame"]), []).append(row)
    overlay_dir = output / "review_overlays"
    overlay_dir.mkdir()
    rendered = []
    for frame in summaries:
        if frame["selected_for_visual_review"] != "true":
            continue
        image = cv2.imread(str(intake / frame["relative_frame"]))
        if image is None:
            continue
        for detection in by_frame.get(str(frame["frame"]), []):
            confidence = float(detection["confidence"])
            colour = (0, 255, 0) if confidence >= args.frozen_confidence else (0, 165, 255)
            draw_box(image, [float(detection[key]) for key in ("x1", "y1", "x2", "y2")], colour, f"{detection['class_name']} {confidence:.3f}")
        caption = f"{frame['group']}  t={frame['seconds']}s  grønn=frosset {args.frozen_confidence:.6f}; oransje=diagnostisk"
        cv2.rectangle(image, (0, 0), (min(image.shape[1], 1000), 32), (0, 0, 0), -1)
        cv2.putText(image, caption, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        target = overlay_dir / str(frame["frame"])
        cv2.imwrite(str(target), image, [cv2.IMWRITE_JPEG_QUALITY, 95])
        rendered.append(str(target))
    report = {
        "model": str(args.model.resolve()), "intake": str(intake), "frames": len(frames),
        "frozen_confidence": args.frozen_confidence, "diagnostic_confidence": args.diagnostic_confidence,
        "class_names": names, "detections_at_diagnostic_threshold": len(detections),
        "frames_with_frozen_detection": sum(any(int(row[f"frozen_{name.lower()}_count"]) for name in names.values()) for row in summaries),
        "selected_review_frames": len(selected), "rendered_overlays": len(rendered),
        "protocol": "Diagnostics only. No labels were written and the confidence threshold was not retuned on these frames.",
    }
    (output / "diagnostic_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
