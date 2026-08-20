"""Safe preparation of the app's reviewed TK/RE dataset for Ultralytics.

The app stores one record per annotation.  This module deliberately treats an
image as the unit of export: repeated records for the same image are merged
into one YOLO label file, while contradictory normal/positive records fail the
build.  No bounding box is ever invented.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from PIL import Image


TRAINING_CLASSES = ("stikkledning", "retningsendring")
TRAINING_TAXONOMY_VERSION = "fp-tk-re-v1"
TRAINING_CLASS_TO_ID = {name: index for index, name in enumerate(TRAINING_CLASSES)}
SPLITS = ("train", "val", "test")
MIN_BOX_PIXELS = 4.0
MAX_BOX_AREA = 0.45
MAX_BOX_SIDE = 0.90


class DatasetPreparationError(ValueError):
    """Raised when reviewed data cannot safely form a training dataset."""


@dataclass(frozen=True)
class Annotation:
    class_name: str
    box: tuple[float, float, float, float]


@dataclass
class ImageRecord:
    digest: str
    image: Image.Image
    group: str
    annotations: list[Annotation]
    is_confirmed_negative: bool = False


def _value(entry: Any, name: str, default: Any = None) -> Any:
    if isinstance(entry, dict):
        return entry.get(name, default)
    return getattr(entry, name, default)


def _data_image(entry: Any) -> tuple[bytes, Image.Image]:
    image_url = str(_value(entry, "image_url", "") or "")
    if not image_url.startswith("data:image") or "," not in image_url:
        raise DatasetPreparationError("bildet mangler en gyldig data:image-URL")
    try:
        payload = base64.b64decode(image_url.split(",", 1)[1], validate=True)
        image = Image.open(io.BytesIO(payload)).convert("RGB")
        image.load()
    except Exception as exc:
        raise DatasetPreparationError("bildet kan ikke dekodes") from exc
    if image.width < 8 or image.height < 8:
        raise DatasetPreparationError("bildet er for lite")
    return payload, image


def _group(entry: Any) -> str:
    for field in ("group_id", "inspection_group", "source_file"):
        value = str(_value(entry, field, "") or "").strip()
        if value:
            return value
    raise DatasetPreparationError(
        "mangler inspeksjonsgruppe (group_id/inspection_group/source_file)"
    )


def _normalise_bbox(entry: Any, image: Image.Image) -> tuple[float, float, float, float]:
    bbox = _value(entry, "bbox")
    if bbox is None:
        raise DatasetPreparationError("positivt TK/RE-bilde mangler eksplisitt boks")

    values = tuple(float(_value(bbox, field)) for field in ("cx", "cy", "w", "h"))
    if not all(math.isfinite(value) for value in values):
        raise DatasetPreparationError("boksen inneholder et ugyldig tall")
    cx, cy, width, height = values
    if not (0 < width <= MAX_BOX_SIDE and 0 < height <= MAX_BOX_SIDE):
        raise DatasetPreparationError("boksen har ugyldig eller for stor side")
    if width * height > MAX_BOX_AREA:
        raise DatasetPreparationError("boksen dekker for stor del av bildet")
    if width * image.width < MIN_BOX_PIXELS or height * image.height < MIN_BOX_PIXELS:
        raise DatasetPreparationError("boksen er under fire bildepiksler i en dimensjon")
    if not (0 <= cx - width / 2 and cx + width / 2 <= 1):
        raise DatasetPreparationError("boksen går utenfor bildet horisontalt")
    if not (0 <= cy - height / 2 and cy + height / 2 <= 1):
        raise DatasetPreparationError("boksen går utenfor bildet vertikalt")
    return values


def split_for_group(group: str, seed: int) -> str:
    """Return a permanent 70/15/15 assignment for one inspection group."""
    bucket = int(hashlib.sha256(f"{seed}:{group}".encode("utf-8")).hexdigest(), 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "val"
    return "test"


def _build_records(entries: Iterable[Any]) -> tuple[list[ImageRecord], Counter, Counter]:
    records: dict[str, ImageRecord] = {}
    skipped = Counter()
    unsupported = Counter()

    for index, entry in enumerate(entries):
        class_name = str(_value(entry, "observation_type", "") or "").strip()
        if class_name not in (*TRAINING_CLASSES, "normal"):
            if class_name:
                unsupported[class_name] += 1
            continue
        if _value(entry, "verified", False) is not True:
            skipped["ikke_verifisert"] += 1
            continue

        try:
            payload, image = _data_image(entry)
            digest = hashlib.sha256(payload).hexdigest()
            group = _group(entry)
            record = records.get(digest)
            if record is None:
                record = ImageRecord(digest=digest, image=image, group=group, annotations=[])
                records[digest] = record
            elif record.group != group:
                raise DatasetPreparationError(
                    f"identisk bilde er registrert i to grupper: {record.group!r} og {group!r}"
                )

            if class_name == "normal":
                if _value(entry, "negative_confirmed", False) is not True:
                    skipped["normal_ikke_eksplisitt_bekreftet"] += 1
                    if not record.annotations:
                        records.pop(digest, None)
                    continue
                if record.annotations:
                    raise DatasetPreparationError("samme bilde er både normal og TK/RE")
                record.is_confirmed_negative = True
                continue

            if record.is_confirmed_negative:
                raise DatasetPreparationError("samme bilde er både normal og TK/RE")
            annotation = Annotation(class_name, _normalise_bbox(entry, image))
            if annotation not in record.annotations:
                record.annotations.append(annotation)
        except DatasetPreparationError as exc:
            raise DatasetPreparationError(f"oppføring {index}: {exc}") from exc

    return list(records.values()), skipped, unsupported


def _validate_distribution(
    records: list[ImageRecord], minimum_class_boxes: int, maximum_class_ratio: float,
    minimum_confirmed_negatives: int, seed: int,
) -> tuple[Counter, dict[str, list[ImageRecord]]]:
    class_counts = Counter(
        annotation.class_name for record in records for annotation in record.annotations
    )
    missing = {
        name: class_counts[name]
        for name in TRAINING_CLASSES
        if class_counts[name] < minimum_class_boxes
    }
    if missing:
        detail = ", ".join(f"{name}={count}" for name, count in missing.items())
        raise DatasetPreparationError(
            f"for få verifiserte bokser (minimum {minimum_class_boxes} per klasse): {detail}"
        )

    smallest = min(class_counts[name] for name in TRAINING_CLASSES)
    largest = max(class_counts[name] for name in TRAINING_CLASSES)
    if largest / smallest > maximum_class_ratio:
        raise DatasetPreparationError(
            f"klasseubalansen er {largest / smallest:.2f}:1; maksimum er {maximum_class_ratio:.2f}:1"
        )

    confirmed_negatives = sum(record.is_confirmed_negative for record in records)
    if confirmed_negatives < minimum_confirmed_negatives:
        raise DatasetPreparationError(
            f"for få eksplisitt bekreftede normalbilder: "
            f"{confirmed_negatives}/{minimum_confirmed_negatives}"
        )

    by_split: dict[str, list[ImageRecord]] = {split: [] for split in SPLITS}
    for record in records:
        by_split[split_for_group(record.group, seed)].append(record)

    for split in SPLITS:
        if not by_split[split]:
            raise DatasetPreparationError(
                f"gruppebasert 70/15/15-splitt ga ingen bilder i {split}; samle flere uavhengige inspeksjoner"
            )
        split_classes = {
            annotation.class_name
            for record in by_split[split]
            for annotation in record.annotations
        }
        missing_classes = set(TRAINING_CLASSES) - split_classes
        if missing_classes:
            raise DatasetPreparationError(
                f"{split} mangler klassen(e) {', '.join(sorted(missing_classes))}; "
                "samle flere uavhengige inspeksjonsgrupper"
            )
        if not any(record.is_confirmed_negative for record in by_split[split]):
            raise DatasetPreparationError(
                f"{split} mangler eksplisitt bekreftede normalbilder; "
                "samle flere uavhengige inspeksjonsgrupper"
            )

    split_groups = {
        split: {record.group for record in split_records}
        for split, split_records in by_split.items()
    }
    overlap = (
        (split_groups["train"] & split_groups["val"])
        | (split_groups["train"] & split_groups["test"])
        | (split_groups["val"] & split_groups["test"])
    )
    if overlap:
        raise DatasetPreparationError(f"gruppelekkasje oppdaget: {sorted(overlap)}")
    return class_counts, by_split


def prepare_tk_re_dataset(
    entries: Iterable[Any],
    root: Path,
    *,
    seed: int = 20260820,
    minimum_class_boxes: int = 20,
    maximum_class_ratio: float = 3.0,
    minimum_confirmed_negatives: int = 20,
) -> dict[str, Any]:
    """Validate, merge, split, and write a clean two-class YOLO dataset."""
    if minimum_class_boxes < 20:
        raise DatasetPreparationError("minimum_class_boxes kan ikke være lavere enn 20")
    if maximum_class_ratio < 1:
        raise DatasetPreparationError("maximum_class_ratio må være minst 1")
    if minimum_confirmed_negatives < 20:
        raise DatasetPreparationError("minimum_confirmed_negatives kan ikke være lavere enn 20")

    records, skipped, unsupported = _build_records(entries)
    class_counts, by_split = _validate_distribution(
        records, minimum_class_boxes, maximum_class_ratio,
        minimum_confirmed_negatives, seed,
    )

    for split in SPLITS:
        (root / "images" / split).mkdir(parents=True, exist_ok=True)
        (root / "labels" / split).mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    split_summary: dict[str, dict[str, Any]] = {}
    for split, split_records in by_split.items():
        boxes = 0
        negatives = 0
        groups: set[str] = set()
        split_class_counts = Counter()
        for record in sorted(split_records, key=lambda item: (item.group, item.digest)):
            stem = record.digest[:24]
            image_path = root / "images" / split / f"{stem}.jpg"
            label_path = root / "labels" / split / f"{stem}.txt"
            record.image.save(image_path, "JPEG", quality=95)
            label_lines = [
                f"{TRAINING_CLASS_TO_ID[annotation.class_name]} "
                + " ".join(f"{value:.6f}" for value in annotation.box)
                for annotation in record.annotations
            ]
            label_path.write_text("\n".join(label_lines) + ("\n" if label_lines else ""), encoding="utf-8")
            boxes += len(record.annotations)
            split_class_counts.update(annotation.class_name for annotation in record.annotations)
            negatives += int(record.is_confirmed_negative)
            groups.add(record.group)
            manifest_rows.append({
                "image": image_path.relative_to(root).as_posix(),
                "sha256": record.digest,
                "group": record.group,
                "split": split,
                "box_count": len(record.annotations),
                "classes": ";".join(annotation.class_name for annotation in record.annotations),
                "confirmed_negative": record.is_confirmed_negative,
            })
        split_summary[split] = {
            "images": len(split_records),
            "groups": len(groups),
            "boxes": boxes,
            "confirmed_negatives": negatives,
            "classes": {
                name: split_class_counts[name]
                for name in TRAINING_CLASSES
            },
        }

    (root / "data.yaml").write_text(
        f"path: {root.resolve().as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        + "".join(f"  {index}: {name}\n" for index, name in enumerate(TRAINING_CLASSES)),
        encoding="utf-8",
    )
    with (root / "split_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)

    summary = {
        "taxonomy_version": TRAINING_TAXONOMY_VERSION,
        "split_seed": seed,
        "split_policy": "sha256(seed:inspection_group) 70/15/15",
        "classes": list(TRAINING_CLASSES),
        "class_counts": dict(sorted(class_counts.items())),
        "confirmed_negatives": sum(record.is_confirmed_negative for record in records),
        "unique_images": len(records),
        "groups": len({record.group for record in records}),
        "group_split": {
            group: split_for_group(group, seed)
            for group in sorted({record.group for record in records})
        },
        "skipped": dict(sorted(skipped.items())),
        "unsupported_classes_excluded": dict(sorted(unsupported.items())),
        "splits": split_summary,
    }
    (root / "dataset_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return summary


def validate_frozen_manifest(summary: dict[str, Any], manifest: dict[str, Any], seed: int) -> None:
    """Prove that a Node-frozen manifest describes the Python-built dataset."""
    if not isinstance(manifest, dict):
        raise DatasetPreparationError("fryst splitmanifest mangler")
    if manifest.get("splitSeed") != seed:
        raise DatasetPreparationError("splitmanifestets split-seed samsvarer ikke med datasettbyggingen")
    if manifest.get("taxonomyVersion") != TRAINING_TAXONOMY_VERSION:
        raise DatasetPreparationError("splitmanifestets taksonomiversjon støttes ikke av TK/RE-treningen")
    if summary.get("taxonomy_version") != TRAINING_TAXONOMY_VERSION:
        raise DatasetPreparationError("det eksporterte datasettet har feil taksonomiversjon")

    class_map = manifest.get("classMap") or {}
    ordered_classes = [class_map.get(str(index), class_map.get(index)) for index in range(len(TRAINING_CLASSES))]
    if ordered_classes != list(TRAINING_CLASSES):
        raise DatasetPreparationError("splitmanifestets klassekart er ikke TK/RE-kartet som treningen krever")
    if manifest.get("classCounts") != summary.get("class_counts"):
        raise DatasetPreparationError("splitmanifestets klassetall samsvarer ikke med eksporterte bokser")
    if manifest.get("confirmedNegatives") != summary.get("confirmed_negatives"):
        raise DatasetPreparationError("splitmanifestets normalbilder samsvarer ikke med eksporten")
    if manifest.get("groupSplit") != summary.get("group_split"):
        raise DatasetPreparationError("splitmanifestets inspeksjonsgrupper samsvarer ikke med eksporten")

    manifest_splits = manifest.get("splits") or {}
    for split in SPLITS:
        expected = summary["splits"][split]
        actual = manifest_splits.get(split) or {}
        comparisons = {
            "images": expected["images"],
            "groups": expected["groups"],
            "negatives": expected["confirmed_negatives"],
            "classes": expected["classes"],
        }
        if actual != comparisons:
            raise DatasetPreparationError(f"splitmanifestet for {split} samsvarer ikke med eksporten")
