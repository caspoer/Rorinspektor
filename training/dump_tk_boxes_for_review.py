"""Dump every stikkledning (TK) box that survives the fp-tk-re-v1 freeze gate,
with full geometry and source path, for a manual visual review.

Mirrors the exact source-combination logic in simulate_freeze_gate.py
(first-source-wins, geometry gate, manifest positives) so the box list here
is identical to the 361-box inventory in FRYSEPORT_VERDIKT_20260821.md.
Unlike the simulator, this keeps every individual box (not just counts) plus
the resolved image path, so it can drive a rendering + review pass.

Nothing is written back to any source; this only reads and reports.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
MAX_BOX_SIDE = 0.90
MAX_BOX_AREA = 0.45


def box_passes_gate(cx, cy, w, h) -> bool:
    if not (0 < w <= MAX_BOX_SIDE and 0 < h <= MAX_BOX_SIDE):
        return False
    if w * h > MAX_BOX_AREA:
        return False
    return not (cx - w / 2 < 0 or cx + w / 2 > 1 or cy - h / 2 < 0 or cy + h / 2 > 1)


def group_for_stem(stem: str) -> str:
    return stem.split("_", 1)[0]


class Box:
    __slots__ = ("review_id", "group", "image_path", "cx", "cy", "w", "h", "origin", "stem")

    def __init__(self, review_id, group, image_path, cx, cy, w, h, origin, stem):
        self.review_id = review_id
        self.group = group
        self.image_path = image_path
        self.cx, self.cy, self.w, self.h = cx, cy, w, h
        self.origin = origin
        self.stem = stem


def read_yolo_source(root: Path, target_class_id: int) -> tuple[list[Box], set[str]]:
    labels, images = root / "labels", root / "images"
    if not labels.is_dir():
        raise SystemExit(f"Fant ingen labels/ under {root}")
    by_stem = {}
    for path in images.iterdir() if images.is_dir() else []:
        if path.suffix.lower() in IMAGE_SUFFIXES:
            by_stem.setdefault(path.stem, path)

    boxes: list[Box] = []
    all_stems: set[str] = set()
    box_index_per_stem: dict[str, int] = {}
    for label in sorted(labels.glob("*.txt")):
        all_stems.add(label.stem)
        image = by_stem.get(label.stem)
        if image is None:
            continue
        text = label.read_text(encoding="utf-8", errors="ignore").strip()
        for line in text.splitlines():
            parts = line.split()
            if not parts:
                continue
            if int(parts[0]) != target_class_id or len(parts) != 5:
                continue
            cx, cy, w, h = (float(v) for v in parts[1:])
            if not box_passes_gate(cx, cy, w, h):
                continue
            idx = box_index_per_stem.get(label.stem, 0) + 1
            box_index_per_stem[label.stem] = idx
            boxes.append(Box(
                review_id=f"{label.stem}#B{idx}",
                group=group_for_stem(label.stem),
                image_path=image,
                cx=cx, cy=cy, w=w, h=h,
                origin=root.name,
                stem=label.stem,
            ))
    return boxes, all_stems


def read_manifest(path: Path, class_name: str) -> list[Box]:
    data = json.loads(path.read_text(encoding="utf-8"))
    boxes: list[Box] = []
    for entry in data["items"]:
        decision = entry.get("decision")
        if decision not in {"TKx1", "TKx2", "REx1", "NEGATIVE"}:
            continue
        image = Path(entry["sourceImagePath"])
        idx = 0
        for ann in entry.get("annotations", []):
            if ann["className"] != class_name:
                continue
            idx += 1
            bbox = ann["bbox"]
            boxes.append(Box(
                review_id=f"{entry['reviewId']}#M{idx}",
                group=entry["inspectionGroup"].lstrip("#"),
                image_path=image,
                cx=bbox["cx"], cy=bbox["cy"], w=bbox["w"], h=bbox["h"],
                origin=path.name,
                stem=entry["reviewId"],
            ))
    return boxes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yolo-source", type=Path, action="append", default=[])
    ap.add_argument("--source-class-id", type=int, required=True)
    ap.add_argument("--class-name", required=True)
    ap.add_argument("--manifest", type=Path, action="append", default=[])
    ap.add_argument("--first-source-wins", action="store_true")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    all_boxes: list[Box] = []
    seen_stems: set[str] = set()
    for root in args.yolo_source:
        batch, stems = read_yolo_source(root, args.source_class_id)
        if args.first_source_wins:
            batch = [b for b in batch if b.stem not in seen_stems]
        seen_stems.update(stems)
        all_boxes += batch
    for path in args.manifest:
        all_boxes += read_manifest(path, args.class_name)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["review_id", "inspection_group", "source_path", "origin",
                          "cx", "cy", "w", "h", "area"])
        for b in sorted(all_boxes, key=lambda x: (x.group, x.review_id)):
            writer.writerow([b.review_id, b.group, str(b.image_path), b.origin,
                              f"{b.cx:.6f}", f"{b.cy:.6f}", f"{b.w:.6f}", f"{b.h:.6f}",
                              f"{b.w * b.h:.6f}"])

    groups = {b.group for b in all_boxes}
    print(f"{len(all_boxes)} bokser i {len(groups)} grupper skrevet til {args.out}")
    from collections import Counter
    by_origin = Counter(b.origin for b in all_boxes)
    for origin, n in by_origin.most_common():
        print(f"  {origin}: {n} bokser")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
