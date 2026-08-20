"""Build a clean, versioned YOLO pool from a dataset_audit.py report.

This script is intentionally non-destructive: the reviewed source project is
read only, and a fresh output directory is required.  It removes complete
images when a box is objectively bad, an image is a duplicate candidate, or an
image contains a class that is below the configured support threshold.  Whole
images are removed rather than stripping a single class, so a real but now
unlabelled phenomenon cannot accidentally become a negative example.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
from collections import Counter
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_boxes(path: Path) -> list[tuple[int, list[float]]]:
    boxes = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        fields = raw.split()
        if len(fields) != 5:
            raise ValueError(f"{path}:{line_number}: invalid row")
        boxes.append((int(fields[0]), [float(value) for value in fields[1:]]))
    return boxes


def quantize_box(coords: list[float], decimals: int = 6) -> list[float]:
    """Round a YOLO box without letting a boundary touch drift outside [0, 1]."""
    cx, cy, width, height = (round(value, decimals) for value in coords)
    scale = 10 ** decimals
    min_cx = math.ceil((width / 2) * scale) / scale
    max_cx = math.floor((1 - width / 2) * scale) / scale
    min_cy = math.ceil((height / 2) * scale) / scale
    max_cy = math.floor((1 - height / 2) * scale) / scale
    if min_cx > max_cx or min_cy > max_cy:
        raise ValueError(f"Cannot safely quantize oversized box: {coords}")
    return [min(max(cx, min_cx), max_cx), min(max(cy, min_cy), max_cy), width, height]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exclusions", type=Path, help="Existing manual exclusions that always remain excluded")
    parser.add_argument("--duplicate-decisions", type=Path, help="Reviewed duplicate_decisions.csv; rows with decision=REMOVE are excluded")
    parser.add_argument("--min-class-boxes", type=int, default=20)
    args = parser.parse_args()

    source, audit, output = args.source.resolve(), args.audit.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    image_rows_path, flags_path, clusters_path = audit / "audit_images.csv", audit / "audit_box_flags.csv", audit / "duplicate_clusters.json"
    if not all(path.is_file() for path in (image_rows_path, flags_path, clusters_path)):
        raise SystemExit("Auditmappen mangler audit_images.csv, audit_box_flags.csv eller duplicate_clusters.json")
    classes = json.loads((source / "project.json").read_text(encoding="utf-8"))["classes"]

    with image_rows_path.open(encoding="utf-8-sig", newline="") as handle:
        image_rows = list(csv.DictReader(handle))
    all_images = {row["image"] for row in image_rows}
    flagged = {row["image"] for row in csv.DictReader(flags_path.open(encoding="utf-8-sig", newline=""))}
    manual: dict[str, str] = {}
    if args.exclusions:
        with args.exclusions.open(encoding="utf-8-sig", newline="") as handle:
            manual = {row["image"]: row.get("reason", "manual_exclusion") for row in csv.DictReader(handle)}
    clusters = json.loads(clusters_path.read_text(encoding="utf-8"))
    duplicate_losers: dict[str, str] = {}
    for cluster in clusters:
        for image in cluster.get("automatic_removals", []):
            duplicate_losers[str(image)] = f"duplicate:{cluster['id']}:keep={cluster['canonical']}"
    reviewed_duplicate_removals: dict[str, str] = {}
    if args.duplicate_decisions:
        with args.duplicate_decisions.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("decision", "").strip().upper() == "REMOVE":
                    image = row.get("image", "").strip()
                    if image in all_images:
                        reviewed_duplicate_removals[image] = f"reviewed_duplicate:{row.get('cluster_id', '?')}:keep={row.get('canonical', '?')}"

    excluded: dict[str, str] = {}
    excluded.update({image: f"manual:{reason}" for image, reason in manual.items() if image in all_images})
    excluded.update({image: "geometric_bad_box" for image in flagged})
    excluded.update(duplicate_losers)
    excluded.update(reviewed_duplicate_removals)

    parsed: dict[str, list[tuple[int, list[float]]]] = {}
    for image in all_images:
        parsed[image] = read_boxes(source / "labels" / f"{Path(image).stem}.txt")

    # Removing an image for a low-support class may reduce support for another
    # class in the same image.  Iterate to a stable, auditable fixed point.
    low_support_history: list[dict[str, object]] = []
    while True:
        current = sorted(all_images - set(excluded))
        counts = Counter(class_id for image in current for class_id, _ in parsed[image])
        low_ids = {class_id for class_id, count in counts.items() if count < args.min_class_boxes}
        low_names = [classes[class_id] for class_id in sorted(low_ids)]
        low_support_history.append({"remaining_images": len(current), "class_counts": {classes[class_id]: counts[class_id] for class_id in sorted(counts)}, "low_support_classes": low_names})
        newly_excluded = {
            image: "low_support_class:" + ";".join(sorted({classes[class_id] for class_id, _ in parsed[image] if class_id in low_ids}))
            for image in current
            if any(class_id in low_ids for class_id, _ in parsed[image])
        }
        if not newly_excluded:
            break
        before = len(excluded)
        excluded.update(newly_excluded)
        if len(excluded) == before:
            break

    retained = sorted(all_images - set(excluded))
    final_counts = Counter(class_id for image in retained for class_id, _ in parsed[image])
    retained_class_ids = sorted(final_counts)
    if any(final_counts[class_id] < args.min_class_boxes for class_id in retained_class_ids):
        raise RuntimeError("Fixed-point cleaning left a class below the configured minimum")
    remap = {source_id: target_id for target_id, source_id in enumerate(retained_class_ids)}

    output.mkdir(parents=True, exist_ok=True)
    (output / "images").mkdir()
    (output / "labels").mkdir()
    manifest_rows = []
    for image in retained:
        source_image = source / "images" / image
        source_label = source / "labels" / f"{Path(image).stem}.txt"
        target_image, target_label = output / "images" / image, output / "labels" / source_label.name
        shutil.copy2(source_image, target_image)
        target_label.write_text(
            "".join(
                f"{remap[class_id]} " + " ".join(f"{value:.6f}" for value in quantize_box(coords)) + "\n"
                for class_id, coords in parsed[image]
            ),
            encoding="utf-8",
        )
        manifest_rows.append({
            "image": image, "group": Path(image).stem.split("_", 1)[0], "source_label": source_label.name,
            "box_count": len(parsed[image]),
            "source_classes": ";".join(classes[class_id] for class_id, _ in parsed[image]),
            "image_sha256": sha256(source_image), "label_sha256": sha256(target_label),
        })

    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["image", "group", "source_label", "box_count", "source_classes", "image_sha256", "label_sha256"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(manifest_rows)
    with (output / "exclusions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "reason"])
        writer.writeheader()
        writer.writerows({"image": image, "reason": reason} for image, reason in sorted(excluded.items()))

    target_names = [classes[class_id] for class_id in retained_class_ids]
    (output / "project.json").write_text(json.dumps({"classes": target_names, "created_by": "dataset_clean.py"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    stats = {
        "source": str(source), "audit": str(audit), "source_project_sha256": sha256(source / "project.json"),
        "audit_summary_sha256": sha256(audit / "audit_summary.json") if (audit / "audit_summary.json").is_file() else None,
        "min_class_boxes": args.min_class_boxes, "input_images": len(all_images), "retained_images": len(retained),
        "excluded_images": len(excluded), "retained_groups": len({Path(image).stem.split("_", 1)[0] for image in retained}),
        "source_to_clean_class_mapping": {str(source_id): {"clean_id": remap[source_id], "name": classes[source_id]} for source_id in retained_class_ids},
        "retained_class_boxes": {classes[source_id]: final_counts[source_id] for source_id in retained_class_ids},
        "negative_images": sum(not parsed[image] for image in retained),
        "low_support_fixed_point_history": low_support_history,
        "important_note": "This is an unsplit clean source pool. Create a fresh group-level 70/15/15 split after adding reviewed data; do not overwrite the locked comparison holdout.",
    }
    (output / "dataset_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
