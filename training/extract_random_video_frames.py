"""Extract reproducible random inspection-frame candidates from every video.

The output is deliberately named *candidates*: frames are not normal labels and
must be reviewed before they are used in any training dataset.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import cv2


VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".wmv"}


def video_id(video: Path, root: Path) -> str:
    relative = str(video.relative_to(root)).replace("\\", "/")
    digest = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:12]
    safe_stem = "".join(char if char.isalnum() else "_" for char in video.stem)[:55].strip("_")
    return f"{safe_stem}_{digest}"


def sample_indices(
    frame_count: int,
    wanted: int,
    seed_text: str,
    start_fraction: float,
    end_fraction: float,
    min_seconds: float,
    fps: float,
) -> list[int]:
    start = max(int(frame_count * start_fraction), math.ceil(min_seconds * fps))
    end = max(start + 1, int(frame_count * end_fraction))
    candidates = range(start, min(end, frame_count))
    wanted = min(wanted, len(candidates))
    rng = random.Random(int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest(), 16))
    return sorted(rng.sample(candidates, wanted))


def extract_video(
    video: Path,
    root: Path,
    frames_root: Path,
    frames_per_video: int,
    seed: int,
    quality: int,
    start_fraction: float,
    end_fraction: float,
    min_seconds: float,
) -> dict[str, object]:
    identifier = video_id(video, root)
    destination = frames_root / identifier
    existing = sorted(destination.glob("*.jpg")) if destination.is_dir() else []
    if len(existing) >= frames_per_video:
        return {"video": str(video), "video_id": identifier, "status": "skipped_complete", "saved": len(existing)}

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        return {"video": str(video), "video_id": identifier, "status": "unreadable", "saved": 0}
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if frame_count <= 0:
        capture.release()
        return {"video": str(video), "video_id": identifier, "status": "no_frame_count", "saved": 0}
    if fps <= 0:
        capture.release()
        return {"video": str(video), "video_id": identifier, "status": "no_fps", "saved": 0}

    destination.mkdir(parents=True, exist_ok=True)
    requested = sample_indices(
        frame_count,
        frames_per_video,
        f"{seed}:{identifier}",
        start_fraction,
        end_fraction,
        min_seconds,
        fps,
    )
    if not requested:
        capture.release()
        return {
            "video": str(video),
            "video_id": identifier,
            "status": "no_window_after_min_seconds",
            "frame_count": frame_count,
            "fps": fps,
            "saved": 0,
        }
    saved: list[dict[str, object]] = []
    failed: list[int] = []
    for ordinal, frame_index in enumerate(requested, start=1):
        target = destination / f"frame_{ordinal:02d}_source_{frame_index:09d}.jpg"
        if target.is_file() and target.stat().st_size > 0:
            saved.append({"requested_frame": frame_index, "image": str(target)})
            continue
        capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
        ok, frame = capture.read()
        if not ok or frame is None:
            failed.append(frame_index)
            continue
        if not cv2.imwrite(str(target), frame, [cv2.IMWRITE_JPEG_QUALITY, quality]):
            failed.append(frame_index)
            continue
        saved.append({"requested_frame": frame_index, "image": str(target)})
    capture.release()
    return {
        "video": str(video),
        "video_id": identifier,
        "status": "ok" if len(saved) == len(requested) else "partial",
        "frame_count": frame_count,
        "sample_window": [start_fraction, end_fraction],
        "min_seconds": min_seconds,
        "fps": fps,
        "requested": len(requested),
        "saved": len(saved),
        "failed_frames": failed,
        "frames": saved,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frames-per-video", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jpeg-quality", type=int, default=95)
    parser.add_argument("--start-fraction", type=float, default=0.0)
    parser.add_argument("--end-fraction", type=float, default=1.0)
    parser.add_argument("--min-seconds", type=float, default=0.0)
    parser.add_argument("--max-videos", type=int, default=0, help="0 means every video")
    args = parser.parse_args()

    root = args.videos.resolve()
    if not root.is_dir():
        raise FileNotFoundError(root)
    if args.frames_per_video <= 0:
        raise ValueError("--frames-per-video må være positiv")
    if not 0 <= args.start_fraction < args.end_fraction <= 1:
        raise ValueError("uttrekksvinduet må være innenfor 0–1 og ha positiv bredde")
    if args.min_seconds < 0:
        raise ValueError("--min-seconds kan ikke være negativ")
    output = args.out.resolve()
    frames_root = output / "frames"
    output.mkdir(parents=True, exist_ok=True)
    frames_root.mkdir(parents=True, exist_ok=True)
    manifest = output / "video_manifest.jsonl"
    summary_csv = output / "summary.csv"

    videos = sorted(
        path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES
    )
    if args.max_videos:
        videos = videos[: args.max_videos]
    if not videos:
        raise ValueError("Fant ingen videofiler")

    write_header = not summary_csv.exists() or summary_csv.stat().st_size == 0
    totals = {"ok": 0, "partial": 0, "unreadable": 0, "no_frame_count": 0, "skipped_complete": 0, "saved": 0}
    with manifest.open("a", encoding="utf-8") as jsonl_handle, summary_csv.open("a", newline="", encoding="utf-8") as csv_handle:
        writer = csv.DictWriter(csv_handle, fieldnames=["video_id", "status", "frame_count", "requested", "saved", "video"])
        if write_header:
            writer.writeheader()
        for number, video in enumerate(videos, start=1):
            result = extract_video(
                video,
                root,
                frames_root,
                args.frames_per_video,
                args.seed,
                args.jpeg_quality,
                args.start_fraction,
                args.end_fraction,
                args.min_seconds,
            )
            totals[str(result["status"])] = totals.get(str(result["status"]), 0) + 1
            totals["saved"] += int(result.get("saved", 0))
            jsonl_handle.write(json.dumps(result, ensure_ascii=False) + "\n")
            jsonl_handle.flush()
            writer.writerow({key: result.get(key, "") for key in writer.fieldnames})
            csv_handle.flush()
            print(
                f"{number}/{len(videos)} {result['status']} saved={result.get('saved', 0)} "
                f"{video.name}",
                flush=True,
            )
    print("SUMMARY=" + json.dumps(totals, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, cv2.error) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
