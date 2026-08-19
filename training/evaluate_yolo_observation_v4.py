"""Én endelig evaluering av valgt v4-kandidat på den låste testen."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0")
    parser.add_argument("--final-evaluation", action="store_true", help="Må settes for å bekrefte bruk av låst testsett")
    args = parser.parse_args()
    if not args.final_evaluation:
        parser.error("Bruk --final-evaluation først etter at kandidat er valgt på valideringssettet")
    if args.report.exists():
        raise FileExistsError(f"Rapport finnes allerede og blir ikke overskrevet: {args.report}")

    from ultralytics import YOLO

    metrics = YOLO(str(args.model.resolve())).val(
        data=str(args.data.resolve()), split="test", imgsz=args.imgsz, batch=args.batch,
        device=args.device, workers=4, project=str(args.project.resolve()), name=args.name,
        exist_ok=False, plots=True, verbose=True,
    )
    report = {
        "protocol": "final locked-test evaluation",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": str(args.model.resolve()),
        "test_precision": float(metrics.box.mp),
        "test_recall": float(metrics.box.mr),
        "test_map50": float(metrics.box.map50),
        "test_map50_95": float(metrics.box.map),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("TEST_METRICS=" + json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
