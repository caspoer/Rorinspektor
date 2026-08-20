"""Build a derived one-class FP (fornyingspunkt) YOLO dataset.

TK and RE boxes are remapped to class 0. All other annotated images remain in
the dataset with empty labels and therefore act as hard negatives. The source
dataset and its original multiclass labels are never modified.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import Counter
from pathlib import Path


SPLITS = ("train", "val", "test")
FP_SUBTYPES = ("TK", "RE")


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
            raise ValueError(f"{path}:{line_number}: non-positive box size")
        boxes.append((class_id, coords))
    return boxes


def build(source: Path, output: Path, tk_repeat: int) -> dict[str, object]:
    if tk_repeat < 1:
        raise ValueError("--tk-repeat must be at least 1")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output}")

    stats_path = source / "dataset_stats.json"
    source_stats = json.loads(stats_path.read_text(encoding="utf-8"))
    class_mapping = {int(key): value for key, value in source_stats["class_mapping"].items()}
    reverse_mapping = {value: key for key, value in class_mapping.items()}
    missing = [name for name in FP_SUBTYPES if name not in reverse_mapping]
    if missing:
        raise ValueError(f"Missing source classes: {missing}")
    subtype_by_id = {reverse_mapping[name]: name for name in FP_SUBTYPES}

    source_manifest = {
        row["image"]: row
        for row in csv.DictReader((source / "manifest.csv").open("r", encoding="utf-8-sig", newline=""))
    }

    for split in SPLITS:
        (output / "images" / split).mkdir(parents=True, exist_ok=True)
        (output / "labels" / split).mkdir(parents=True, exist_ok=True)

    split_images = Counter()
    split_unique_images = Counter()
    split_fp_boxes = Counter()
    split_negative_images = Counter()
    split_hard_negative_images = Counter()
    split_groups: dict[str, set[str]] = {split: set() for split in SPLITS}
    split_subtypes: dict[str, Counter[str]] = {split: Counter() for split in SPLITS}
    manifest_rows: list[dict[str, object]] = []
    subtype_rows: list[dict[str, object]] = []

    for split in SPLITS:
        for image in sorted((source / "images" / split).glob("*.jpg")):
            label = source / "labels" / split / f"{image.stem}.txt"
            if not label.is_file():
                raise FileNotFoundError(label)
            if image.name not in source_manifest:
                raise KeyError(f"Image missing from source manifest: {image.name}")

            original_boxes = read_yolo(label)
            fp_boxes = [(subtype_by_id[class_id], coords) for class_id, coords in original_boxes if class_id in subtype_by_id]
            group = source_manifest[image.name]["group"]
            split_groups[split].add(group)

            repeat_count = tk_repeat if split == "train" and any(name == "TK" for name, _ in fp_boxes) else 1
            for repeat_index in range(repeat_count):
                is_replica = repeat_index > 0
                suffix = f"__tkrep{repeat_index}" if is_replica else ""
                output_stem = image.stem + suffix
                output_image = output / "images" / split / f"{output_stem}{image.suffix.lower()}"
                output_label = output / "labels" / split / f"{output_stem}.txt"
                shutil.copy2(image, output_image)
                output_label.write_text(
                    "".join(
                        "0 " + " ".join(f"{value:.6f}" for value in coords) + "\n"
                        for _, coords in fp_boxes
                    ),
                    encoding="utf-8",
                )

                split_images[split] += 1
                split_fp_boxes[split] += len(fp_boxes)
                split_subtypes[split].update(name for name, _ in fp_boxes)
                if not fp_boxes:
                    split_negative_images[split] += 1
                    if original_boxes:
                        split_hard_negative_images[split] += 1

                manifest_rows.append(
                    {
                        "image": output_image.name,
                        "original_image": image.name,
                        "group": group,
                        "split": split,
                        "fp_box_count": len(fp_boxes),
                        "subtypes": ";".join(name for name, _ in fp_boxes),
                        "is_replica": str(is_replica).lower(),
                    }
                )
                for subtype, coords in fp_boxes:
                    subtype_rows.append(
                        {
                            "image": output_image.name,
                            "original_image": image.name,
                            "group": group,
                            "split": split,
                            "subtype": subtype,
                            "x_center": f"{coords[0]:.6f}",
                            "y_center": f"{coords[1]:.6f}",
                            "width": f"{coords[2]:.6f}",
                            "height": f"{coords[3]:.6f}",
                            "is_replica": str(is_replica).lower(),
                        }
                    )

            split_unique_images[split] += 1

    overlap = (
        (split_groups["train"] & split_groups["val"])
        | (split_groups["train"] & split_groups["test"])
        | (split_groups["val"] & split_groups["test"])
    )
    if overlap:
        raise RuntimeError(f"Group leakage detected: {sorted(overlap)}")

    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["image", "original_image", "group", "split", "fp_box_count", "subtypes", "is_replica"],
        )
        writer.writeheader()
        writer.writerows(manifest_rows)

    with (output / "subtype_boxes.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "image", "original_image", "group", "split", "subtype",
                "x_center", "y_center", "width", "height", "is_replica",
            ],
        )
        writer.writeheader()
        writer.writerows(subtype_rows)

    (output / "data.yaml").write_text(
        f"path: {output.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        "  0: FP_Fornyingspunkt\n",
        encoding="utf-8",
    )

    stats: dict[str, object] = {
        "source": str(source),
        "output": str(output),
        "derived_class": "FP_Fornyingspunkt",
        "source_subtypes": list(FP_SUBTYPES),
        "tk_train_repeat": tk_repeat,
        "source_labels_modified": False,
        "group_leakage": False,
        "protocol_note": (
            "Split is preserved from multiclass v3. The test split was exposed by the prior multiclass experiment "
            "and is a comparison holdout, not a pristine final test for FP model development."
        ),
        "splits": {
            split: {
                "unique_images": split_unique_images[split],
                "training_rows": split_images[split],
                "groups": len(split_groups[split]),
                "fp_boxes": split_fp_boxes[split],
                "subtype_boxes": dict(split_subtypes[split]),
                "negative_images": split_negative_images[split],
                "hard_negative_images": split_hard_negative_images[split],
            }
            for split in SPLITS
        },
    }
    (output / "dataset_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--tk-repeat", type=int, default=4,
        help="Total appearances of each TK-positive training image; validation and test are never repeated.",
    )
    args = parser.parse_args()
    stats = build(args.source.resolve(), args.out.resolve(), args.tk_repeat)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

