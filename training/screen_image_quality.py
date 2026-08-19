"""Conservative technical quality screening for manually reviewed YOLO frames.

The script never deletes or moves images. It writes a CSV with measurable warning
flags so a human can review possible bad frames before excluding them from a dataset.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np


def screen_image(image_path: Path) -> dict[str, object]:
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    base = {"file": image_path.name, "path": str(image_path)}
    if image is None:
        return {**base, "status": "unreadable", "width": "", "height": "", "mean_gray": "", "std_gray": "", "blur": "", "black_ratio": "", "white_ratio": "", "flags": "unreadable"}

    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mean = float(np.mean(gray))
    std = float(np.std(gray))
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    # Ignore the usual timestamp strip and outer rim when rating useful pipe detail.
    content = gray[int(height * 0.18):int(height * 0.92), int(width * 0.05):int(width * 0.95)]
    content_std = float(np.std(content))
    content_blur = float(cv2.Laplacian(content, cv2.CV_64F).var())
    black_ratio = float(np.mean(gray <= 8))
    white_ratio = float(np.mean(gray >= 247))

    flags: list[str] = []
    if min(width, height) < 320:
        flags.append("low_resolution")
    if black_ratio >= 0.98:
        flags.append("almost_black")
    if white_ratio >= 0.98:
        flags.append("almost_white")
    if std < 4.0:
        flags.append("almost_uniform")
    # This is intentionally only a review flag; dim pipe footage can still be useful.
    if content_blur < 8.0 and content_std < 12.0:
        flags.append("very_blurry_review")

    return {
        **base,
        "status": "ok",
        "width": width,
        "height": height,
        "mean_gray": f"{mean:.2f}",
        "std_gray": f"{std:.2f}",
        "blur": f"{blur:.2f}",
        "content_std": f"{content_std:.2f}",
        "content_blur": f"{content_blur:.2f}",
        "black_ratio": f"{black_ratio:.4f}",
        "white_ratio": f"{white_ratio:.4f}",
        "flags": ";".join(flags),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    images = sorted(path for path in args.images.iterdir() if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not images:
        raise ValueError(f"Fant ingen bilder direkte i {args.images}")

    args.report.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["file", "path", "status", "width", "height", "mean_gray", "std_gray", "blur", "content_std", "content_blur", "black_ratio", "white_ratio", "flags"]
    counts: dict[str, int] = {"total": 0, "flagged": 0}
    with args.report.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for number, image_path in enumerate(images, start=1):
            result = screen_image(image_path)
            writer.writerow(result)
            counts["total"] += 1
            flags = str(result["flags"])
            if flags:
                counts["flagged"] += 1
                for flag in flags.split(";"):
                    counts[flag] = counts.get(flag, 0) + 1
            if number % 250 == 0 or number == len(images):
                print(f"{number}/{len(images)} screened")

    print(" ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
