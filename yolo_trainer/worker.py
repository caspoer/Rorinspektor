"""Treningsarbeider. Kjøres som egen prosess av ``training.start_training``.

Arbeideren gjentar fryseport-kontrollen før den rører GPU-en, trener på
train-splitten, velger kandidat utelukkende på val-splitten og verifiserer
etterpå at verken val- eller testfilene er endret. Testsettet evalueres aldri
her; sluttevaluering skjer i en separat, eksplisitt kommando.
"""
from __future__ import annotations

import json
import platform
import shutil
import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from yolo_trainer.config import atomic_write_json, read_json, sha256_file
from yolo_trainer.dataset import verify_fingerprint
from yolo_trainer.training import update_run

PROGRESS_INTERVAL_SECONDS = 5.0


def _load_dataset_state(config: dict[str, Any]) -> dict[str, Any]:
    dataset_path = Path(config["datasetPath"])
    manifest = read_json(dataset_path / "split_manifest.json")
    gate = read_json(dataset_path / "gate_report.json")
    fingerprint = (dataset_path / "dataset_fingerprint.txt").read_text(encoding="utf-8").strip()
    return {
        "path": dataset_path,
        "manifest": manifest,
        "gate": gate,
        "fingerprint": fingerprint,
        "data_yaml": dataset_path / "data.yaml",
    }


def _progress(run_path: Path, **fields: Any) -> None:
    payload = {"updatedAt": datetime.now(timezone.utc).isoformat()}
    payload.update(fields)
    atomic_write_json(run_path / "progress.json", payload)


def _watch_results(stop: threading.Event, run_path: Path, epochs: int) -> None:
    results_csv = run_path / "ultralytics" / "train" / "results.csv"
    while not stop.wait(PROGRESS_INTERVAL_SECONDS):
        if not results_csv.is_file():
            continue
        try:
            lines = results_csv.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        if len(lines) < 2:
            continue
        header = [column.strip() for column in lines[0].split(",")]
        try:
            values = [value.strip() for value in lines[-1].split(",")]
            row = dict(zip(header, values))
            epoch = int(float(row.get("epoch", 0))) + 1
        except (ValueError, IndexError):
            continue
        _progress(
            run_path,
            phase="training",
            epoch=epoch,
            epochs=epochs,
            precision=_float_or_none(row.get("metrics/precision(B)")),
            recall=_float_or_none(row.get("metrics/recall(B)")),
            map50=_float_or_none(row.get("metrics/mAP50(B)")),
            map50_95=_float_or_none(row.get("metrics/mAP50-95(B)")),
        )


def _float_or_none(value: str | None) -> float | None:
    try:
        return round(float(value), 6) if value is not None else None
    except ValueError:
        return None


def _environment(torch: Any, ultralytics: Any) -> dict[str, Any]:
    return {
        "timestampUtc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "ultralytics": ultralytics.__version__,
        "torch": torch.__version__,
        "cuda": torch.cuda.is_available(),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }


def main() -> int:
    run_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    if run_path is None or not (run_path / "config.json").is_file():
        print("FEIL: mangler kjøringsmappe eller config.json", file=sys.stderr)
        return 2
    config = read_json(run_path / "config.json")
    _progress(run_path, phase="starting", epochs=int(config["epochs"]))

    try:
        dataset = _load_dataset_state(config)
        verify_fingerprint(dataset)
        if not dataset["data_yaml"].is_file():
            raise RuntimeError(f"Mangler data.yaml: {dataset['data_yaml']}")

        from ultralytics import YOLO  # noqa: PLC0415
        import torch  # noqa: PLC0415
        import ultralytics  # noqa: PLC0415

        if str(config["device"]) != "cpu" and not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA er ikke tilgjengelig. Installer torch med cu128-wheel, "
                "eller kjør eksplisitt med device='cpu'."
            )

        update_run(
            run_path,
            environment=_environment(torch, ultralytics),
            datasetFingerprint=dataset["fingerprint"],
        )
        _progress(run_path, phase="training", epoch=0, epochs=int(config["epochs"]))

        stop_flag = threading.Event()
        watcher = threading.Thread(
            target=_watch_results,
            args=(stop_flag, run_path, int(config["epochs"])),
            daemon=True,
        )
        watcher.start()
        try:
            model = YOLO(config["model"])
            model.train(
                data=config["dataYaml"],
                epochs=int(config["epochs"]),
                imgsz=int(config["imgsz"]),
                batch=int(config["batch"]),
                device=str(config["device"]),
                workers=int(config["workers"]),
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
                seed=int(config["seed"]),
                deterministic=True,
                amp=True,
                cache="disk",
                project=str(run_path / "ultralytics"),
                name="train",
                exist_ok=False,
                save_period=10,
                plots=True,
                verbose=True,
            )
        finally:
            stop_flag.set()
            watcher.join(timeout=10)

        best = run_path / "ultralytics" / "train" / "weights" / "best.pt"
        if not best.is_file():
            raise RuntimeError(f"Mangler beste modell etter trening: {best}")
        (run_path / "weights").mkdir(exist_ok=True)
        shutil.copy2(best, run_path / "weights" / "best.pt")

        verify_fingerprint(dataset)
        _progress(run_path, phase="validating", epoch=int(config["epochs"]), epochs=int(config["epochs"]))

        validation = YOLO(str(run_path / "weights" / "best.pt")).val(
            data=config["dataYaml"],
            split="val",
            imgsz=int(config["imgsz"]),
            batch=int(config["batch"]) if int(config["batch"]) > 0 else 16,
            device=str(config["device"]),
            workers=int(config["workers"]),
            project=str(run_path / "ultralytics"),
            name="validation",
            exist_ok=False,
            plots=True,
            verbose=True,
        )
        report = {
            "protocol": "validation_only; locked test must not be used for selection",
            "datasetID": config["datasetID"],
            "datasetFingerprint": dataset["fingerprint"],
            "taxonomyVersion": config.get("taxonomyVersion"),
            "bestModel": str(run_path / "weights" / "best.pt"),
            "bestModelSha256": sha256_file(run_path / "weights" / "best.pt"),
            "validationPrecision": float(validation.box.mp),
            "validationRecall": float(validation.box.mr),
            "validationMap50": float(validation.box.map50),
            "validationMap50_95": float(validation.box.map),
            "config": config,
            "environment": _environment(torch, ultralytics),
            "lockedSplitVerifiedAfterTraining": True,
            "finishedAt": datetime.now(timezone.utc).isoformat(),
        }
        atomic_write_json(run_path / "validation_metrics.json", report)
        _progress(
            run_path,
            phase="completed",
            epoch=int(config["epochs"]),
            epochs=int(config["epochs"]),
            precision=round(report["validationPrecision"], 6),
            recall=round(report["validationRecall"], 6),
            map50=round(report["validationMap50"], 6),
            map50_95=round(report["validationMap50_95"], 6),
        )
        update_run(
            run_path,
            status="completed",
            phase="completed",
            finishedAt=datetime.now(timezone.utc).isoformat(),
            validation=report,
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _progress(run_path, phase="failed", error=str(exc))
        update_run(
            run_path,
            status="failed",
            phase="failed",
            finishedAt=datetime.now(timezone.utc).isoformat(),
            error=str(exc),
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
