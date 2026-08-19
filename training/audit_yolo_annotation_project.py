"""Kontroller et YOLO Trainer-prosjekt før det bygges til treningsdatasett.

Kilden endres aldri. Rapporten viser om den faste gruppe-splitten gir nok
eksempler av hver opprinnelige observasjon i trening, validering og test.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from build_yolo_observation_v1 import group_for_stem, split_for_group


def audit(source: Path) -> dict[str, object]:
    source = source.resolve()
    project_file = source / "project.json"
    labels_dir = source / "labels"
    if not project_file.is_file() or not labels_dir.is_dir():
        raise ValueError("Kildeprosjektet må inneholde project.json og labels/")

    classes = json.loads(project_file.read_text(encoding="utf-8")).get("classes")
    if not isinstance(classes, list) or not all(isinstance(name, str) for name in classes):
        raise ValueError("project.json inneholder ikke en gyldig klasse-liste")

    class_boxes: dict[str, Counter[str]] = defaultdict(Counter)
    split_images: Counter[str] = Counter()
    invalid: list[str] = []
    total_boxes = 0
    labelled_images = 0

    for label in sorted(labels_dir.glob("*.txt")):
        lines = [line.split() for line in label.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            continue
        labelled_images += 1
        split = split_for_group(group_for_stem(label.stem))
        split_images[split] += 1
        for line_number, fields in enumerate(lines, start=1):
            if len(fields) != 5:
                invalid.append(f"{label.name}:{line_number}: forventet 5 felt")
                continue
            try:
                class_id = int(fields[0])
                coordinates = [float(value) for value in fields[1:]]
            except ValueError:
                invalid.append(f"{label.name}:{line_number}: ugyldige tall")
                continue
            if not 0 <= class_id < len(classes):
                invalid.append(f"{label.name}:{line_number}: ukjent klasse-id {class_id}")
                continue
            x_center, y_center, width, height = coordinates
            if not (0 <= x_center <= 1 and 0 <= y_center <= 1 and 0 < width <= 1 and 0 < height <= 1):
                invalid.append(f"{label.name}:{line_number}: boks utenfor YOLO-området")
                continue
            class_boxes[classes[class_id]][split] += 1
            total_boxes += 1

    classes_report = []
    warnings = []
    for name in sorted(class_boxes, key=lambda item: sum(class_boxes[item].values())):
        counts = class_boxes[name]
        train, val, test = counts["train"], counts["val"], counts["test"]
        total = train + val + test
        problems = []
        if train < 20:
            problems.append("under 20 treningsbokser")
        if test > train:
            problems.append("flere bokser i test enn i trening")
        if val == 0 and total >= 10:
            problems.append("ingen valideringsbokser")
        if problems:
            warnings.append(f"{name}: {', '.join(problems)}")
        classes_report.append({
            "class": name, "train_boxes": train, "val_boxes": val,
            "test_boxes": test, "total_boxes": total, "warnings": problems,
        })

    return {
        "source": str(source),
        "labelled_images": labelled_images,
        "valid_boxes": total_boxes,
        "positive_images_by_split": {split: split_images[split] for split in ("train", "val", "test")},
        "invalid_label_lines": invalid,
        "classes": classes_report,
        "training_ready": total_boxes >= 1000 and not invalid and not warnings,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="Valgfri JSON-rapport")
    args = parser.parse_args()
    try:
        report = audit(args.source)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        args.report.write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
