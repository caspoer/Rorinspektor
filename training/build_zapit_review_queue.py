"""Create a non-destructive TK/RE review queue from the Zapit source project.

The current Zapit labels use the source vocabulary ``object``,
``false_positive`` and ``TK``.  They are not imported into the new prototype
as truth.  This script keeps only geometrically valid, canonical frames in a
review manifest and asks for a decision using the project's current TK/RE
rules.  It never changes an image or a source label.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def inspection_group(image_name: str) -> str:
    return Path(image_name).stem.split("_", 1)[0]


def observation_bundle(image_name: str) -> str:
    """Group midt / minus30s / pluss30s frames for one source observation."""
    stem = Path(image_name).stem
    match = re.search(r"__([0-9a-fA-F]{10})__midt(?:_(?:minus|pluss)30s)?$", stem)
    if match:
        return f"{inspection_group(image_name)}::{match.group(1).lower()}"
    return f"{inspection_group(image_name)}::{stem}"


def read_boxes(path: Path, classes: list[str]) -> list[dict[str, object]]:
    boxes: list[dict[str, object]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        fields = raw.split()
        if len(fields) != 5:
            continue
        try:
            class_id = int(fields[0])
            cx, cy, width, height = (float(value) for value in fields[1:])
        except ValueError:
            continue
        boxes.append({
            "line": line_number,
            "class_id": class_id,
            "class_name": classes[class_id] if 0 <= class_id < len(classes) else "unknown",
            "cx": cx,
            "cy": cy,
            "width": width,
            "height": height,
        })
    return boxes


def recommendation(class_names: set[str]) -> tuple[str, str, str]:
    """Return review task, possible final class, and boksregel for a source label."""
    has_tk, has_fp, has_object = "TK" in class_names, "false_positive" in class_names, "object" in class_names
    if has_tk:
        task = "REVIEW_TK_VS_RE"
        possible = "TKx1 | TKx2 | REx1 | EXCLUDE"
        rule = "Tell selvstendige sidegrener: 1 gren = TK; hovedløp som endrer retning = RE; 2 reelle sidegrener = 2 TK. Tegn/juster én tett boks rundt faktisk innløp eller lokal overgang."
    elif has_fp:
        task = "REVIEW_FALSE_POSITIVE_FOR_RE"
        possible = "RE | EXCLUDE"
        rule = "false_positive er en gammel kildeklasse, ikke en negativ. Behold bare dersom bildet viser en lokal retnings-/rørovergang; ellers EXCLUDE."
    elif has_object:
        task = "EXCLUDE_FROM_TK_RE_PROTOTYPE"
        possible = "EXCLUDE"
        rule = "object har ikke en stabil TK/RE-betydning i Zapit-kilden. Ikke importer den i FP-prototypen."
    else:
        task = "EXCLUDE_UNMAPPED"
        possible = "EXCLUDE"
        rule = "Ukjent kildeklasse."
    return task, possible, rule


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Zapit YOLO project")
    parser.add_argument("--audit", type=Path, required=True, help="Completed dataset_audit.py output")
    parser.add_argument("--out", type=Path, required=True, help="New empty review output directory")
    args = parser.parse_args()

    source, audit, output = args.source.resolve(), args.audit.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    classes = json.loads((source / "project.json").read_text(encoding="utf-8"))["classes"]

    with (audit / "audit_images.csv").open(encoding="utf-8-sig", newline="") as handle:
        audit_rows = list(csv.DictReader(handle))
    flagged: set[str] = set()
    with (audit / "audit_box_flags.csv").open(encoding="utf-8-sig", newline="") as handle:
        flagged = {row["image"] for row in csv.DictReader(handle)}
    clusters = json.loads((audit / "duplicate_clusters.json").read_text(encoding="utf-8"))
    duplicate_losers = {name for cluster in clusters for name in cluster.get("automatic_removals", [])}

    review_rows: list[dict[str, str]] = []
    bundle_rows: dict[str, list[dict[str, str]]] = defaultdict(list)
    skipped = Counter()
    for audit_row in sorted(audit_rows, key=lambda row: row["image"]):
        image_name = audit_row["image"]
        if audit_row["existing_exclusion"] == "true":
            skipped["existing_manual_exclusion"] += 1
            continue
        if image_name in flagged:
            skipped["geometric_bad_box"] += 1
            continue
        if image_name in duplicate_losers:
            skipped["byte_identical_duplicate"] += 1
            continue
        boxes = read_boxes(source / "labels" / audit_row["label"], classes)
        class_names = {str(box["class_name"]) for box in boxes}
        task, possible, rule = recommendation(class_names)
        bundle = observation_bundle(image_name)
        rendered_boxes = "; ".join(
            f"{box['class_name']}@({box['cx']:.3f},{box['cy']:.3f},{box['width']:.3f},{box['height']:.3f})"
            for box in boxes
        )
        row = {
            "review_id": f"ZAP-{len(review_rows) + 1:04d}",
            "inspection_group": inspection_group(image_name),
            "observation_bundle": bundle,
            "source_image": image_name,
            "source_path": str(source / "images" / image_name),
            "source_label": audit_row["label"],
            "source_classes": "; ".join(sorted(class_names)),
            "source_boxes": rendered_boxes,
            "existing_box_count": str(len(boxes)),
            "review_task": task,
            "allowed_final_decisions": possible,
            "box_rule": rule,
            "final_decision": "PENDING",
            "final_structure": "",  # TKx1 | TKx2 | REx1 | EXCLUDE
            "final_boxes_yolo": "",  # e.g. TK@(cx,cy,w,h); TK@(cx,cy,w,h)
            "box_action": "KEEP | ADJUST | REDRAW | REMOVE",
            "review_confidence": "HIGH | MEDIUM | LOW",
            "reviewer_note": "",
        }
        review_rows.append(row)
        bundle_rows[bundle].append(row)

    fields = [
        "review_id", "inspection_group", "observation_bundle", "source_image", "source_path", "source_label",
        "source_classes", "source_boxes", "existing_box_count", "review_task", "allowed_final_decisions",
        "box_rule", "final_decision", "final_structure", "final_boxes_yolo", "box_action", "review_confidence", "reviewer_note",
    ]
    with (output / "zapit_tk_re_review_queue.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(review_rows)

    bundle_fields = ["observation_bundle", "inspection_group", "frames", "review_tasks", "source_classes", "frame_ids"]
    with (output / "zapit_review_bundles.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=bundle_fields)
        writer.writeheader()
        for bundle, rows in sorted(bundle_rows.items()):
            writer.writerow({
                "observation_bundle": bundle,
                "inspection_group": rows[0]["inspection_group"],
                "frames": len(rows),
                "review_tasks": "; ".join(sorted({row["review_task"] for row in rows})),
                "source_classes": "; ".join(sorted({part for row in rows for part in row["source_classes"].split("; ")})),
                "frame_ids": "; ".join(row["review_id"] for row in rows),
            })

    summary = {
        "source": str(source),
        "source_tree_sha256": json.loads((audit / "audit_summary.json").read_text(encoding="utf-8"))["source_tree_sha256"],
        "source_project_sha256": sha256(source / "project.json"),
        "reviewable_frames": len(review_rows),
        "reviewable_observation_bundles": len(bundle_rows),
        "review_tasks": dict(sorted(Counter(row["review_task"] for row in review_rows).items())),
        "skipped_frames": dict(sorted(skipped.items())),
        "policy": {
            "TK": "One independent side branch plus main-pipe continuation. Box the visible connection point.",
            "RE": "Two mouths of the same route / a local main-pipe direction change. Box the local transition.",
            "two_independent_branches": "Two TK, not RE.",
            "uncertain": "Exclude from secure training ground truth until manually resolved.",
        },
        "important_note": "This is a review queue, not a training dataset. No source image or source label was changed.",
    }
    (output / "review_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "README.md").write_text(
        "# Zapit TK/RE review queue\n\n"
        "This queue is read-only. It excludes images with objectively bad boxes and byte-identical duplicates. "
        "The existing Zapit class names are only source hints. A row becomes training data only after a final decision and a verified tight YOLO box.\n\n"
        "Decision rules:\n\n"
        "- One independent side branch: TK.\n"
        "- Main pipe route visibly changes direction between two mouths: RE.\n"
        "- Two independent side branches: two TK.\n"
        "- Unclear structure: EXCLUDE from secure ground truth.\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
