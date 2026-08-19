"""Train and evaluate the first one-class pipe-observation YOLO baseline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultralytics import YOLO


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", default="observasjon_v8n_baseline")
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=-1, help="-1 lets Ultralytics choose a safe GPU batch size")
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    data = args.data.resolve()
    if not data.is_file():
        raise FileNotFoundError(data)
    args.project.mkdir(parents=True, exist_ok=True)

    model = YOLO(args.model)
    model.train(
        data=str(data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        optimizer="auto",
        cos_lr=True,
        patience=25,
        close_mosaic=10,
        seed=42,
        deterministic=True,
        amp=True,
        project=str(args.project),
        name=args.name,
        exist_ok=False,
        save_period=10,
        plots=True,
        verbose=True,
    )

    run_dir = args.project / args.name
    best_model = run_dir / "weights" / "best.pt"
    if not best_model.is_file():
        raise FileNotFoundError(f"Mangler beste modell etter trening: {best_model}")

    metrics = YOLO(str(best_model)).val(
        data=str(data),
        split="test",
        imgsz=args.imgsz,
        # AutoBatch (-1) is valid during training but not for standalone validation.
        batch=args.batch if args.batch > 0 else 16,
        device=args.device,
        workers=args.workers,
        project=str(args.project),
        name=f"{args.name}_test",
        exist_ok=False,
        plots=True,
        verbose=True,
    )
    report = {
        "best_model": str(best_model),
        "test_precision": float(metrics.box.mp),
        "test_recall": float(metrics.box.mr),
        "test_map50": float(metrics.box.map50),
        "test_map50_95": float(metrics.box.map),
    }
    (run_dir / "test_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("TEST_METRICS=" + json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
