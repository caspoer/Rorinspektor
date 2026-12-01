"""Restore exact frozen box coordinates where six-decimal YOLO export crossed an edge."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from pathlib import Path


def inside(cx: float, cy: float, w: float, h: float) -> bool:
    return 0 < w <= 1 and 0 < h <= 1 and 0 <= cx - w / 2 and cx + w / 2 <= 1 and 0 <= cy - h / 2 and cy + h / 2 <= 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    run = args.run.resolve()
    metadata = json.loads((run / "training_metadata.json").read_text(encoding="utf-8"))
    dataset_id = metadata["dataset_version_id"]
    with sqlite3.connect(args.database) as database:
        records = database.execute("SELECT image_sha256, split, annotations_json FROM dataset_items "
                                   "WHERE dataset_version_id=? AND review_status='approved'", (dataset_id,)).fetchall()
    by_stem = {digest[:24].lower(): (split, json.loads(annotations)) for digest, split, annotations in records}
    repairs = []
    for label in (run / "labels").rglob("*.txt"):
        lines = label.read_text(encoding="utf-8").splitlines()
        if not any(not inside(*map(float, line.split()[1:])) for line in lines):
            continue
        entry = by_stem.get(label.stem.lower())
        if entry is None or entry[0] != label.parent.name or len(entry[1]) != len(lines):
            raise SystemExit(f"Frozen annotation lookup failed for {label.name}")
        exact_lines = []
        for line, annotation in zip(lines, entry[1]):
            class_id = {"stikkledning": 0, "retningsendring": 1}[annotation["className"]]
            box = annotation["bbox"]
            values = [box[key] for key in ("cx", "cy", "w", "h")]
            rounded = [float(value) for value in line.split()[1:]]
            if int(line.split()[0]) != class_id or any(abs(a - b) > 0.000001 for a, b in zip(values, rounded)):
                raise SystemExit(f"Rounded label differs materially from frozen annotation: {label.name}")
            if not inside(*values):
                raise SystemExit(f"Frozen annotation itself is invalid: {label.name}")
            exact_lines.append(str(class_id) + " " + " ".join(f"{value:.17g}" for value in values))
        repairs.append((label, exact_lines))
    backup = run / "label_rounding_backups"
    for label, lines in repairs:
        destination = backup / label.parent.name / label.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(label, destination)
        label.write_text("\n".join(lines) + "\n", encoding="ascii")
    print(json.dumps({"repaired_labels": len(repairs), "backup": str(backup) if repairs else None}))


if __name__ == "__main__":
    main()
