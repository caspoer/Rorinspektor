"""Render compact review sheets for dataset_audit.py findings."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np


def read_image(path: Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """Decode bytes so Norwegian characters in Windows paths work reliably."""
    try:
        encoded = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(encoded, flags)


def load_image(path: Path, width: int, height: int) -> np.ndarray:
    image = read_image(path)
    if image is None:
        raise ValueError(f"Kan ikke lese {path}")
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)


def caption(canvas: np.ndarray, lines: list[str]) -> None:
    y = 22
    for line in lines:
        cv2.putText(canvas, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 1, cv2.LINE_AA)
        y += 21


def save_sheets(tiles: list[np.ndarray], output: Path, prefix: str, columns: int = 3) -> list[str]:
    paths = []
    for number, start in enumerate(range(0, len(tiles), columns * 4), start=1):
        page = tiles[start:start + columns * 4]
        rows = math.ceil(len(page) / columns)
        pad = np.zeros((rows * 300, columns * 480, 3), dtype=np.uint8)
        for index, tile in enumerate(page):
            row, column = divmod(index, columns)
            pad[row * 300:(row + 1) * 300, column * 480:(column + 1) * 480] = tile
        path = output / f"{prefix}_{number:02d}.jpg"
        cv2.imwrite(str(path), pad, [cv2.IMWRITE_JPEG_QUALITY, 92])
        paths.append(str(path))
    return paths


def parse_boxes(path: Path, classes: list[str]) -> list[tuple[int, str, float, float, float, float]]:
    boxes: list[tuple[int, str, float, float, float, float]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        fields = raw.split()
        if len(fields) != 5:
            continue
        try:
            class_id = int(fields[0])
            cx, cy, box_width, box_height = (float(value) for value in fields[1:])
        except ValueError:
            continue
        class_name = classes[class_id] if 0 <= class_id < len(classes) else "unknown"
        boxes.append((class_id, class_name, cx, cy, box_width, box_height))
    return boxes


def labelled_tile(source: Path, image_name: str, classes: list[str]) -> np.ndarray | None:
    image = read_image(source / "images" / image_name)
    if image is None:
        return None
    height, width = image.shape[:2]
    palette = ((0, 215, 255), (255, 120, 0), (0, 220, 0), (220, 0, 220), (0, 80, 255))
    labels = []
    for class_id, class_name, cx, cy, box_width, box_height in parse_boxes(source / "labels" / f"{Path(image_name).stem}.txt", classes):
        x1, y1 = int((cx - box_width / 2) * width), int((cy - box_height / 2) * height)
        x2, y2 = int((cx + box_width / 2) * width), int((cy + box_height / 2) * height)
        colour = palette[class_id % len(palette)]
        cv2.rectangle(image, (x1, y1), (x2, y2), colour, max(2, round(min(width, height) / 220)))
        cv2.putText(image, class_name, (max(0, x1), max(18, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 2, cv2.LINE_AA)
        labels.append(class_name)
    tile = cv2.resize(image, (480, 270), interpolation=cv2.INTER_AREA)
    tile = cv2.copyMakeBorder(tile, 0, 30, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    overlay = tile.copy()
    cv2.rectangle(overlay, (0, 0), (480, 50), (0, 0, 0), -1)
    tile = cv2.addWeighted(overlay, 0.65, tile, 0.35, 0)
    caption(tile, [image_name[:92], "bokser: " + ", ".join(sorted(set(labels)))])
    return tile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--class-samples", type=int, default=0, help="Antall rene, gruppevarierte eksempler per klasse (0 = hopp over)")
    args = parser.parse_args()
    source, audit, output = args.source.resolve(), args.audit.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)

    flagged: dict[str, list[dict[str, str]]] = defaultdict(list)
    with (audit / "audit_box_flags.csv").open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            flagged[row["image"]].append(row)
    bad_tiles = []
    for image_name, rows in sorted(flagged.items()):
        image_path = source / "images" / image_name
        image = read_image(image_path)
        if image is None:
            continue
        height, width = image.shape[:2]
        for row in rows:
            cx, cy, box_width, box_height = (float(row[key]) for key in ("cx", "cy", "width", "height"))
            x1, y1 = int((cx - box_width / 2) * width), int((cy - box_height / 2) * height)
            x2, y2 = int((cx + box_width / 2) * width), int((cy + box_height / 2) * height)
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 0, 255), max(2, round(min(width, height) / 200)))
        tile = cv2.resize(image, (480, 270), interpolation=cv2.INTER_AREA)
        tile = cv2.copyMakeBorder(tile, 0, 30, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        overlay = tile.copy()
        cv2.rectangle(overlay, (0, 0), (480, 70), (0, 0, 0), -1)
        tile = cv2.addWeighted(overlay, 0.65, tile, 0.35, 0)
        caption(tile, [image_name, "; ".join(sorted({row['class_name'] + ': ' + row['reason'] for row in rows}))[:96]])
        bad_tiles.append(tile)

    clusters = json.loads((audit / "duplicate_clusters.json").read_text(encoding="utf-8"))
    duplicate_tiles = []
    for cluster in clusters:
        members = cluster["members"]
        tile = np.zeros((300, 480, 3), dtype=np.uint8)
        member_width = max(1, 480 // len(members))
        for index, image_name in enumerate(members):
            image = load_image(source / "images" / image_name, member_width, 240)
            tile[60:300, index * member_width:(index + 1) * member_width] = image
            colour = (0, 255, 0) if image_name == cluster["canonical"] else (0, 0, 255)
            cv2.rectangle(tile, (index * member_width, 60), ((index + 1) * member_width - 1, 299), colour, 3)
        caption(tile, [f"{cluster['id']}  referanse: {cluster['canonical']}", "gronn = referanse; rod = kandidat for manuell duplikatkontroll"])
        duplicate_tiles.append(tile)

    class_sample_sheets: dict[str, list[str]] = {}
    if args.class_samples:
        classes = json.loads((source / "project.json").read_text(encoding="utf-8"))["classes"]
        eligible_groups: dict[str, list[str]] = defaultdict(list)
        with (audit / "audit_images.csv").open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["existing_exclusion"] == "true" or row["geometric_flag"] == "true":
                    continue
                eligible_groups[row["group"]].append(row["image"])
        samples_by_class: dict[str, list[str]] = defaultdict(list)
        # One image per group first prevents three adjacent extraction frames
        # from dominating a semantic class review.
        for group, names in sorted(eligible_groups.items()):
            seen_classes: set[str] = set()
            for image_name in sorted(names):
                present = {box[1] for box in parse_boxes(source / "labels" / f"{Path(image_name).stem}.txt", classes)}
                for class_name in sorted(present - seen_classes):
                    if len(samples_by_class[class_name]) < args.class_samples:
                        samples_by_class[class_name].append(image_name)
                seen_classes.update(present)
        for class_name, image_names in sorted(samples_by_class.items()):
            tiles = [tile for image_name in image_names if (tile := labelled_tile(source, image_name, classes)) is not None]
            safe_name = "".join(character.lower() if character.isalnum() else "_" for character in class_name).strip("_")
            class_sample_sheets[class_name] = save_sheets(tiles, output, f"class_{safe_name}_review") if tiles else []

    rendered = {
        "box_flag_sheets": save_sheets(bad_tiles, output, "bad_box_review") if bad_tiles else [],
        "duplicate_sheets": save_sheets(duplicate_tiles, output, "duplicate_review") if duplicate_tiles else [],
        "class_sample_sheets": class_sample_sheets,
    }
    (output / "render_summary.json").write_text(json.dumps(rendered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rendered, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
