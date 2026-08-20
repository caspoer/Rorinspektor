"""Extract uniformly spaced, traceable review candidates from named videos.

The output is not a training set.  Each source video is assigned an explicit,
neutral inspection-group ID and every derived frame retains its source time and
frame number in ``video_manifest.csv``.  Labels must be created only after
visual review.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def phash(gray: np.ndarray) -> str:
    reduced = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)
    values = cv2.dct(np.float32(reduced))[:8, :8].flatten()[1:]
    median = float(np.median(values))
    result = 0
    for value in values:
        result = (result << 1) | int(value >= median)
    return f"{result:016X}"


def parse_video(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("Video må gis som GRUPPE=FILSTI")
    group, path = value.split("=", 1)
    group = group.strip()
    if not group or not all(character.isalnum() or character in "_-" for character in group):
        raise argparse.ArgumentTypeError("Gruppen må kun inneholde bokstaver, tall, _ eller -")
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise argparse.ArgumentTypeError(f"Video finnes ikke: {source}")
    return group, source


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", action="append", required=True, type=parse_video, help="GRUPPE=FILSTI; gjentas for hver video")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--every-seconds", type=float, default=3.0)
    parser.add_argument("--start-seconds", type=float, default=3.0)
    parser.add_argument("--jpeg-quality", type=int, default=95)
    args = parser.parse_args()
    if args.every_seconds <= 0 or args.start_seconds < 0:
        raise SystemExit("every-seconds må være positiv og start-seconds kan ikke være negativ")
    groups = [group for group, _ in args.video]
    if len(groups) != len(set(groups)):
        raise SystemExit("Hver video må ha en unik gruppe-ID")
    output = args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    frames_root = output / "frames"
    frames_root.mkdir()
    rows: list[dict[str, object]] = []
    videos: list[dict[str, object]] = []

    for group, source in args.video:
        source_hash = sha256(source)
        capture = cv2.VideoCapture(str(source))
        if not capture.isOpened():
            raise SystemExit(f"Kan ikke åpne video: {source}")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if fps <= 0 or frame_count <= 0 or width <= 0 or height <= 0:
            capture.release()
            raise SystemExit(f"Ugyldige videometadata for {source}")
        duration = frame_count / fps
        frame_dir = frames_root / group
        frame_dir.mkdir()
        frame_index = int(round(args.start_seconds * fps))
        step = max(1, int(round(args.every_seconds * fps)))
        ordinal = 0
        while frame_index < frame_count:
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, image = capture.read()
            if not ok or image is None:
                frame_index += step
                continue
            ordinal += 1
            second = frame_index / fps
            name = f"{group}_t{second:08.3f}_f{frame_index:09d}.jpg"
            target = frame_dir / name
            if not cv2.imwrite(str(target), image, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality]):
                capture.release()
                raise SystemExit(f"Klarte ikke lagre {target}")
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            rows.append({
                "group": group, "source_video": str(source), "source_sha256": source_hash,
                "frame": name, "relative_frame": str(target.relative_to(output)).replace("\\", "/"),
                "ordinal": ordinal, "frame_index": frame_index, "seconds": f"{second:.3f}",
                "fps": f"{fps:.6f}", "width": width, "height": height,
                "sharpness": f"{cv2.Laplacian(gray, cv2.CV_64F).var():.3f}", "phash": phash(gray),
                "review_status": "pending", "decision": "", "notes": "",
            })
            frame_index += step
        capture.release()
        videos.append({
            "group": group, "source_video": str(source), "source_sha256": source_hash,
            "fps": fps, "frame_count": frame_count, "duration_seconds": duration,
            "width": width, "height": height, "extracted_frames": ordinal,
        })

    fields = ["group", "source_video", "source_sha256", "frame", "relative_frame", "ordinal", "frame_index", "seconds", "fps", "width", "height", "sharpness", "phash", "review_status", "decision", "notes"]
    with (output / "video_manifest.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {"videos": videos, "total_frames": len(rows), "review_only": True, "split_rule": "All frames from a group must remain in one inspection split."}
    (output / "intake_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
