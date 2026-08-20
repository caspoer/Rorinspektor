"""Build a two-internal-class TK/RE dataset with a frozen group split.

The model learns TK and RE separately, while downstream evaluation may merge
both classes into the operational FP (fornyingspunkt) concept.  The exact
train/val/test group assignment supplied by the frozen manifest is preserved.  Uncertain images are
excluded, and only training images with TK targets are replicated.  The TK
replication factor is derived from the ratio of RE-positive to TK-positive
inspection groups, not from test performance.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
from collections import Counter, defaultdict
from pathlib import Path


SPLITS = ("train", "val", "test")
SOURCE_TO_INTERNAL = {3: (0, "TK"), 5: (1, "RE")}
INTERNAL_NAMES = ("TK", "RE")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_yolo(path: Path) -> list[tuple[int, list[float]]]:
    boxes: list[tuple[int, list[float]]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        fields = raw.split()
        if len(fields) != 5:
            raise ValueError(f"{path}:{line_number}: expected 5 fields")
        class_id = int(fields[0])
        coords = [float(value) for value in fields[1:]]
        if any(not 0.0 <= value <= 1.0 for value in coords):
            raise ValueError(f"{path}:{line_number}: coordinate outside [0, 1]")
        if coords[2] <= 0.0 or coords[3] <= 0.0:
            raise ValueError(f"{path}:{line_number}: non-positive width/height")
        boxes.append((class_id, coords))
    return boxes


def load_frozen_split(manifest: Path) -> tuple[dict[str, str], dict[str, str]]:
    image_split: dict[str, str] = {}
    group_split: dict[str, str] = {}
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            image = row["image"]
            group = row["group"]
            split = row["split"]
            if split not in SPLITS:
                raise ValueError(f"Invalid split {split!r} for {image}")
            if image in image_split:
                raise ValueError(f"Duplicate image in frozen manifest: {image}")
            previous = group_split.setdefault(group, split)
            if previous != split:
                raise RuntimeError(f"Frozen manifest leaks group {group}: {previous}/{split}")
            image_split[image] = split
    return image_split, group_split


def load_exclusions(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {row["image"]: row for row in csv.DictReader(handle)}


def build(
    source: Path,
    frozen_manifest: Path,
    exclusions_csv: Path,
    output: Path,
    max_tk_repeat: int,
) -> dict[str, object]:
    if max_tk_repeat < 1:
        raise ValueError("--max-tk-repeat must be at least 1")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output}")

    image_split, frozen_group_split = load_frozen_split(frozen_manifest)
    exclusions = load_exclusions(exclusions_csv)
    records: list[dict[str, object]] = []
    subtype_groups: dict[str, set[str]] = {name: set() for name in INTERNAL_NAMES}

    for image_name, split in sorted(image_split.items()):
        if image_name in exclusions:
            continue
        image = source / "images" / image_name
        label = source / "labels" / f"{Path(image_name).stem}.txt"
        if not image.is_file() or not label.is_file():
            raise FileNotFoundError(image if not image.is_file() else label)
        source_boxes = read_yolo(label)
        internal_boxes = [
            (SOURCE_TO_INTERNAL[class_id][0], SOURCE_TO_INTERNAL[class_id][1], coords)
            for class_id, coords in source_boxes
            if class_id in SOURCE_TO_INTERNAL
        ]
        group = Path(image_name).stem.split("_", 1)[0]
        if frozen_group_split.get(group) != split:
            raise RuntimeError(f"Group assignment mismatch for {image_name}")
        for _, subtype, _ in internal_boxes:
            if split == "train":
                subtype_groups[subtype].add(group)
        records.append(
            {
                "image": image,
                "label": label,
                "image_name": image_name,
                "split": split,
                "group": group,
                "source_boxes": source_boxes,
                "internal_boxes": internal_boxes,
            }
        )

    tk_groups = len(subtype_groups["TK"])
    re_groups = len(subtype_groups["RE"])
    if tk_groups == 0 or re_groups == 0:
        raise RuntimeError(f"Training requires TK and RE groups, got TK={tk_groups}, RE={re_groups}")
    group_ratio = math.ceil(re_groups / tk_groups)
    tk_repeat = min(max_tk_repeat, max(1, group_ratio))

    for split in SPLITS:
        (output / "images" / split).mkdir(parents=True, exist_ok=True)
        (output / "labels" / split).mkdir(parents=True, exist_ok=True)

    split_rows = Counter()
    split_unique_images = Counter()
    split_negative_rows = Counter()
    split_hard_negative_rows = Counter()
    split_groups: dict[str, set[str]] = {split: set() for split in SPLITS}
    split_subtypes: dict[str, Counter[str]] = {split: Counter() for split in SPLITS}
    manifest_rows: list[dict[str, object]] = []
    subtype_rows: list[dict[str, object]] = []

    for record in records:
        image: Path = record["image"]  # type: ignore[assignment]
        image_name = str(record["image_name"])
        split = str(record["split"])
        group = str(record["group"])
        source_boxes: list[tuple[int, list[float]]] = record["source_boxes"]  # type: ignore[assignment]
        internal_boxes: list[tuple[int, str, list[float]]] = record["internal_boxes"]  # type: ignore[assignment]
        has_tk = any(subtype == "TK" for _, subtype, _ in internal_boxes)
        repeat_count = tk_repeat if split == "train" and has_tk else 1

        split_unique_images[split] += 1
        split_groups[split].add(group)
        for repeat_index in range(repeat_count):
            is_replica = repeat_index > 0
            suffix = f"__tkgrp{repeat_index}" if is_replica else ""
            output_name = image.stem + suffix + image.suffix.lower()
            output_label_name = image.stem + suffix + ".txt"
            output_image = output / "images" / split / output_name
            output_label = output / "labels" / split / output_label_name
            shutil.copy2(image, output_image)
            output_label.write_text(
                "".join(
                    f"{internal_id} " + " ".join(f"{value:.6f}" for value in coords) + "\n"
                    for internal_id, _, coords in internal_boxes
                ),
                encoding="utf-8",
            )

            split_rows[split] += 1
            split_subtypes[split].update(subtype for _, subtype, _ in internal_boxes)
            if not internal_boxes:
                split_negative_rows[split] += 1
                if source_boxes:
                    split_hard_negative_rows[split] += 1
            manifest_rows.append(
                {
                    "image": output_name,
                    "original_image": image_name,
                    "group": group,
                    "split": split,
                    "internal_box_count": len(internal_boxes),
                    "subtypes": ";".join(subtype for _, subtype, _ in internal_boxes),
                    "is_replica": str(is_replica).lower(),
                    "repeat_index": repeat_index,
                }
            )
            for internal_id, subtype, coords in internal_boxes:
                subtype_rows.append(
                    {
                        "image": output_name,
                        "original_image": image_name,
                        "group": group,
                        "split": split,
                        "internal_class_id": internal_id,
                        "subtype": subtype,
                        "x_center": f"{coords[0]:.6f}",
                        "y_center": f"{coords[1]:.6f}",
                        "width": f"{coords[2]:.6f}",
                        "height": f"{coords[3]:.6f}",
                        "is_replica": str(is_replica).lower(),
                    }
                )

    overlap = (
        (split_groups["train"] & split_groups["val"])
        | (split_groups["train"] & split_groups["test"])
        | (split_groups["val"] & split_groups["test"])
    )
    if overlap:
        raise RuntimeError(f"Group leakage detected: {sorted(overlap)}")

    manifest_fields = [
        "image", "original_image", "group", "split", "internal_box_count",
        "subtypes", "is_replica", "repeat_index",
    ]
    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=manifest_fields)
        writer.writeheader()
        writer.writerows(manifest_rows)

    subtype_fields = [
        "image", "original_image", "group", "split", "internal_class_id", "subtype",
        "x_center", "y_center", "width", "height", "is_replica",
    ]
    with (output / "subtype_boxes.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=subtype_fields)
        writer.writeheader()
        writer.writerows(subtype_rows)

    with (output / "exclusions_applied.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["image", "source", "reason"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for image_name in sorted(set(image_split) & set(exclusions)):
            writer.writerow({field: exclusions[image_name].get(field, "") for field in fields})

    (output / "data.yaml").write_text(
        f"path: {output.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        "  0: TK\n"
        "  1: RE\n",
        encoding="utf-8",
    )

    stats: dict[str, object] = {
        "source": str(source),
        "output": str(output),
        "frozen_split_manifest": str(frozen_manifest),
        "frozen_split_manifest_sha256": sha256(frozen_manifest),
        "exclusions_csv": str(exclusions_csv),
        "exclusions_csv_sha256": sha256(exclusions_csv),
        "internal_class_mapping": {"0": "TK", "1": "RE"},
        "operational_aggregate": {"FP_Fornyingspunkt": ["TK", "RE"]},
        "source_class_mapping": {"3": "TK", "5": "RE"},
        "group_leakage": False,
        "balancing": {
            "method": "uniform TK-positive training-image replication; factor derived from train RE/TK positive-group ratio",
            "train_tk_positive_groups": tk_groups,
            "train_re_positive_groups": re_groups,
            "uncapped_group_ratio_ceiling": group_ratio,
            "max_tk_repeat": max_tk_repeat,
            "applied_tk_repeat": tk_repeat,
            "validation_or_test_used_for_balancing": False,
        },
        "excluded_images_in_frozen_manifest": len(set(image_split) & set(exclusions)),
        "splits": {
            split: {
                "unique_images": split_unique_images[split],
                "training_rows": split_rows[split],
                "groups": len(split_groups[split]),
                "subtype_boxes": dict(split_subtypes[split]),
                "negative_rows": split_negative_rows[split],
                "hard_negative_rows": split_hard_negative_rows[split],
            }
            for split in SPLITS
        },
        "protocol_note": (
            "The exact supplied group assignment is preserved. The locked comparison holdout has been manually reviewed and is not a pristine final test. "
            "No validation or test outcome was used to set the TK replication factor."
        ),
    }
    (output / "dataset_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--frozen-manifest", type=Path, required=True)
    parser.add_argument("--exclusions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-tk-repeat", type=int, default=8)
    args = parser.parse_args()
    stats = build(
        source=args.source.resolve(),
        frozen_manifest=args.frozen_manifest.resolve(),
        exclusions_csv=args.exclusions.resolve(),
        output=args.out.resolve(),
        max_tk_repeat=args.max_tk_repeat,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
