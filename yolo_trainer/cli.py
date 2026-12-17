"""Kommandolinje for bulk-arbeid uten HTTP.

Eksempler (fra repo-roten):

    python -m yolo_trainer.cli scan --root "D:\\videoer"
    python -m yolo_trainer.cli extract --root "D:\\videoer" --stride-seconds 2
    python -m yolo_trainer.cli project --name zapit-1
    python -m yolo_trainer.cli build --project zapit-1 --seed 42
    python -m yolo_trainer.cli gate --dataset ds-pipe-findings-v2-draft-s42-...
    python -m yolo_trainer.cli train --dataset <id> --epochs 180 --wait
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from yolo_trainer.dataset import build_dataset, load_dataset
from yolo_trainer.project import add_frames_to_project, create_project, list_projects
from yolo_trainer.training import get_run, list_runs, start_training, stop_run
from yolo_trainer.video_ingest import iter_videos, load_video_results, scan


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yolo_trainer", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    scan_parser = sub.add_parser("scan", help="Finn videofiler")
    scan_parser.add_argument("--root", type=Path, required=True)
    scan_parser.add_argument("--no-recursive", action="store_true")
    scan_parser.add_argument("--max-videos", type=int, default=0)

    extract_parser = sub.add_parser("extract", help="Trekk ut kandidatframes")
    extract_parser.add_argument("--root", type=Path, required=True)
    extract_parser.add_argument("--videos", nargs="*", default=None)
    extract_parser.add_argument("--stride-seconds", type=float, default=2.0)
    extract_parser.add_argument("--max-frames", type=int, default=120)
    extract_parser.add_argument("--start-fraction", type=float, default=0.0)
    extract_parser.add_argument("--end-fraction", type=float, default=1.0)
    extract_parser.add_argument("--min-seconds", type=float, default=0.0)
    extract_parser.add_argument("--dedup-distance", type=int, default=3)
    extract_parser.add_argument("--blur-threshold", type=float, default=40.0)
    extract_parser.add_argument("--jpeg-quality", type=int, default=95)
    extract_parser.add_argument("--seed", type=int, default=42)
    extract_parser.add_argument(
        "--resume",
        action="store_true",
        help="Hopp over videoer som allerede har status ok/partial i videos.jsonl",
    )

    project_parser = sub.add_parser("project", help="Lag YOLO Trainer-prosjekt")
    project_parser.add_argument("--name", required=True)
    project_parser.add_argument("--video-id", action="append", default=None)
    project_parser.add_argument("--taxonomy", default=None)
    project_parser.add_argument(
        "--add",
        action="store_true",
        help="Legg nye kandidatframes til et eksisterende prosjekt i stedet for å lage nytt",
    )

    build_parser = sub.add_parser("build", help="Bygg frosset YOLO-datasett")
    build_parser.add_argument("--project", required=True)
    build_parser.add_argument("--dataset-id", default=None)
    build_parser.add_argument("--taxonomy", default=None)
    build_parser.add_argument("--seed", type=int, default=42)
    build_parser.add_argument("--train-fraction", type=float, default=0.70)
    build_parser.add_argument("--val-fraction", type=float, default=0.15)
    build_parser.add_argument("--test-fraction", type=float, default=0.15)
    build_parser.add_argument(
        "--allow-video-split",
        action="store_true",
        help=(
            "Eksperiment: videoer uten inspeksjonsgruppe får egen gruppe. "
            "Fryseporten feiler da, så datasettet kan ikke trenes."
        ),
    )

    gate_parser = sub.add_parser("gate", help="Vis fryseporten for et datasett")
    gate_parser.add_argument("--dataset", required=True)

    sub.add_parser("projects", help="List prosjekter")
    sub.add_parser("datasets", help="List datasett")
    sub.add_parser("runs", help="List kjøringer")

    train_parser = sub.add_parser("train", help="Start trening (krever bestått port)")
    train_parser.add_argument("--dataset", required=True)
    train_parser.add_argument("--model", default=None)
    train_parser.add_argument("--epochs", type=int, default=180)
    train_parser.add_argument("--imgsz", type=int, default=960)
    train_parser.add_argument("--batch", type=int, default=-1)
    train_parser.add_argument("--device", default="0")
    train_parser.add_argument("--workers", type=int, default=4)
    train_parser.add_argument("--seed", type=int, default=42)
    train_parser.add_argument("--wait", action="store_true")
    train_parser.add_argument("--interval", type=float, default=30.0)

    status_parser = sub.add_parser("status", help="Vis status for en kjøring")
    status_parser.add_argument("--run", required=True)

    stop_parser = sub.add_parser("stop", help="Stopp en kjøring")
    stop_parser.add_argument("--run", required=True)

    serve_parser = sub.add_parser("serve", help="Start HTTP-serveren")
    serve_parser.add_argument("--host", default=None)
    serve_parser.add_argument("--port", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "scan":
        _print(scan(args.root, recursive=not args.no_recursive, max_videos=args.max_videos))
        return 0

    if args.command == "extract":
        from yolo_trainer.video_ingest import extract  # noqa: PLC0415

        root: Path = args.root
        if args.videos:
            paths = [Path(item) for item in args.videos]
            missing = [str(path) for path in paths if not path.is_file()]
            if missing:
                print("FEIL: mangler videofiler: " + ", ".join(missing[:5]), file=sys.stderr)
                return 1
            if not root.is_dir():
                root = paths[0].resolve().parent
        else:
            paths = iter_videos(root, recursive=True)
            if not paths:
                print(f"FEIL: fant ingen videofiler under {root}", file=sys.stderr)
                return 1
        if args.resume:
            done = {
                result.get("video")
                for result in load_video_results()
                if result.get("status") in {"ok", "partial"}
            }
            paths = [path for path in paths if str(path) not in done]
            if not paths:
                print("Ingen nye videoer å trekke ut (alle er allerede behandlet).")
                return 0
        _print(
            extract(
                paths,
                root,
                stride_seconds=args.stride_seconds,
                max_frames_per_video=args.max_frames,
                start_fraction=args.start_fraction,
                end_fraction=args.end_fraction,
                min_seconds=args.min_seconds,
                dedup_distance=args.dedup_distance,
                blur_threshold=args.blur_threshold,
                jpeg_quality=args.jpeg_quality,
                seed=args.seed,
            )
        )
        return 0

    if args.command == "project":
        if args.add:
            _print(
                add_frames_to_project(
                    args.name, video_ids=args.video_id, taxonomy_version=args.taxonomy
                )
            )
        else:
            _print(
                create_project(
                    args.name, video_ids=args.video_id, taxonomy_version=args.taxonomy
                )
            )
        return 0

    if args.command == "build":
        _print(
            build_dataset(
                args.project,
                dataset_id=args.dataset_id,
                taxonomy_version=args.taxonomy,
                seed=args.seed,
                train_fraction=args.train_fraction,
                val_fraction=args.val_fraction,
                test_fraction=args.test_fraction,
                allow_video_split=args.allow_video_split,
            )
        )
        return 0

    if args.command == "gate":
        dataset = load_dataset(args.dataset)
        _print(dataset["gate"])
        return 0

    if args.command == "projects":
        _print({"projects": list_projects()})
        return 0

    if args.command == "datasets":
        from yolo_trainer.config import datasets_root  # noqa: PLC0415

        entries = []
        for path in sorted(datasets_root().iterdir()):
            gate_path = path / "gate_report.json"
            entries.append(
                {
                    "datasetID": path.name,
                    "passed": json.loads(gate_path.read_text(encoding="utf-8")).get("passed")
                    if gate_path.is_file()
                    else False,
                }
            )
        _print({"datasets": entries})
        return 0

    if args.command == "runs":
        _print({"runs": list_runs()})
        return 0

    if args.command == "train":
        run = start_training(
            {
                "dataset_id": args.dataset,
                "model": args.model,
                "epochs": args.epochs,
                "imgsz": args.imgsz,
                "batch": args.batch,
                "device": args.device,
                "workers": args.workers,
                "seed": args.seed,
            }
        )
        _print(run)
        if not args.wait:
            return 0
        while True:
            current = get_run(run["runId"], log_tail=20)
            if current.get("status") in {"completed", "failed", "stopped"}:
                _print(current)
                return 0 if current.get("status") == "completed" else 1
            time.sleep(max(5.0, args.interval))

    if args.command == "status":
        _print(get_run(args.run, log_tail=50))
        return 0

    if args.command == "stop":
        _print(stop_run(args.run))
        return 0

    if args.command == "serve":
        from yolo_trainer.config import API_HOST, API_PORT  # noqa: PLC0415

        import uvicorn  # noqa: PLC0415

        uvicorn.run(
            "yolo_trainer.main:app",
            host=args.host or API_HOST,
            port=args.port or API_PORT,
        )
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
