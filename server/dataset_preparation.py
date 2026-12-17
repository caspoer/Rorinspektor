"""Safe preparation of the app's reviewed detection dataset for Ultralytics.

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
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from PIL import Image


TAXONOMY_CONFIG_PATH = Path(__file__).resolve().parent / "dataset_taxonomies.json"
with TAXONOMY_CONFIG_PATH.open(encoding="utf-8") as taxonomy_config_file:
    TAXONOMY_CONFIG = json.load(taxonomy_config_file)
if TAXONOMY_CONFIG.get("schemaVersion") != 1 or not isinstance(TAXONOMY_CONFIG.get("taxonomies"), dict):
    raise RuntimeError("server/dataset_taxonomies.json har ukjent eller ugyldig skjema")

TRAINING_TAXONOMIES = TAXONOMY_CONFIG["taxonomies"]
TRAINING_TAXONOMY_VERSION = "fp-tk-re-v1"
TRAINING_CLASSES = tuple(TRAINING_TAXONOMIES[TRAINING_TAXONOMY_VERSION]["classMap"].values())
TRAINING_CLASS_TO_ID = {name: index for index, name in enumerate(TRAINING_CLASSES)}
SPLITS = ("train", "val", "test")
MIN_BOX_PIXELS = 4.0
MAX_BOX_AREA = 0.45
MAX_BOX_SIDE = 0.90


class DatasetPreparationError(ValueError):
    """Raised when reviewed data cannot safely form a training dataset."""


def training_taxonomy(version: str) -> dict[str, Any]:
    """Return and validate one shared, versioned training taxonomy."""
    taxonomy = TRAINING_TAXONOMIES.get(version)
    if not isinstance(taxonomy, dict):
        raise DatasetPreparationError(f"ukjent taksonomiversjon: {version}")
    if taxonomy.get("trainingSupported") is not True:
        raise DatasetPreparationError(f"taksonomiversjonen er ikke aktivert for trening: {version}")
    class_map = taxonomy.get("classMap")
    if not isinstance(class_map, dict) or not class_map:
        raise DatasetPreparationError(f"taksonomiversjonen mangler klassekart: {version}")
    expected_keys = [str(index) for index in range(len(class_map))]
    if list(class_map) != expected_keys or len(set(class_map.values())) != len(class_map):
        raise DatasetPreparationError(f"taksonomiversjonen har et ugyldig klassekart: {version}")
    evaluation_keys = taxonomy.get("evaluationKeyByClass")
    if (
        not isinstance(evaluation_keys, dict)
        or set(evaluation_keys) != set(class_map.values())
        or any(not isinstance(value, str) or not value.strip() for value in evaluation_keys.values())
        or len(set(evaluation_keys.values())) != len(evaluation_keys)
    ):
        raise DatasetPreparationError(f"taksonomiversjonen har ugyldige evalueringsnøkler: {version}")
    aggregates = taxonomy.get("operationalAggregates")
    class_names = set(class_map.values())
    if not isinstance(aggregates, dict) or not aggregates:
        raise DatasetPreparationError(f"taksonomiversjonen mangler operasjonelle aggregater: {version}")
    for aggregate_name, members in aggregates.items():
        if (
            not isinstance(aggregate_name, str)
            or not aggregate_name.strip()
            or not isinstance(members, list)
            or not members
            or any(not isinstance(member, str) or not member.strip() for member in members)
            or len(set(members)) != len(members)
            or not set(members).issubset(class_names)
        ):
            raise DatasetPreparationError(f"taksonomiversjonen har ugyldige operasjonelle aggregater: {version}")
    if set(aggregates.get("FP", [])) != {"stikkledning", "retningsendring"}:
        raise DatasetPreparationError(f"taksonomiversjonen må definere FP som nøyaktig TK ∪ RE: {version}")
    policy = taxonomy.get("freezePolicy")
    if not isinstance(policy, dict):
        raise DatasetPreparationError(f"taksonomiversjonen mangler frysepolicy: {version}")
    return taxonomy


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
    video_id: str = ''
    video_sha256: str = ''
    original_group: str = ''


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


def _video_identity(entry: Any) -> tuple[str, str]:
    def field(snake, camel):
        return str(_value(entry, snake) or _value(entry, camel) or "").strip()
    video_id = field("video_id", "videoId").upper()
    sha = field("video_sha256", "videoSha256").lower()
    status = field("video_link_status", "videoLinkStatus")
    report = field("report_group", "reportGroup")
    if video_id and not re.fullmatch(r"V-[A-F0-9]{16}", video_id):
        raise DatasetPreparationError("ugyldig VideoID")
    if sha and not re.fullmatch(r"[a-f0-9]{64}", sha):
        raise DatasetPreparationError("ugyldig video-SHA-256")
    if status in ("ukjent", "mangler"):
        raise DatasetPreparationError("uavklart videoidentitet kan ikke brukes i datasett")
    if status and status not in ("entydig", "tvetydig"):
        raise DatasetPreparationError("ugyldig eller manglende videokobling")
    if (status or report) and (not video_id or not sha or not status):
        raise DatasetPreparationError("rapportpost mangler full videoidentitet")
    if status == "tvetydig" and _value(entry, "video_link_confirmed", _value(entry, "videoLinkConfirmed", False)) is not True:
        raise DatasetPreparationError("tvetydig videokobling mangler operatørbekreftelse")
    return video_id, sha


def _video_keys(record: ImageRecord) -> list[str]:
    return ([f"sha:{record.video_sha256}"] if record.video_sha256 else []) + (
        [f"id:{record.video_id}"] if record.video_id else []
    )


def _merge_video_groups(records: list[ImageRecord]) -> dict[str, str]:
    """Transitive grouping, matching app_server/video_identity.mjs."""
    parent = {r.group: r.group for r in records}
    owner: dict[str, str] = {}
    ids: dict[str, str] = {}
    shas: dict[str, str] = {}

    def find(group):
        while parent[group] != group:
            parent[group] = parent[parent[group]]
            group = parent[group]
        return group

    for record in records:
        vid, sha = record.video_id, record.video_sha256
        if vid and sha:
            if ids.get(vid, sha) != sha or shas.get(sha, vid) != vid:
                raise DatasetPreparationError("VideoID og SHA-256 er ikke 1:1")
            ids[vid], shas[sha] = sha, vid
        for key in _video_keys(record):
            first = owner.setdefault(key, record.group)
            a, b = find(first), find(record.group)
            if a != b:
                small, large = sorted((a, b))
                parent[large] = small
    aliases = {group: find(group) for group in sorted(parent)}
    for record in records:
        record.original_group = record.group
        record.group = aliases[record.group]
    return aliases


def _assert_video_split(by_split: dict[str, list[ImageRecord]]) -> None:
    seen: dict[str, str] = {}
    for split, records in by_split.items():
        for record in records:
            for key in _video_keys(record):
                if seen.setdefault(key, split) != split:
                    raise DatasetPreparationError("videolekkasje mellom datasplitter")


def _normalise_bbox(entry: Any, image: Image.Image) -> tuple[float, float, float, float]:
    bbox = _value(entry, "bbox")
    if bbox is None:
        raise DatasetPreparationError("positivt bilde mangler eksplisitt boks")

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


def _build_records(entries: Iterable[Any], training_classes: tuple[str, ...]) -> tuple[list[ImageRecord], Counter, Counter]:
    records: dict[str, ImageRecord] = {}
    skipped = Counter()
    unsupported = Counter()

    for index, entry in enumerate(entries):
        class_name = str(_value(entry, "observation_type", "") or "").strip()
        if class_name not in (*training_classes, "normal"):
            if class_name:
                unsupported[class_name] += 1
            continue
        if _value(entry, "verified", False) is not True:
            skipped["ikke_verifisert"] += 1
            continue

        if class_name == 'normal' and _value(entry, 'negative_confirmed', False) is not True:
            skipped['normal_ikke_eksplisitt_bekreftet'] += 1
            continue

        try:
            video_id, video_sha256 = _video_identity(entry)
            payload, image = _data_image(entry)
            digest = hashlib.sha256(payload).hexdigest()
            group = _group(entry)
            record = records.get(digest)
            if record is None:
                record = ImageRecord(digest=digest, image=image, group=group, annotations=[],
                                     video_id=video_id, video_sha256=video_sha256)
                records[digest] = record
            elif record.group != group:
                raise DatasetPreparationError(
                    f"identisk bilde er registrert i to grupper: {record.group!r} og {group!r}"
                )

            if ((record.video_id and video_id and record.video_id != video_id)
                    or (record.video_sha256 and video_sha256 and record.video_sha256 != video_sha256)):
                raise DatasetPreparationError("samme bilde har motstridende videoidentitet")
            record.video_id = record.video_id or video_id
            record.video_sha256 = record.video_sha256 or video_sha256

            if class_name == "normal":
                if record.annotations:
                    raise DatasetPreparationError("samme bilde er både normal og positivt funn")
                record.is_confirmed_negative = True
                continue

            if record.is_confirmed_negative:
                raise DatasetPreparationError("samme bilde er både normal og positivt funn")
            annotation = Annotation(class_name, _normalise_bbox(entry, image))
            if annotation not in record.annotations:
                record.annotations.append(annotation)
        except DatasetPreparationError as exc:
            raise DatasetPreparationError(f"oppføring {index}: {exc}") from exc

    return list(records.values()), skipped, unsupported


def _validate_distribution(
    records: list[ImageRecord], minimum_class_boxes: int, maximum_class_ratio: float,
    minimum_confirmed_negatives: int, seed: int, training_classes: tuple[str, ...],
) -> tuple[Counter, dict[str, list[ImageRecord]]]:
    class_counts = Counter(
        annotation.class_name for record in records for annotation in record.annotations
    )
    missing = {
        name: class_counts[name]
        for name in training_classes
        if class_counts[name] < minimum_class_boxes
    }
    if missing:
        detail = ", ".join(f"{name}={count}" for name, count in missing.items())
        raise DatasetPreparationError(
            f"for få verifiserte bokser (minimum {minimum_class_boxes} per klasse): {detail}"
        )

    smallest = min(class_counts[name] for name in training_classes)
    largest = max(class_counts[name] for name in training_classes)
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
        missing_classes = set(training_classes) - split_classes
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


def prepare_detection_dataset(
    entries: Iterable[Any],
    root: Path,
    *,
    taxonomy_version: str = TRAINING_TAXONOMY_VERSION,
    seed: int = 20260820,
    minimum_class_boxes: int | None = None,
    maximum_class_ratio: float | None = None,
    minimum_confirmed_negatives: int | None = None,
) -> dict[str, Any]:
    """Validate, merge, split, and write a clean versioned YOLO dataset."""
    taxonomy = training_taxonomy(taxonomy_version)
    training_classes = tuple(taxonomy["classMap"].values())
    class_to_id = {name: index for index, name in enumerate(training_classes)}
    freeze_policy = taxonomy["freezePolicy"]
    policy_minimum_boxes = int(freeze_policy["minBoxesPerClass"])
    policy_maximum_ratio = float(freeze_policy["maxClassRatio"])
    policy_minimum_negatives = int(freeze_policy["minConfirmedNegatives"])
    minimum_class_boxes = policy_minimum_boxes if minimum_class_boxes is None else minimum_class_boxes
    maximum_class_ratio = policy_maximum_ratio if maximum_class_ratio is None else maximum_class_ratio
    minimum_confirmed_negatives = policy_minimum_negatives if minimum_confirmed_negatives is None else minimum_confirmed_negatives

    if minimum_class_boxes < policy_minimum_boxes:
        raise DatasetPreparationError(
            f"minimum_class_boxes kan ikke være lavere enn taksonomiens frysekrav ({policy_minimum_boxes})"
        )
    if maximum_class_ratio < 1 or maximum_class_ratio > policy_maximum_ratio:
        raise DatasetPreparationError(
            f"maximum_class_ratio må være mellom 1 og taksonomiens frysekrav ({policy_maximum_ratio:g})"
        )
    if minimum_confirmed_negatives < policy_minimum_negatives:
        raise DatasetPreparationError(
            f"minimum_confirmed_negatives kan ikke være lavere enn taksonomiens frysekrav ({policy_minimum_negatives})"
        )

    records, skipped, unsupported = _build_records(entries, training_classes)
    aliases = _merge_video_groups(records)
    class_counts, by_split = _validate_distribution(
        records, minimum_class_boxes, maximum_class_ratio,
        minimum_confirmed_negatives, seed, training_classes,
    )

    _assert_video_split(by_split)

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
                f"{class_to_id[annotation.class_name]} "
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
                "inspection_group": record.original_group,
                "video_id": record.video_id,
                "video_sha256": record.video_sha256,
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
                for name in training_classes
            },
        }

    (root / "data.yaml").write_text(
        f"path: {root.resolve().as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        + "".join(f"  {index}: {name}\n" for index, name in enumerate(training_classes)),
        encoding="utf-8",
    )
    with (root / "split_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)

    summary = {
        "taxonomy_version": taxonomy_version,
        "split_seed": seed,
        "split_policy": "sha256(seed:inspection_group) 70/15/15",
        "group_aliases": aliases,
        "video_identity": {
            "imagesWithIdentity": sum(bool(_video_keys(r)) for r in records),
            "imagesWithoutIdentity": sum(not _video_keys(r) for r in records),
        },
        "classes": list(training_classes),
        "class_map": {str(index): name for index, name in enumerate(training_classes)},
        "evaluation_key_by_class": taxonomy["evaluationKeyByClass"],
        "operational_aggregates": taxonomy["operationalAggregates"],
        "freeze_policy": freeze_policy,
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


def prepare_tk_re_dataset(
    entries: Iterable[Any],
    root: Path,
    *,
    seed: int = 20260820,
    minimum_class_boxes: int = 20,
    maximum_class_ratio: float = 3.0,
    minimum_confirmed_negatives: int = 20,
) -> dict[str, Any]:
    """Backward-compatible wrapper for the original fp-tk-re-v1 pipeline."""
    return prepare_detection_dataset(
        entries,
        root,
        taxonomy_version=TRAINING_TAXONOMY_VERSION,
        seed=seed,
        minimum_class_boxes=minimum_class_boxes,
        maximum_class_ratio=maximum_class_ratio,
        minimum_confirmed_negatives=minimum_confirmed_negatives,
    )


def validate_frozen_manifest(summary: dict[str, Any], manifest: dict[str, Any], seed: int) -> None:
    """Prove that a Node-frozen manifest describes the Python-built dataset."""
    if not isinstance(manifest, dict):
        raise DatasetPreparationError("fryst splitmanifest mangler")
    taxonomy_version = str(summary.get("taxonomy_version") or "")
    taxonomy = training_taxonomy(taxonomy_version)
    training_classes = tuple(taxonomy["classMap"].values())
    if manifest.get("splitSeed") != seed:
        raise DatasetPreparationError("splitmanifestets split-seed samsvarer ikke med datasettbyggingen")
    if manifest.get("taxonomyVersion") != taxonomy_version:
        raise DatasetPreparationError("splitmanifestet og det eksporterte datasettet har ulik taksonomiversjon")

    class_map = manifest.get("classMap") or {}
    ordered_classes = [class_map.get(str(index), class_map.get(index)) for index in range(len(training_classes))]
    if ordered_classes != list(training_classes) or len(class_map) != len(training_classes):
        raise DatasetPreparationError("splitmanifestets klassekart samsvarer ikke med den versjonerte treningstaksonomien")
    if manifest.get("evaluationKeyByClass") != taxonomy.get("evaluationKeyByClass"):
        raise DatasetPreparationError("splitmanifestets evalueringsnøkler samsvarer ikke med den versjonerte taksonomien")
    if manifest.get("operationalAggregates") != taxonomy.get("operationalAggregates"):
        raise DatasetPreparationError("splitmanifestets operasjonelle aggregater samsvarer ikke med den versjonerte taksonomien")
    if manifest.get("freezePolicy") != taxonomy.get("freezePolicy"):
        raise DatasetPreparationError("splitmanifestets frysepolicy samsvarer ikke med den versjonerte taksonomien")
    if manifest.get("classCounts") != summary.get("class_counts"):
        raise DatasetPreparationError("splitmanifestets klassetall samsvarer ikke med eksporterte bokser")
    if manifest.get("confirmedNegatives") != summary.get("confirmed_negatives"):
        raise DatasetPreparationError("splitmanifestets normalbilder samsvarer ikke med eksporten")
    if manifest.get("groupSplit") != summary.get("group_split"):
        raise DatasetPreparationError("splitmanifestets inspeksjonsgrupper samsvarer ikke med eksporten")

    # Legacy frozen manifests may omit video metadata only when no identity exists.
    if (manifest.get("videoIdentity") is not None or summary.get("video_identity", {}).get("imagesWithIdentity", 0)):
        if manifest.get("videoIdentity") != summary.get("video_identity") or manifest.get("groupAliases") != summary.get("group_aliases"):
            raise DatasetPreparationError("splitmanifestets videoidentitet samsvarer ikke med eksporten")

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
