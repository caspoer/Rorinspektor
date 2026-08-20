"""Audit a reviewed YOLO project without changing the source data.

The audit is deliberately conservative.  It finds objective quality failures
(invalid/tiny/oversized boxes and exact/near duplicate frames) and writes all
decisions to reviewable files.  ``dataset_clean.py`` consumes these artefacts
to build a new dataset variant; neither tool ever rewrites the source project.

Near duplicates are only auto-removal candidates within the same inspection
group.  Visually similar pipe interiors from different inspections are
reported separately because their perceptual hashes are not, by themselves,
proof of duplication.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


@dataclass(frozen=True)
class ImageInfo:
    image: str
    label: str
    group: str
    width: int
    height: int
    image_sha256: str
    label_sha256: str
    phash: int
    sharpness: float


@dataclass(frozen=True)
class BoxRow:
    image: str
    label: str
    line: int
    class_id: int
    class_name: str
    cx: float
    cy: float
    width: float
    height: float


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_image(path: Path, flags: int) -> np.ndarray | None:
    """Read an image without relying on OpenCV's Windows Unicode path support.

    Some source inspections have Norwegian characters such as ``å``, ``ø`` and
    ``æ`` in their filenames.  ``cv2.imread`` can fail on those paths even
    though the image is valid, which would silently bias an audit toward the
    ASCII-named subset.  Reading bytes via pathlib and decoding them in memory
    works consistently on Windows and Linux.
    """
    try:
        encoded = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(encoded, flags)


def tree_sha256(source: Path) -> str:
    """Fingerprint all source annotations and pixels used by this audit."""
    digest = hashlib.sha256()
    files = [source / "project.json"]
    for folder in (source / "images", source / "labels"):
        files.extend(sorted(path for path in folder.rglob("*") if path.is_file()))
    for path in files:
        relative = path.relative_to(source).as_posix().encode("utf-8")
        digest.update(relative + b"\0")
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest().upper()


def group_for_image(name: str) -> str:
    """The AM/job prefix is one inspection group in this reviewed project."""
    return Path(name).stem.split("_", 1)[0]


def find_image(images_dir: Path, stem: str) -> Path | None:
    matches = [images_dir / f"{stem}{suffix}" for suffix in IMAGE_SUFFIXES]
    existing = [path for path in matches if path.is_file()]
    if len(existing) > 1:
        raise ValueError(f"More than one image matches {stem}: {existing}")
    return existing[0] if existing else None


def perceptual_hash(gray: np.ndarray) -> int:
    """Return a 63-bit DCT perceptual hash.  Small distance means similar view."""
    reduced = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)
    dct = cv2.dct(np.float32(reduced))[:8, :8].flatten()[1:]
    median = float(np.median(dct))
    value = 0
    for coefficient in dct:
        value = (value << 1) | int(coefficient >= median)
    return value


def hamming(first: int, second: int) -> int:
    return (first ^ second).bit_count()


def parse_label(path: Path, classes: list[str]) -> list[BoxRow]:
    rows: list[BoxRow] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        fields = raw.split()
        if len(fields) != 5:
            rows.append(BoxRow(path.stem + ".jpg", path.name, line_number, -1, "__invalid__", 0, 0, 0, 0))
            continue
        try:
            class_id = int(fields[0])
            cx, cy, width, height = (float(value) for value in fields[1:])
        except ValueError:
            rows.append(BoxRow(path.stem + ".jpg", path.name, line_number, -1, "__invalid__", 0, 0, 0, 0))
            continue
        class_name = classes[class_id] if 0 <= class_id < len(classes) else "__unknown_class__"
        rows.append(BoxRow(path.stem + ".jpg", path.name, line_number, class_id, class_name, cx, cy, width, height))
    return rows


def box_reasons(
    box: BoxRow,
    image: ImageInfo,
    min_box_pixels: float,
    max_box_area: float,
    max_box_span: float,
    max_aspect_ratio: float,
) -> list[str]:
    if box.class_id < 0:
        return ["invalid_yolo_row"]
    reasons: list[str] = []
    values = (box.cx, box.cy, box.width, box.height)
    if not all(0.0 <= value <= 1.0 for value in values) or box.width <= 0 or box.height <= 0:
        reasons.append("coordinates_outside_yolo_range")
        return reasons
    if box.cx - box.width / 2 < 0 or box.cx + box.width / 2 > 1:
        reasons.append("x_bounds_outside_image")
    if box.cy - box.height / 2 < 0 or box.cy + box.height / 2 > 1:
        reasons.append("y_bounds_outside_image")
    if box.class_name == "__unknown_class__":
        reasons.append("unknown_class")
    pixel_width = box.width * image.width
    pixel_height = box.height * image.height
    if pixel_width < min_box_pixels or pixel_height < min_box_pixels:
        reasons.append("box_under_minimum_pixels")
    area = box.width * box.height
    if area >= max_box_area:
        reasons.append("box_area_too_large")
    if box.width >= max_box_span or box.height >= max_box_span:
        reasons.append("box_spans_almost_entire_image")
    aspect = max(box.width / box.height, box.height / box.width)
    if aspect >= max_aspect_ratio:
        reasons.append("box_aspect_ratio_extreme")
    return reasons


class DisjointSet:
    def __init__(self, names: list[str]) -> None:
        self.parent = {name: name for name in names}

    def find(self, name: str) -> str:
        if self.parent[name] != name:
            self.parent[name] = self.find(self.parent[name])
        return self.parent[name]

    def union(self, first: str, second: str) -> None:
        first_root, second_root = self.find(first), self.find(second)
        if first_root != second_root:
            self.parent[second_root] = first_root


def components(names: list[str], pairs: list[tuple[str, str]]) -> list[list[str]]:
    dsu = DisjointSet(names)
    for first, second in pairs:
        dsu.union(first, second)
    grouped: dict[str, list[str]] = defaultdict(list)
    for name in names:
        grouped[dsu.find(name)].append(name)
    return [sorted(members) for members in grouped.values() if len(members) > 1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="YOLO project containing images/, labels/ and project.json")
    parser.add_argument("--out", type=Path, required=True, help="New empty audit output folder")
    parser.add_argument("--exclusions", type=Path, help="Optional existing image exclusions CSV")
    parser.add_argument("--min-class-boxes", type=int, default=20)
    parser.add_argument("--min-box-pixels", type=float, default=3.0)
    parser.add_argument("--max-box-area", type=float, default=0.35)
    parser.add_argument("--max-box-span", type=float, default=0.90)
    parser.add_argument("--max-aspect-ratio", type=float, default=12.0)
    parser.add_argument("--near-duplicate-distance", type=int, default=6)
    args = parser.parse_args()

    source = args.source.resolve()
    images_dir, labels_dir = source / "images", source / "labels"
    project_path = source / "project.json"
    if not images_dir.is_dir() or not labels_dir.is_dir() or not project_path.is_file():
        raise SystemExit("Kilden må inneholde images/, labels/ og project.json")
    output = args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom auditmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    classes = json.loads(project_path.read_text(encoding="utf-8"))["classes"]
    if not isinstance(classes, list) or not all(isinstance(item, str) for item in classes):
        raise SystemExit("project.json mangler en gyldig klasse-liste")

    existing_exclusions: dict[str, dict[str, str]] = {}
    if args.exclusions:
        with args.exclusions.open(encoding="utf-8-sig", newline="") as handle:
            existing_exclusions = {row["image"]: row for row in csv.DictReader(handle)}

    info_by_name: dict[str, ImageInfo] = {}
    all_boxes: list[BoxRow] = []
    flags: list[dict[str, object]] = []
    missing_labels: list[str] = []
    unreadable_images: list[str] = []
    class_counts = Counter()

    image_paths = sorted(path for path in images_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)
    for image_path in image_paths:
        label_path = labels_dir / f"{image_path.stem}.txt"
        if not label_path.is_file():
            missing_labels.append(image_path.name)
            continue
        image = read_image(image_path, cv2.IMREAD_GRAYSCALE)
        if image is None:
            unreadable_images.append(image_path.name)
            continue
        height, width = image.shape[:2]
        info = ImageInfo(
            image=image_path.name,
            label=label_path.name,
            group=group_for_image(image_path.name),
            width=width,
            height=height,
            image_sha256=sha256(image_path),
            label_sha256=sha256(label_path),
            phash=perceptual_hash(image),
            sharpness=float(cv2.Laplacian(image, cv2.CV_64F).var()),
        )
        info_by_name[info.image] = info
        for raw_box in parse_label(label_path, classes):
            box = BoxRow(info.image, raw_box.label, raw_box.line, raw_box.class_id, raw_box.class_name, raw_box.cx, raw_box.cy, raw_box.width, raw_box.height)
            all_boxes.append(box)
            if box.class_id >= 0 and box.class_name not in {"__unknown_class__"}:
                class_counts[box.class_name] += 1
            reasons = box_reasons(box, info, args.min_box_pixels, args.max_box_area, args.max_box_span, args.max_aspect_ratio)
            for reason in reasons:
                flags.append({
                    "image": info.image, "label": box.label, "line": box.line,
                    "group": info.group, "class_id": box.class_id, "class_name": box.class_name,
                    "cx": f"{box.cx:.6f}", "cy": f"{box.cy:.6f}", "width": f"{box.width:.6f}", "height": f"{box.height:.6f}",
                    "pixel_width": f"{box.width * info.width:.2f}", "pixel_height": f"{box.height * info.height:.2f}",
                    "area": f"{box.width * box.height:.6f}", "reason": reason,
                })

    names = sorted(info_by_name)
    exact_pairs: list[tuple[str, str]] = []
    hashes: dict[str, list[str]] = defaultdict(list)
    for name in names:
        hashes[info_by_name[name].image_sha256].append(name)
    for members in hashes.values():
        if len(members) > 1:
            for index, first in enumerate(sorted(members)):
                exact_pairs.extend((first, second) for second in sorted(members)[index + 1:])

    near_same_group_pairs: list[tuple[str, str]] = []
    near_cross_group: list[dict[str, object]] = []
    for index, first in enumerate(names):
        for second in names[index + 1:]:
            first_info, second_info = info_by_name[first], info_by_name[second]
            distance = hamming(first_info.phash, second_info.phash)
            if distance > args.near_duplicate_distance:
                continue
            if first_info.group == second_info.group:
                near_same_group_pairs.append((first, second))
            else:
                near_cross_group.append({"first": first, "second": second, "distance": distance, "first_group": first_info.group, "second_group": second_info.group})

    duplicate_clusters: list[dict[str, object]] = []
    exact_components = components(names, exact_pairs)
    exact_member_sets = {tuple(component) for component in exact_components}
    for number, members in enumerate(exact_components, start=1):
        canonical = max(members, key=lambda name: (info_by_name[name].sharpness, name))
        duplicate_clusters.append({
            "id": f"exact_{number:03d}", "kind": "exact_global", "members": members,
            "canonical": canonical, "automatic_removals": [name for name in members if name != canonical],
            "label_hashes": {name: info_by_name[name].label_sha256 for name in members},
        })
    near_components = components(names, near_same_group_pairs)
    for number, members in enumerate(near_components, start=1):
        if tuple(members) in exact_member_sets:
            continue
        canonical = max(members, key=lambda name: (info_by_name[name].sharpness, name))
        duplicate_clusters.append({
            "id": f"near_same_group_{number:03d}", "kind": "near_same_group", "members": members,
            "canonical": canonical, "automatic_removals": [],
            "review_removal_candidates": [name for name in members if name != canonical],
            "label_hashes": {name: info_by_name[name].label_sha256 for name in members},
        })

    flag_images = sorted({str(row["image"]) for row in flags})
    low_support = [name for name in classes if 0 < class_counts[name] < args.min_class_boxes]
    image_rows = []
    for name in names:
        info = info_by_name[name]
        image_rows.append({
            "image": info.image, "label": info.label, "group": info.group,
            "width": info.width, "height": info.height, "image_sha256": info.image_sha256,
            "label_sha256": info.label_sha256, "phash_hex": f"{info.phash:016X}",
            "sharpness": f"{info.sharpness:.3f}", "existing_exclusion": str(name in existing_exclusions).lower(),
            "geometric_flag": str(name in flag_images).lower(),
        })

    with (output / "audit_images.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = list(image_rows[0]) if image_rows else ["image"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(image_rows)
    with (output / "audit_box_flags.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["image", "label", "line", "group", "class_id", "class_name", "cx", "cy", "width", "height", "pixel_width", "pixel_height", "area", "reason"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(flags)
    (output / "duplicate_clusters.json").write_text(json.dumps(duplicate_clusters, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "cross_group_near_duplicates.json").write_text(json.dumps(near_cross_group, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output / "duplicate_review_decisions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["cluster_id", "image", "canonical", "decision", "note"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for cluster in duplicate_clusters:
            for image in cluster.get("review_removal_candidates", []):
                writer.writerow({
                    "cluster_id": cluster["id"], "image": image, "canonical": cluster["canonical"],
                    "decision": "PENDING", "note": "Visuell kontroll kreves for near_same_group",
                })

    summary = {
        "source": str(source), "source_project_sha256": sha256(project_path), "source_tree_sha256": tree_sha256(source), "classes": classes,
        "parameters": {
            "min_class_boxes": args.min_class_boxes, "min_box_pixels": args.min_box_pixels,
            "max_box_area": args.max_box_area, "max_box_span": args.max_box_span,
            "max_aspect_ratio": args.max_aspect_ratio, "near_duplicate_distance": args.near_duplicate_distance,
        },
        "images": len(names), "images_with_existing_exclusion": len(existing_exclusions),
        "boxes": len(all_boxes), "class_box_counts_before_cleaning": {name: class_counts[name] for name in classes},
        "classes_below_minimum_before_geometry_and_duplicates": low_support,
        "box_flags": len(flags), "images_with_box_flags": len(flag_images),
        "missing_labels": missing_labels, "unreadable_images": unreadable_images,
        "duplicate_clusters": len(duplicate_clusters),
        "automatic_exact_duplicate_removals": sum(len(cluster["automatic_removals"]) for cluster in duplicate_clusters),
        "near_duplicate_review_candidates": sum(len(cluster.get("review_removal_candidates", [])) for cluster in duplicate_clusters),
        "cross_group_near_duplicate_candidates": len(near_cross_group),
        "notes": [
            "A geometric flag is an objective failure under the supplied thresholds and makes the whole image ineligible for the clean training pool.",
            "Near duplicates are review candidates within the same inspection group. Only byte-identical files are automatically removed; an explicit decision is required to remove a near duplicate.",
            "Low-support classes are calculated again after geometric and duplicate exclusions by dataset_clean.py, because the final support can only decrease.",
        ],
    }
    (output / "audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
