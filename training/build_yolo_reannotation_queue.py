"""Lag en isolert YOLO Trainer-kø for bokser som må kontrolleres manuelt."""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from pathlib import Path

from build_yolo_observation_v1 import read_project_classes, read_yolo_labels, source_images


def all_images(source: Path) -> dict[str, Path]:
    top = source_images(source / "images")
    internal_dir = source / "YOLO_Trainer_Project" / "images"
    internal = source_images(internal_dir, recursive=True) if internal_dir.is_dir() else {}
    return {**internal, **top}


def link_or_copy(source: Path, destination: Path) -> str:
    try:
        os.link(source, destination)
        return "hardlink"
    except OSError:
        shutil.copy2(source, destination)
        return "copy"


def build(source: Path, output: Path, area_threshold: float = 0.5) -> dict[str, object]:
    source, output = source.resolve(), output.resolve()
    if not 0 < area_threshold <= 1:
        raise ValueError("area-threshold må være mellom 0 og 1")
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")
    if output.exists():
        output.rmdir()
    classes = read_project_classes(source)
    images = all_images(source)
    labels_dir = source / "labels"
    if not labels_dir.is_dir():
        raise ValueError("Kildeprosjektet mangler labels/")

    output.mkdir(parents=True)
    images_out, labels_out = output / "images", output / "labels"
    images_out.mkdir()
    labels_out.mkdir()
    shutil.copy2(source / "project.json", output / "project.json")
    rows: list[dict[str, object]] = []
    link_count = copy_count = broad_boxes = 0
    for label_path in sorted(labels_dir.glob("*.txt")):
        labels = read_yolo_labels(label_path, len(classes))
        broad = [(class_id, coords) for class_id, coords in labels if coords[2] * coords[3] >= area_threshold]
        if not broad:
            continue
        image = images.get(label_path.stem.lower())
        if image is None:
            raise ValueError(f"Mangler bilde for {label_path.name}")
        method = link_or_copy(image, images_out / image.name)
        if method == "hardlink":
            link_count += 1
        else:
            copy_count += 1
        shutil.copy2(label_path, labels_out / label_path.name)
        broad_boxes += len(broad)
        rows.append({
            "image": image.name,
            "source_image": str(image),
            "source_label": str(label_path),
            "suggested_classes": ";".join(sorted({classes[class_id] for class_id, _ in broad})),
            "broad_boxes": len(broad),
            "largest_box_area": f"{max(coords[2] * coords[3] for _, coords in broad):.4f}",
            "action": "Slett gammel stor boks og tegn en tett boks rundt selve observasjonen",
        })
    with (output / "reannotation_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["image"])
        writer.writeheader()
        writer.writerows(rows)
    (output / "README.md").write_text(
        "# Reannoteringskø: store/uklare bokser\n\n"
        "Denne mappen er isolert fra originalprosjektet og kan åpnes i YOLO Trainer. "
        "Hver fil har minst én boks som dekker 50 % eller mer av bildet.\n\n"
        "For hvert bilde:\n\n"
        "1. Se på gammel boks og den foreslåtte klassen i `reannotation_manifest.csv`.\n"
        "2. Slett den gamle store boksen.\n"
        "3. Tegn **én tett boks rundt den faktiske observasjonen**, ikke dato/klokke/metertall, hele røråpningen eller hele bildet.\n"
        "4. Hvis det ikke er en faktisk observasjon, slett boksen og la bildet stå uten label.\n\n"
        "Bildene er hardlenker eller kopier; originalbildene i kildeprosjektet er ikke endret. Label-filene er alltid kopier.\n",
        encoding="utf-8", newline="\n",
    )
    return {
        "source": str(source), "output": str(output), "area_threshold": area_threshold,
        "images_for_review": len(rows), "broad_boxes_for_review": broad_boxes,
        "hardlinked_images": link_count, "copied_images": copy_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--area-threshold", type=float, default=0.5)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.out, args.area_threshold), ensure_ascii=False, indent=2))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
