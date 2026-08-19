"""Bygg neste énklasse-datasett uten å endre den låste v3-testen.

Nye bokser fra YOLO Trainer-prosjektet brukes bare fra grupper som hører til
trening. Validerings- og testmappene kopieres byte-for-byte fra v3. Dermed kan
en ny modell måles ærlig mot samme testsett som v3-baselinen.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

from build_yolo_observation_v1 import (
    IMAGE_SUFFIXES,
    group_for_stem,
    read_project_classes,
    read_yolo_labels,
    source_images,
    split_for_group,
)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def image_map(source: Path) -> dict[str, Path]:
    primary = source_images(source / "images")
    internal_dir = source / "YOLO_Trainer_Project" / "images"
    internal = source_images(internal_dir, recursive=True) if internal_dir.is_dir() else {}
    return {**internal, **primary}


def count_dataset(root: Path) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = {}
    for split in ("train", "val", "test"):
        images = list((root / "images" / split).glob("*"))
        labels = list((root / "labels" / split).glob("*.txt"))
        boxes = sum(
            sum(1 for line in label.read_text(encoding="utf-8").splitlines() if line.strip())
            for label in labels
        )
        result[split] = {"images": len(images), "labels": len(labels), "boxes": boxes}
    return result


def snapshot_hashes(root: Path, split: str) -> dict[str, str]:
    files = list((root / "images" / split).glob("*")) + list((root / "labels" / split).glob("*.txt"))
    return {str(path.relative_to(root)): file_hash(path) for path in sorted(files)}


def build(source: Path, baseline: Path, output: Path) -> dict[str, object]:
    source, baseline, output = source.resolve(), baseline.resolve(), output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")
    if output.exists():
        output.rmdir()
    for split in ("train", "val", "test"):
        for kind in ("images", "labels"):
            if not (baseline / kind / split).is_dir():
                raise ValueError(f"Baseline mangler {kind}/{split}")

    classes = read_project_classes(source)
    images = image_map(source)
    label_files = sorted((source / "labels").glob("*.txt"))
    if not label_files:
        raise ValueError("Fant ingen YOLO-label-filer i kilden")

    for kind in ("images", "labels"):
        for split in ("train", "val", "test"):
            shutil.copytree(baseline / kind / split, output / kind / split)

    baseline_val_hashes = snapshot_hashes(baseline, "val")
    baseline_test_hashes = snapshot_hashes(baseline, "test")
    added_images = 0
    updated_images = 0
    source_boxes = Counter()
    skipped_nontrain = 0

    for label_path in label_files:
        image = images.get(label_path.stem.lower())
        if image is None:
            raise ValueError(f"Mangler bilde for label-fil: {label_path.name}")
        if split_for_group(group_for_stem(image.stem)) != "train":
            skipped_nontrain += 1
            continue
        rows = read_yolo_labels(label_path, len(classes))
        target_image = output / "images" / "train" / image.name
        target_label = output / "labels" / "train" / f"{image.stem}.txt"
        if target_image.exists():
            if file_hash(target_image) != file_hash(image):
                raise ValueError(f"Lik filnavn, men forskjellig bilde: {image.name}")
            updated_images += 1
        else:
            shutil.copy2(image, target_image)
            added_images += 1
        target_label.write_text(
            "".join("0 " + " ".join(f"{value:.8f}" for value in coords) + "\n" for _, coords in rows),
            encoding="utf-8",
            newline="\n",
        )
        source_boxes.update(classes[class_id] for class_id, _ in rows)

    for split, expected in (("val", baseline_val_hashes), ("test", baseline_test_hashes)):
        actual = snapshot_hashes(output, split)
        if actual != expected:
            raise RuntimeError(f"Låst {split}-sett er endret; avbryter")

    (output / "data.yaml").write_text(
        "# One-class detector. v3 validation/test are frozen for fair comparison.\n"
        f"path: {output.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames:\n  0: observasjon\n",
        encoding="utf-8", newline="\n",
    )
    stats = {
        "source": str(source), "baseline": str(baseline), "output": str(output),
        "dataset": count_dataset(output),
        "updated_existing_train_images": updated_images,
        "added_train_images": added_images,
        "skipped_nontrain_labelled_images": skipped_nontrain,
        "source_class_boxes_in_train": dict(sorted(source_boxes.items())),
        "locked_splits_verified": ["val", "test"],
    }
    (output / "dataset_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (output / "README.md").write_text(
        "# YOLO rørobservasjon v4\n\n"
        "Nye, manuelt merkede treningsbilder er lagt til, mens validering og test er frosset fra v3. "
        "Ikke bruk dette datasettet dersom `locked_splits_verified` mangler i `dataset_stats.json`.\n",
        encoding="utf-8", newline="\n",
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.baseline, args.out), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
