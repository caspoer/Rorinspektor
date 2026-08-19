"""Tren en kandidatmodell på v4 uten å se på det låste testsettet.

Velg kandidat etter ``validation_metrics.json``. Kjør deretter den separate
``evaluate_yolo_observation_v4.py`` nøyaktig én gang for sluttevaluering.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--model", type=Path, default=Path(r"D:\rorinspektor\yolo26n.pt"))
    parser.add_argument("--epochs", type=int, default=180)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=-1, help="-1 finner trygg GPU-batch automatisk")
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    data, project, model_path = args.data.resolve(), args.project.resolve(), args.model.resolve()
    if not data.is_file():
        raise FileNotFoundError(data)
    if not model_path.is_file():
        raise FileNotFoundError(model_path)
    run_dir = project / args.name
    if run_dir.exists():
        raise FileExistsError(f"Kjøringsmappe finnes allerede: {run_dir}")
    project.mkdir(parents=True, exist_ok=True)

    from ultralytics import YOLO
    import torch
    import ultralytics

    model = YOLO(str(model_path))
    # Bevisst moderate augmenteringer: CCTV-bildene har allerede ekte variasjon
    # i lys, fukt, avstand og kameravinkel. Vi roterer/flip'er ikke tekst og
    # klokke-/meter-overlayen kunstig.
    model.train(
        data=str(data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        optimizer="auto",
        cos_lr=True,
        patience=40,
        close_mosaic=15,
        hsv_h=0.01,
        hsv_s=0.35,
        hsv_v=0.30,
        translate=0.05,
        scale=0.25,
        fliplr=0.0,
        flipud=0.0,
        mosaic=0.5,
        mixup=0.0,
        seed=42,
        deterministic=True,
        amp=True,
        cache="disk",
        project=str(project),
        name=args.name,
        exist_ok=False,
        save_period=10,
        plots=True,
        verbose=True,
    )

    best_model = run_dir / "weights" / "best.pt"
    if not best_model.is_file():
        raise FileNotFoundError(f"Mangler beste modell etter trening: {best_model}")
    metrics = YOLO(str(best_model)).val(
        data=str(data), split="val", imgsz=args.imgsz,
        batch=args.batch if args.batch > 0 else 16,
        device=args.device, workers=args.workers,
        project=str(project), name=f"{args.name}_validation", exist_ok=False,
        plots=True, verbose=True,
    )
    report = {
        "protocol": "validation_only; locked test must not be used for selection",
        "best_model": str(best_model),
        "validation_precision": float(metrics.box.mp),
        "validation_recall": float(metrics.box.mr),
        "validation_map50": float(metrics.box.map50),
        "validation_map50_95": float(metrics.box.map),
        "config": vars(args) | {"data": str(data), "project": str(project), "model": str(model_path)},
        "environment": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "python": sys.version,
            "platform": platform.platform(),
            "ultralytics": ultralytics.__version__,
            "torch": torch.__version__,
            "cuda": torch.cuda.is_available(),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        },
    }
    (run_dir / "validation_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("VALIDATION_METRICS=" + json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
