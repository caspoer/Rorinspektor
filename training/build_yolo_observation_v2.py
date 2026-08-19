"""Add user-reviewed normal images to the one-class YOLO observation dataset.

Both inputs are read-only.  The output is a new, complete dataset with one
class (``observasjon``).  Reviewed normal images receive empty YOLO label files
and are kept in the same group-based train/val/test split policy as positives.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLIT_SEED = "rorinspektor-observasjon-v1"


def group_for_stem(stem: str) -> str:
    return stem.split("_", 1)[0]


def split_for_group(group: str) -> str:
    bucket = int(hashlib.sha256(f"{SPLIT_SEED}:{group}".encode()).hexdigest()[:8], 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "val"
    return "test"


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_images(root: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for image in root.rglob("*"):
        if not image.is_file() or image.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        key = image.stem.lower()
        if key in found:
            raise ValueError(f"To bilder har samme filstamme: {found[key]} og {image}")
        found[key] = image
    return found


def copy_with_label(source_image: Path, source_label: Path | None, destination: Path, split: str) -> None:
    shutil.copy2(source_image, destination / "images" / split / source_image.name)
    target_label = destination / "labels" / split / f"{source_image.stem}.txt"
    if source_label is None:
        target_label.write_text("", encoding="utf-8")
    else:
        shutil.copy2(source_label, target_label)


def build(positive_dataset: Path, reviewed_normals: Path, output: Path) -> dict[str, object]:
    positive_dataset = positive_dataset.resolve()
    reviewed_normals = reviewed_normals.resolve()
    output = output.resolve()
    if output.exists():
        if any(output.iterdir()):
            raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")
        output.rmdir()
    if not reviewed_normals.is_dir():
        raise ValueError(f"Mangler mappen med godkjente normalbilder: {reviewed_normals}")

    manifest_path = positive_dataset / "manifest.csv"
    if not manifest_path.is_file():
        raise ValueError(f"Mangler positiv-manifest: {manifest_path}")
    positives = list(csv.DictReader(manifest_path.open(encoding="utf-8", newline="")))
    if not positives:
        raise ValueError("Positiv-datasettet er tomt")

    positive_records: list[tuple[dict[str, str], Path, Path]] = []
    positive_stems: set[str] = set()
    positive_hashes: dict[str, str] = {}
    for row in positives:
        image = positive_dataset / "images" / row["split"] / row["image"]
        label = positive_dataset / "labels" / row["split"] / f"{Path(row['image']).stem}.txt"
        if not image.is_file() or not label.is_file():
            raise ValueError(f"Mangler positivt bilde eller label for {row['image']}")
        stem = image.stem.lower()
        if stem in positive_stems:
            raise ValueError(f"Samme positive filstamme forekommer flere ganger: {image.name}")
        positive_stems.add(stem)
        positive_hashes[file_hash(image)] = image.name
        positive_records.append((row, image, label))

    normal_images = find_images(reviewed_normals)
    if not normal_images:
        raise ValueError("Fant ingen bildefiler i normalbildemappen")
    normal_records: list[tuple[Path, str, str]] = []
    seen_normal_hashes: dict[str, str] = {}
    for stem, image in normal_images.items():
        if stem in positive_stems:
            raise ValueError(f"Normalbilde har samme filnavn som positivt bilde: {image.name}")
        content_hash = file_hash(image)
        if content_hash in positive_hashes:
            raise ValueError(
                f"Normalbilde er byte-identisk med positiv observasjon: {image.name} / {positive_hashes[content_hash]}"
            )
        if content_hash in seen_normal_hashes:
            raise ValueError(f"To normalbilder er byte-identiske: {image.name} / {seen_normal_hashes[content_hash]}")
        seen_normal_hashes[content_hash] = image.name
        group = group_for_stem(image.stem)
        normal_records.append((image, group, split_for_group(group)))

    output.mkdir(parents=True)
    for split in ("train", "val", "test"):
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)

    rows: list[dict[str, str | int]] = []
    split_images: Counter[str] = Counter()
    split_positive: Counter[str] = Counter()
    split_negative: Counter[str] = Counter()
    split_boxes: Counter[str] = Counter()
    for source_row, image, label in positive_records:
        split = source_row["split"]
        copy_with_label(image, label, output, split)
        box_count = sum(1 for line in label.read_text(encoding="utf-8").splitlines() if line.strip())
        split_images[split] += 1
        split_positive[split] += 1
        split_boxes[split] += box_count
        rows.append(
            {
                "image": image.name,
                "source_image": source_row["source_image"],
                "group": source_row["group"],
                "split": split,
                "kind": "positive",
                "box_count": box_count,
                "source_classes": source_row["source_classes"],
            }
        )
    for image, group, split in normal_records:
        copy_with_label(image, None, output, split)
        split_images[split] += 1
        split_negative[split] += 1
        rows.append(
            {
                "image": image.name,
                "source_image": str(image),
                "group": group,
                "split": split,
                "kind": "reviewed_negative",
                "box_count": 0,
                "source_classes": "",
            }
        )

    with (output / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["image", "source_image", "group", "split", "kind", "box_count", "source_classes"],
        )
        writer.writeheader()
        writer.writerows(rows)
    (output / "data.yaml").write_text(
        "# One-class detector: manually annotated observations plus user-reviewed normal pipes.\n"
        f"path: {output.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames:\n  0: observasjon\n",
        encoding="utf-8",
        newline="\n",
    )
    (output / "README.md").write_text(
        "# YOLO rørobservasjon v2\n\n"
        "Énklasse-datasett med manuelt annoterte observasjoner og bruker-godkjente normale rørbilder. "
        "Kildemappene er ikke endret. Hold gruppe-splitten fast ved all videre trening og evaluering.\n",
        encoding="utf-8",
        newline="\n",
    )
    stats: dict[str, object] = {
        "positive_dataset": str(positive_dataset),
        "reviewed_normals": str(reviewed_normals),
        "output": str(output),
        "total_images": sum(split_images.values()),
        "positive_images": sum(split_positive.values()),
        "reviewed_negative_images": sum(split_negative.values()),
        "boxes": sum(split_boxes.values()),
        "splits": {
            split: {
                "images": split_images[split],
                "positive_images": split_positive[split],
                "reviewed_negative_images": split_negative[split],
                "boxes": split_boxes[split],
            }
            for split in ("train", "val", "test")
        },
    }
    (output / "dataset_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--positive-dataset", type=Path, required=True)
    parser.add_argument("--reviewed-normals", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        stats = build(args.positive_dataset, args.reviewed_normals, args.out)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
