from __future__ import annotations

import csv
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path


DATASET = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
REVIEW = Path(r"D:\rorinspektor\.codex_review")
LABELS = DATASET / "labels"
MANIFEST = DATASET / "reannotation_manifest.csv"
UNCHANGED_PROPOSALS = REVIEW / "unchanged_label_proposals"
MISSING_PROPOSALS = REVIEW / "proposed_labels.csv"
MISSING_DECISIONS = REVIEW / "missing_label_decisions.csv"
UNCHANGED_DECISIONS = REVIEW / "unchanged_review_decisions.csv"
BACKUP = REVIEW / "labels_before_final_merge_20260819"
EXCLUSIONS = REVIEW / "training_exclusions.csv"
REPORT = REVIEW / "final_label_validation.json"

CLASS_NAMES = [
    "object",
    "false_positive",
    "KM",
    "TK",
    "RB",
    "RE",
    "Hindring",
    "Rust_Korrosjon",
    "STKLU",
    "VN",
    "Forskjøvet-skjøt",
    "BMF",
    "ME",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def backup_current_labels() -> int:
    if BACKUP.exists():
        raise FileExistsError(f"Backup already exists; refusing to overwrite it: {BACKUP}")
    BACKUP.mkdir(parents=True)
    count = 0
    for source in LABELS.glob("*.txt"):
        shutil.copy2(source, BACKUP / source.name)
        count += 1
    return count


def apply_unchanged() -> int:
    count = 0
    for source in UNCHANGED_PROPOSALS.glob("*.txt"):
        shutil.copy2(source, LABELS / source.name)
        count += 1
    return count


def apply_missing() -> tuple[int, int]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in read_csv(MISSING_PROPOSALS):
        grouped[row["image"]].append(row)
    for image_name, rows in grouped.items():
        label = LABELS / f"{Path(image_name).stem}.txt"
        lines = [
            f"{int(row['class_id'])} {float(row['cx']):.6f} {float(row['cy']):.6f} "
            f"{float(row['w']):.6f} {float(row['h']):.6f}\n"
            for row in rows
        ]
        label.write_text("".join(lines), encoding="utf-8")

    empty_count = 0
    for row in read_csv(MISSING_DECISIONS):
        if row["decision"] == "A":
            (LABELS / f"{Path(row['image']).stem}.txt").write_text("", encoding="utf-8")
            empty_count += 1
    return len(grouped), empty_count


def write_exclusions() -> set[str]:
    rows = []
    for source_name, path in (
        ("missing_label_review", MISSING_DECISIONS),
        ("unchanged_label_review", UNCHANGED_DECISIONS),
    ):
        for row in read_csv(path):
            if row["decision"] == "D":
                rows.append(
                    {
                        "image": row["image"],
                        "source": source_name,
                        "reason": row.get("note", ""),
                    }
                )
    with EXCLUSIONS.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "source", "reason"])
        writer.writeheader()
        writer.writerows(rows)
    return {row["image"] for row in rows}


def validate(excluded: set[str], applied: dict[str, int]) -> dict[str, object]:
    manifest_rows = read_csv(MANIFEST)
    images = [row["image"] for row in manifest_rows]
    errors: list[str] = []
    warnings: list[str] = []
    class_counts: Counter[int] = Counter()
    labeled_images = 0
    empty_images = 0
    missing_labels = 0
    box_count = 0

    for image_name in images:
        if image_name in excluded:
            continue
        label = LABELS / f"{Path(image_name).stem}.txt"
        if not label.exists():
            missing_labels += 1
            errors.append(f"Non-excluded image has no label file: {image_name}")
            continue
        raw = label.read_text(encoding="utf-8", errors="replace").strip()
        if not raw:
            empty_images += 1
            continue
        labeled_images += 1
        for line_number, line in enumerate(raw.splitlines(), start=1):
            parts = line.split()
            if len(parts) != 5:
                errors.append(f"{label.name}:{line_number}: expected 5 fields, got {len(parts)}")
                continue
            try:
                class_id = int(parts[0])
                cx, cy, width, height = (float(value) for value in parts[1:])
            except ValueError:
                errors.append(f"{label.name}:{line_number}: non-numeric YOLO row")
                continue
            if not 0 <= class_id < len(CLASS_NAMES):
                errors.append(f"{label.name}:{line_number}: invalid class {class_id}")
            if not all(0.0 <= value <= 1.0 for value in (cx, cy, width, height)):
                errors.append(f"{label.name}:{line_number}: coordinate outside [0,1]")
            if width <= 0 or height <= 0:
                errors.append(f"{label.name}:{line_number}: non-positive box size")
            if cx - width / 2 < -1e-6 or cx + width / 2 > 1.0 + 1e-6:
                errors.append(f"{label.name}:{line_number}: x bounds leave image")
            if cy - height / 2 < -1e-6 or cy + height / 2 > 1.0 + 1e-6:
                errors.append(f"{label.name}:{line_number}: y bounds leave image")
            if width * height > 0.60:
                warnings.append(f"{label.name}:{line_number}: unusually broad box area={width * height:.3f}")
            class_counts[class_id] += 1
            box_count += 1

    report: dict[str, object] = {
        "status": "PASS" if not errors else "FAIL",
        "manifest_images": len(images),
        "excluded_images": len(excluded),
        "training_candidate_images": len(images) - len(excluded),
        "labeled_images": labeled_images,
        "intentional_empty_images": empty_images,
        "missing_label_files": missing_labels,
        "boxes": box_count,
        "class_counts": {CLASS_NAMES[key]: class_counts[key] for key in sorted(class_counts)},
        "applied": applied,
        "errors": errors,
        "warnings": warnings,
        "backup": str(BACKUP),
        "exclusions": str(EXCLUSIONS),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if errors:
        raise ValueError("Final label validation failed:\n" + "\n".join(errors[:25]))
    return report


def main() -> None:
    LABELS.mkdir(parents=True, exist_ok=True)
    applied = {"backed_up": backup_current_labels()}
    applied["unchanged_review_files"] = apply_unchanged()
    positive, empty = apply_missing()
    applied["missing_review_positive_files"] = positive
    applied["missing_review_empty_files"] = empty
    excluded = write_exclusions()
    report = validate(excluded, applied)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
