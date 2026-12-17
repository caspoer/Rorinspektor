"""Build local contact sheets and an empty operator decision form from a video intake.

The sheets are navigation aids. Decisions must be checked against the original
video, and blank rows are not negative examples or training labels.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", type=Path, required=True)
    args = parser.parse_args()
    intake = args.intake.resolve()
    with (intake / "video_manifest.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    if not rows:
        raise ValueError("No review frames found")
    sheets = intake / "sheets"
    if sheets.exists() and any(sheets.iterdir()):
        raise ValueError("Sheet folder is not empty")
    decision_file = intake / "operator_decisions_template.csv"
    if decision_file.exists():
        raise ValueError("Decision template already exists")
    sheets.mkdir()

    fields = ["group", "frame", "seconds", "relative_frame", "decision", "video_context_checked", "bbox_cx", "bbox_cy", "bbox_w", "bbox_h", "reviewer_note"]
    with decision_file.open("x", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "group": row["group"], "frame": row["frame"], "seconds": row["seconds"],
                "relative_frame": row["relative_frame"], "decision": "",
                "video_context_checked": "", "bbox_cx": "", "bbox_cy": "",
                "bbox_w": "", "bbox_h": "", "reviewer_note": "",
            })

    card_w, image_h, label_h, gap = 320, 240, 48, 12
    columns, rows_per_page = 3, 12
    page_w = columns * card_w + (columns + 1) * gap
    page_h = 4 * (image_h + label_h) + 5 * gap
    pages = 0
    for offset in range(0, len(rows), rows_per_page):
        pages += 1
        canvas = np.full((page_h, page_w, 3), 36, dtype=np.uint8)
        for slot, row in enumerate(rows[offset:offset + rows_per_page]):
            path = intake / row["relative_frame"]
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError(f"Missing or invalid frame: {path}")
            image = cv2.resize(image, (card_w, image_h), interpolation=cv2.INTER_AREA)
            y = gap + (slot // columns) * (image_h + label_h + gap)
            x = gap + (slot % columns) * (card_w + gap)
            canvas[y:y + image_h, x:x + card_w] = image
            label = f"{offset + slot + 1:03d}  {row['group']}  {row['seconds']}s"
            cv2.putText(canvas, label, (x + 5, y + image_h + 27), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (245, 245, 245), 1, cv2.LINE_AA)
        target = sheets / f"review_{pages:02d}.jpg"
        if not cv2.imwrite(str(target), canvas, [cv2.IMWRITE_JPEG_QUALITY, 88]):
            raise ValueError(f"Could not write {target}")
    print(f"{len(rows)} frames, {pages} sheets, decision template: {decision_file}")


if __name__ == "__main__":
    main()
