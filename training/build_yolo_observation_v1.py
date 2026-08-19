"""Build a safe one-class YOLO dataset from an annotated YOLO Trainer project.

The source project is treated as read-only.  Only images that already have one
or more manually saved bounding boxes are copied.  Every source class is
remapped to class 0 (``observasjon``), while the source class names remain in
``manifest.csv`` for a later multi-class project.

Unlabelled source images are deliberately *not* added as negatives: an absent
label can mean either "reviewed normal" or simply "not annotated yet".  They
are listed in ``unreviewed_negative_candidates.csv`` for manual review.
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
    """Keep images with the same leading inspection identifier together."""
    return stem.split("_", 1)[0]


def split_for_group(group: str) -> str:
    # Stable across runs and independent of directory ordering.
    bucket = int(hashlib.sha256(f"{SPLIT_SEED}:{group}".encode()).hexdigest()[:8], 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "val"
    return "test"


def read_project_classes(source: Path) -> list[str]:
    project_file = source / "project.json"
    if not project_file.is_file():
        raise ValueError(f"Mangler {project_file}")
    project = json.loads(project_file.read_text(encoding="utf-8"))
    classes = project.get("classes")
    if not isinstance(classes, list) or not all(isinstance(name, str) for name in classes):
        raise ValueError("project.json inneholder ikke en gyldig klasse-liste")
    return classes


def read_yolo_labels(label_file: Path, class_count: int) -> list[tuple[int, list[float]]]:
    rows: list[tuple[int, list[float]]] = []
    for line_number, raw_line in enumerate(label_file.read_text(encoding="utf-8").splitlines(), start=1):
        fields = raw_line.split()
        if not fields:
            continue
        if len(fields) != 5:
            raise ValueError(f"{label_file}:{line_number}: forventet 5 YOLO-felt, fikk {len(fields)}")
        try:
            class_id = int(fields[0])
            coords = [float(value) for value in fields[1:]]
        except ValueError as exc:
            raise ValueError(f"{label_file}:{line_number}: ugyldig YOLO-verdi") from exc
        if not 0 <= class_id < class_count:
            raise ValueError(f"{label_file}:{line_number}: ukjent klasse-id {class_id}")
        x_center, y_center, width, height = coords
        if not (0 <= x_center <= 1 and 0 <= y_center <= 1 and 0 < width <= 1 and 0 < height <= 1):
            raise ValueError(f"{label_file}:{line_number}: koordinater er utenfor YOLO-området")
        rows.append((class_id, coords))
    if not rows:
        raise ValueError(f"{label_file}: tom label-fil er ikke en positiv annotasjon")
    return rows


def files_are_identical(first: Path, second: Path) -> bool:
    if first.stat().st_size != second.stat().st_size:
        return False
    first_hash = hashlib.sha256()
    second_hash = hashlib.sha256()
    with first.open("rb") as first_handle, second.open("rb") as second_handle:
        while True:
            first_chunk = first_handle.read(1024 * 1024)
            second_chunk = second_handle.read(1024 * 1024)
            if first_chunk != second_chunk:
                return False
            if not first_chunk:
                return True
            first_hash.update(first_chunk)
            second_hash.update(second_chunk)


def source_images(images_dir: Path, *, recursive: bool = False) -> dict[str, Path]:
    images: dict[str, Path] = {}
    iterator = images_dir.rglob("*") if recursive else images_dir.iterdir()
    for image in iterator:
        if not image.is_file() or image.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        key = image.stem.lower()
        if key in images:
            if files_are_identical(images[key], image):
                continue
            raise ValueError(f"To ulike bildefiler har samme filstamme: {images[key]} og {image}")
        images[key] = image
    return images


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def build(source: Path, output: Path) -> dict[str, object]:
    source = source.resolve()
    output = output.resolve()
    if output.exists():
        if any(output.iterdir()):
            raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")
        output.rmdir()

    classes = read_project_classes(source)
    images_dir = source / "images"
    labels_dir = source / "labels"
    if not images_dir.is_dir() or not labels_dir.is_dir():
        raise ValueError("Kildeprosjektet må ha images/ og labels/-mapper")

    # The Trainer keeps a second, internal image tree.  A small number of
    # labels refer to files that were removed from the top-level images/
    # selection but are still available in this read-only internal copy.
    images = source_images(images_dir)
    internal_images_dir = source / "YOLO_Trainer_Project" / "images"
    internal_images = (
        source_images(internal_images_dir, recursive=True)
        if internal_images_dir.is_dir()
        else {}
    )
    label_files = sorted(labels_dir.glob("*.txt"))
    if not label_files:
        raise ValueError("Fant ingen YOLO-label-filer i kilden")

    output.mkdir(parents=True)
    for split in ("train", "val", "test"):
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)

    manifest_rows: list[dict[str, object]] = []
    class_boxes: Counter[str] = Counter()
    split_images: Counter[str] = Counter()
    split_boxes: Counter[str] = Counter()
    positive_stems: set[str] = set()

    for label_file in label_files:
        image = images.get(label_file.stem.lower()) or internal_images.get(label_file.stem.lower())
        if image is None:
            raise ValueError(f"Mangler bilde for label-fil: {label_file.name}")
        rows = read_yolo_labels(label_file, len(classes))
        group = group_for_stem(image.stem)
        split = split_for_group(group)
        source_classes = [classes[class_id] for class_id, _ in rows]
        destination_image = output / "images" / split / image.name
        destination_label = output / "labels" / split / f"{image.stem}.txt"
        shutil.copy2(image, destination_image)
        write_text(
            destination_label,
            "".join(
                "0 " + " ".join(f"{value:.8f}" for value in coords) + "\n"
                for _, coords in rows
            ),
        )
        split_images[split] += 1
        split_boxes[split] += len(rows)
        class_boxes.update(source_classes)
        positive_stems.add(image.stem.lower())
        manifest_rows.append(
            {
                "image": image.name,
                "source_image": str(image),
                "group": group,
                "split": split,
                "box_count": len(rows),
                "source_classes": ";".join(source_classes),
            }
        )

    with (output / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["image", "source_image", "group", "split", "box_count", "source_classes"],
        )
        writer.writeheader()
        writer.writerows(manifest_rows)

    candidates = [image for stem, image in images.items() if stem not in positive_stems]
    with (output / "unreviewed_negative_candidates.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "source_image", "group", "status"])
        writer.writeheader()
        for image in sorted(candidates):
            writer.writerow(
                {
                    "image": image.name,
                    "source_image": str(image),
                    "group": group_for_stem(image.stem),
                    "status": "UNREVIEWED_DO_NOT_TRAIN_AS_NEGATIVE",
                }
            )

    write_text(
        output / "data.yaml",
        "# One-class rorobservasjon detector. Only reviewed positive images are included.\n"
        f"path: {output.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        "  0: observasjon\n",
    )
    write_text(output / "classes.txt", "0 observasjon\n")
    write_text(
        output / "README.md",
        "# YOLO rørobservasjon v1\n\n"
        "Dette datasettet er avledet fra `D:\\Ny mappe` uten å endre kildeprosjektet. "
        "Alle eksisterende klasser er remappet til `observasjon`.\n\n"
        "Ikke tren modellen ennå: `unreviewed_negative_candidates.csv` lister bilder som "
        "må vurderes manuelt før de kan brukes som negative eksempler. "
        "Behold gruppe-splitten slik den står; ikke flytt enkeltbilder mellom splitter.\n",
    )

    stats: dict[str, object] = {
        "source": str(source),
        "output": str(output),
        "positive_images": sum(split_images.values()),
        "boxes": sum(split_boxes.values()),
        "splits": {split: {"images": split_images[split], "boxes": split_boxes[split]} for split in ("train", "val", "test")},
        "source_class_boxes": dict(sorted(class_boxes.items())),
        "unreviewed_negative_candidates": len(candidates),
    }
    write_text(output / "dataset_stats.json", json.dumps(stats, ensure_ascii=False, indent=2) + "\n")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="YOLO Trainer-prosjektet som kun leses")
    parser.add_argument("--out", type=Path, required=True, help="Ny, tom mappe for avledet YOLO-datasett")
    args = parser.parse_args()
    try:
        stats = build(args.source, args.out)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
