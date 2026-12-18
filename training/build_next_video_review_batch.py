"""Select new local inspection groups and build a bounded review batch.

Uses the private pseudonym inventory. Offline cloud placeholders are skipped.
The output is review material only; no labels or negative decisions are made.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path


OFFLINE = 0x1000


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--videos", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--previous", type=Path, action="append", default=[], help="Prior video_manifest.csv files")
    parser.add_argument("--state", type=Path, help="Review app state with previously used inspection groups")
    parser.add_argument("--max-videos", type=int, default=12)
    parser.add_argument("--max-frames-per-video", type=int, help="Pick distinct frames across each recording")
    parser.add_argument("--every-seconds", type=float, default=3.0)
    parser.add_argument("--min-bytes", type=int, default=20_000_000)
    parser.add_argument("--max-bytes", type=int, default=70_000_000)
    args = parser.parse_args()
    if args.max_videos < 1 or args.every_seconds <= 0 or args.min_bytes > args.max_bytes:
        parser.error("Invalid selection limits")
    if args.max_frames_per_video is not None and args.max_frames_per_video < 1:
        parser.error("max-frames-per-video must be positive")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error("Output directory is not empty")

    used = set()
    if args.state:
        state = json.loads(args.state.read_text(encoding="utf-8"))
        used.update(item["group"] for item in state.values() if item.get("group"))
    for prior in args.previous:
        with prior.open(encoding="utf-8-sig", newline="") as source:
            used.update(row["group"] for row in csv.DictReader(source))
    with args.inventory.open(encoding="utf-8-sig", newline="") as source:
        inventory = list(csv.DictReader(source))
    selected = []
    root = args.videos.resolve()
    for row in sorted(inventory, key=lambda item: int(item["bytes"])):
        group = row["group_id"]
        size = int(row["bytes"])
        if group in used or not args.min_bytes <= size <= args.max_bytes:
            continue
        if args.max_frames_per_video is not None and row["status"] == "NEEDS_GROUP_REVIEW":
            continue
        candidate = (root / row["path"]).resolve()
        if root not in candidate.parents or not candidate.is_file():
            continue
        if candidate.stat().st_file_attributes & OFFLINE:
            continue
        selected.append((group, candidate))
        used.add(group)
        if len(selected) >= args.max_videos:
            break
    if not selected:
        raise SystemExit("No new local videos matched the selection limits")

    scripts = Path(__file__).resolve().parent
    command = [sys.executable, str(scripts / "extract_review_video_frames.py")]
    for group, path in selected:
        command.extend(["--video", f"{group}={path}"])
    command.extend(["--out", str(args.out), "--every-seconds", str(args.every_seconds), "--start-seconds", "3", "--jpeg-quality", "85"])
    if args.max_frames_per_video is not None:
        command.extend(["--max-frames-per-video", str(args.max_frames_per_video)])
    subprocess.run(command, check=True)
    subprocess.run([sys.executable, str(scripts / "render_video_review_sheet.py"), "--intake", str(args.out)], check=True)
    print(f"Built review batch from {len(selected)} new inspection groups: {args.out}")


if __name__ == "__main__":
    main()
