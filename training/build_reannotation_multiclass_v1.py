"""Build a leakage-resistant multiclass YOLO dataset from the reviewed project."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path


SOURCE_CLASS_NAMES = [
    "object", "false_positive", "KM", "TK", "RB", "RE", "Hindring",
    "Rust_Korrosjon", "STKLU", "VN", "Forskjovet_skjot", "BMF", "ME",
]
# STKLU (source id 8) has no reviewed examples in this batch and is omitted
# instead of creating an output head that can never receive a positive target.
USED_SOURCE_IDS = [2, 3, 4, 5, 6, 7, 9, 10, 11, 12]
SOURCE_TO_TRAIN = {source_id: index for index, source_id in enumerate(USED_SOURCE_IDS)}
TRAIN_CLASS_NAMES = [SOURCE_CLASS_NAMES[source_id] for source_id in USED_SOURCE_IDS]
TARGET = {"train": 0.70, "val": 0.15, "test": 0.15}
SPLITS = tuple(TARGET)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def load_fixed_group_splits(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    fixed: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row_number, row in enumerate(csv.DictReader(handle), start=2):
            group = row.get("group", "").strip()
            split = row.get("split", "").strip()
            if not group:
                raise ValueError(f"{path}:{row_number}: missing group")
            if split not in SPLITS:
                raise ValueError(f"{path}:{row_number}: invalid split {split!r}")
            if group in fixed:
                raise ValueError(f"{path}:{row_number}: duplicate group {group}")
            fixed[group] = split
    return fixed


def read_boxes(path: Path) -> list[tuple[int, list[float]]]:
    rows = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        parts = raw.split()
        if len(parts) != 5:
            raise ValueError(f"{path}:{line_number}: expected 5 fields")
        source_id = int(parts[0])
        if source_id not in SOURCE_TO_TRAIN:
            raise ValueError(f"{path}:{line_number}: source class {source_id} is not trainable")
        coords = [float(value) for value in parts[1:]]
        rows.append((source_id, coords))
    return rows


def choose_assignment(
    groups: dict[str, dict[str, object]],
    trials: int,
    seed: int,
    fixed_group_splits: dict[str, str] | None = None,
) -> dict[str, str]:
    names = sorted(groups)
    fixed_group_splits = fixed_group_splits or {}
    unknown = sorted(set(fixed_group_splits) - set(names))
    if unknown:
        raise ValueError(f"Fixed split contains unknown or fully excluded groups: {unknown}")
    class_group_support = Counter()
    total_boxes = Counter()
    for group in groups.values():
        counts: Counter[int] = group["classes"]  # type: ignore[assignment]
        class_group_support.update(counts.keys())
        total_boxes.update(counts)

    rng = random.Random(seed)
    best_score = float("inf")
    best: dict[str, str] | None = None
    total_images = sum(int(groups[name]["images_count"]) for name in names)
    total_negatives = sum(int(groups[name]["negative_count"]) for name in names)

    for _ in range(trials):
        assignment = {}
        image_counts = Counter()
        box_counts = {split: Counter() for split in SPLITS}
        negative_counts = Counter()
        group_counts = Counter()
        for name in names:
            split = fixed_group_splits.get(name)
            if split is None:
                draw = rng.random()
                split = "train" if draw < 0.70 else ("val" if draw < 0.85 else "test")
            assignment[name] = split
            group_counts[split] += 1
            image_counts[split] += int(groups[name]["images_count"])
            negative_counts[split] += int(groups[name]["negative_count"])
            box_counts[split].update(groups[name]["classes"])  # type: ignore[arg-type]

        if any(group_counts[split] == 0 for split in SPLITS):
            continue

        score = 2000.0 * sum(
            ((image_counts[split] / total_images) - TARGET[split]) ** 2 for split in SPLITS
        )
        if total_negatives:
            score += 2000.0 * sum(
                ((negative_counts[split] / total_negatives) - TARGET[split]) ** 2 for split in SPLITS
            )
        for class_id, support in class_group_support.items():
            if box_counts["train"][class_id] == 0:
                score += 1_000_000
            if support >= 3:
                if box_counts["val"][class_id] == 0:
                    score += 25_000
                if box_counts["test"][class_id] == 0:
                    score += 25_000
            elif support == 2 and box_counts["val"][class_id] + box_counts["test"][class_id] == 0:
                score += 8_000

            total = total_boxes[class_id]
            if total >= 8:
                score += 80.0 * sum(
                    ((box_counts[split][class_id] / total) - TARGET[split]) ** 2 for split in SPLITS
                )

        if score < best_score:
            best_score = score
            best = assignment

    if best is None:
        raise RuntimeError("Could not create a split assignment")
    return best


def build(
    source: Path,
    exclusions_csv: Path,
    output: Path,
    trials: int,
    seed: int,
    fixed_group_splits_csv: Path | None = None,
) -> dict[str, object]:
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)

    with exclusions_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        excluded = {row["image"] for row in csv.DictReader(handle)}

    records = []
    groups: dict[str, dict[str, object]] = {}
    for image in sorted((source / "images").glob("*.jpg")):
        if image.name in excluded:
            continue
        label = source / "labels" / f"{image.stem}.txt"
        if not label.is_file():
            raise FileNotFoundError(label)
        boxes = read_boxes(label)
        group_name = image.stem.split("_", 1)[0]
        group = groups.setdefault(group_name, {"images_count": 0, "negative_count": 0, "classes": Counter()})
        group["images_count"] = int(group["images_count"]) + 1
        if not boxes:
            group["negative_count"] = int(group["negative_count"]) + 1
        counts: Counter[int] = group["classes"]  # type: ignore[assignment]
        counts.update(source_id for source_id, _ in boxes)
        records.append((image, label, boxes, group_name))

    fixed_group_splits = load_fixed_group_splits(fixed_group_splits_csv)
    assignment = choose_assignment(
        groups,
        trials=trials,
        seed=seed,
        fixed_group_splits=fixed_group_splits,
    )
    mismatches = {
        group: (split, assignment.get(group))
        for group, split in fixed_group_splits.items()
        if assignment.get(group) != split
    }
    if mismatches:
        raise RuntimeError(f"Fixed group split mismatch: {mismatches}")
    rows = []
    split_images = Counter()
    split_boxes = Counter()
    split_classes = {split: Counter() for split in SPLITS}
    split_groups = {split: set() for split in SPLITS}
    negative_images = Counter()

    for image, label, boxes, group_name in records:
        split = assignment[group_name]
        shutil.copy2(image, output / "images" / split / image.name)
        remapped = [
            f"{SOURCE_TO_TRAIN[source_id]} " + " ".join(f"{value:.6f}" for value in coords) + "\n"
            for source_id, coords in boxes
        ]
        (output / "labels" / split / label.name).write_text("".join(remapped), encoding="utf-8")
        split_images[split] += 1
        split_boxes[split] += len(boxes)
        split_classes[split].update(SOURCE_TO_TRAIN[source_id] for source_id, _ in boxes)
        split_groups[split].add(group_name)
        if not boxes:
            negative_images[split] += 1
        rows.append(
            {
                "image": image.name,
                "group": group_name,
                "split": split,
                "box_count": len(boxes),
                "classes": ";".join(TRAIN_CLASS_NAMES[SOURCE_TO_TRAIN[source_id]] for source_id, _ in boxes),
            }
        )

    overlap = (
        (split_groups["train"] & split_groups["val"])
        | (split_groups["train"] & split_groups["test"])
        | (split_groups["val"] & split_groups["test"])
    )
    if overlap:
        raise RuntimeError(f"Group leakage detected: {sorted(overlap)}")
    if any(not split_classes["train"][class_id] for class_id in range(len(TRAIN_CLASS_NAMES)) if any(split_classes[s][class_id] for s in SPLITS)):
        raise RuntimeError("At least one observed class is absent from train")

    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "group", "split", "box_count", "classes"])
        writer.writeheader()
        writer.writerows(rows)

    names_yaml = "\n".join(f"  {index}: {name}" for index, name in enumerate(TRAIN_CLASS_NAMES))
    (output / "data.yaml").write_text(
        f"path: {output.as_posix()}\n"
        "train: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n{names_yaml}\n",
        encoding="utf-8",
    )
    stats = {
        "source": str(source),
        "output": str(output),
        "seed": seed,
        "search_trials": trials,
        "fixed_group_splits_csv": None if fixed_group_splits_csv is None else str(fixed_group_splits_csv),
        "fixed_group_splits_sha256": None if fixed_group_splits_csv is None else sha256(fixed_group_splits_csv),
        "fixed_group_splits": dict(sorted(fixed_group_splits.items())),
        "excluded_images": len(excluded),
        "group_leakage": False,
        "class_mapping": {str(SOURCE_TO_TRAIN[source_id]): SOURCE_CLASS_NAMES[source_id] for source_id in USED_SOURCE_IDS},
        "splits": {
            split: {
                "images": split_images[split],
                "groups": len(split_groups[split]),
                "negative_images": negative_images[split],
                "boxes": split_boxes[split],
                "class_boxes": {
                    TRAIN_CLASS_NAMES[class_id]: split_classes[split][class_id]
                    for class_id in range(len(TRAIN_CLASS_NAMES))
                },
            }
            for split in SPLITS
        },
    }
    (output / "dataset_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--exclusions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=50000)
    parser.add_argument("--seed", type=int, default=20260819)
    parser.add_argument(
        "--fixed-group-splits",
        type=Path,
        help="Optional CSV with group and split columns that must be preserved exactly.",
    )
    args = parser.parse_args()
    stats = build(
        args.source.resolve(),
        args.exclusions.resolve(),
        args.out.resolve(),
        args.trials,
        args.seed,
        None if args.fixed_group_splits is None else args.fixed_group_splits.resolve(),
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
