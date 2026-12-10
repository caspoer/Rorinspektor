"""Kildeinnlesing og konfigurasjon for ML-002."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]


class SourceStructureError(RuntimeError):
    """Kilden kan ikke brukes engang til en read-only audit."""


def load_config(config_path: str | Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - depends on local environment
        raise RuntimeError("PyYAML mangler; ML-002 installerer aldri pakker automatisk.") from exc
    path = Path(config_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Fant ikke config: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise ValueError("ML-002 krever et YAML-objekt med schema_version: 1")
    source_root = (path.parent / raw.get("source", {}).get("root", "")).resolve()
    if not source_root.is_dir():
        raise SourceStructureError(f"Kildemappen finnes ikke: {source_root}")
    raw["_config_path"] = str(path)
    raw["_source_root"] = str(source_root)
    # Valgfri content-addressed originalpool. Når den er satt, henter ML-002
    # bildebytene fra manifest-byte-identiske originaler (nøkkel = sha256),
    # mens snapshoten fortsatt er autoritet for manifest, labels og grupper.
    canonical_rel = raw.get("source", {}).get("canonical_images_root")
    if canonical_rel:
        canonical_root = (path.parent / canonical_rel).resolve()
        if not canonical_root.is_dir():
            raise SourceStructureError(f"Kanonisk bildemappe finnes ikke: {canonical_root}")
        raw["_canonical_images_root"] = str(canonical_root)
    return raw


def safe_output_path(output: str | Path) -> Path:
    """Tillat bare avledede outputs under ML-002-roten."""
    candidate = Path(output).resolve()
    try:
        candidate.relative_to(EXPERIMENT_ROOT)
    except ValueError as exc:
        raise ValueError(f"Output må ligge under {EXPERIMENT_ROOT}, ikke {candidate}") from exc
    return candidate


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def index_images_by_sha256(root: Path) -> dict[str, Path]:
    """Innholdsadressert register over en originalpool: sha256 -> filsti.

    Lik byte gir lik hash, så en kollisjon betyr identisk innhold; vi beholder
    den første (sorterte) stien. Registret brukes til å la manifestets sha256
    peke på den byte-identiske originalen uten å kopiere noen fil.
    """
    index: dict[str, Path] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            index.setdefault(file_sha256(path), path)
    return index


def bool_from_csv(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "ja"}


@dataclass(frozen=True)
class Sample:
    image_rel: str
    image_path: str
    split: str
    group: str
    expected_sha256: str
    actual_sha256: str
    label_sha256: str
    manifest_class_names: tuple[str, ...]
    labels: tuple[int, ...]
    box_count: int
    confirmed_negative: bool

    def as_json(self, class_names: list[str]) -> dict[str, Any]:
        item = asdict(self)
        item["labels"] = {name: int(self.labels[index]) for index, name in enumerate(class_names)}
        return item


@dataclass
class SourceRead:
    samples: list[Sample]
    class_names: list[str]
    source_root: Path
    errors: list[str]
    hash_mismatches: list[dict[str, str]]
    canonical_image_source: str | None = None

    @property
    def source_fingerprint(self) -> str:
        """Stable fingerprint for all source semantics used by ML-002.

        This fingerprint is deliberately broader than an image-byte digest: it
        namespaces caches and binds manual readiness attestations.  A label,
        split, group, class-taxonomy, confirmed-negative or manifest-hash
        change must therefore invalidate an old cache/attestation.  Paths are
        stored relative to the source root and the JSON representation is
        canonical, so host-specific absolute paths do not affect it.
        """
        payload = {
            "schema": "ml002-source-fingerprint-v2",
            "class_names": list(self.class_names),
            "samples": [
                {
                    "image_rel": item.image_rel,
                    "actual_sha256": item.actual_sha256,
                    "manifest_sha256": item.expected_sha256,
                    "label_sha256": item.label_sha256,
                    "manifest_class_names": list(item.manifest_class_names),
                    "split": item.split,
                    "group": item.group,
                    "labels": list(item.labels),
                    "box_count": item.box_count,
                    "confirmed_negative": item.confirmed_negative,
                }
                for item in sorted(self.samples, key=lambda row: row.image_rel)
            ],
        }
        canonical = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_yolo_labels(
    label_path: Path, class_count: int
) -> tuple[tuple[int, ...], tuple[int, ...], int, list[str]]:
    flags = [0] * class_count
    class_ids: list[int] = []
    problems: list[str] = []
    box_count = 0
    for line_no, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        tokens = line.split()
        if len(tokens) != 5:
            problems.append(f"{label_path}:{line_no}: forventet 5 YOLO-felt, fikk {len(tokens)}")
            continue
        try:
            class_id = int(tokens[0])
            x, y, width, height = (float(token) for token in tokens[1:])
        except ValueError:
            problems.append(f"{label_path}:{line_no}: ugyldig tall i YOLO-label")
            continue
        if class_id < 0 or class_id >= class_count:
            problems.append(f"{label_path}:{line_no}: ukjent klasse-ID {class_id}")
            continue
        if not all(math.isfinite(value) for value in (x, y, width, height)):
            problems.append(f"{label_path}:{line_no}: ikke-endelig YOLO-geometri")
            continue
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < width <= 1 and 0 < height <= 1):
            problems.append(f"{label_path}:{line_no}: YOLO-geometri utenfor normalisert område")
            continue
        flags[class_id] = 1
        class_ids.append(class_id)
        box_count += 1
    return tuple(flags), tuple(class_ids), box_count, problems


def _parse_manifest_classes(value: Any, class_names: list[str], row_index: int) -> tuple[tuple[str, ...], list[str]]:
    """Canonicalize the semicolon-separated manifest class multiset.

    The existing snapshot records one entry per bounding box (so duplicates are
    meaningful).  We preserve that multiplicity and compare it with the valid
    YOLO class IDs, while treating YOLO as the source of image-level labels.
    """
    raw = "" if value is None else str(value).strip()
    if not raw:
        return (), []
    tokens = [token.strip() for token in raw.split(";")]
    problems = [f"manifest rad {row_index}: tom klasse i classes-felt" for token in tokens if not token]
    names = [token for token in tokens if token]
    unknown = sorted({name for name in names if name not in class_names})
    problems.extend(f"manifest rad {row_index}: ukjent klasse i classes-felt: {name}" for name in unknown)
    return tuple(sorted(names)), problems


def read_source(config: dict[str, Any]) -> SourceRead:
    """Les manifest og labels; hash-avvik beholdes synlig i audit-resultatet."""
    source_root = Path(config["_source_root"])
    source = config["source"]
    class_names = list(source["labels"])
    expected_ids = {name: index for index, name in enumerate(class_names)}
    if source.get("class_ids") != expected_ids:
        raise SourceStructureError(
            f"class_ids må svare til labels-rekkefølgen {expected_ids}; fikk {source.get('class_ids')}"
        )
    manifest = source_root / source["split_manifest"]
    if not manifest.is_file():
        raise SourceStructureError(f"Splitmanifest mangler: {manifest}")

    canonical_root = config.get("_canonical_images_root")
    canonical_index = index_images_by_sha256(Path(canonical_root)) if canonical_root else None

    errors: list[str] = []
    hash_mismatches: list[dict[str, str]] = []
    samples: list[Sample] = []
    seen_images: set[str] = set()
    expected_columns = {"image", "sha256", "group", "split", "box_count", "classes", "confirmed_negative"}
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not expected_columns.issubset(reader.fieldnames):
            raise SourceStructureError(
                f"Manifest har ikke forventede kolonner {sorted(expected_columns)}: {reader.fieldnames}"
            )
        rows = list(reader)
    if not rows:
        raise SourceStructureError("Splitmanifestet er tomt")

    for row_index, row in enumerate(rows, start=2):
        image_rel = (row.get("image") or "").replace("\\", "/")
        split = (row.get("split") or "").strip()
        group = (row.get("group") or "").strip()
        expected_sha = (row.get("sha256") or "").strip().lower()
        if image_rel in seen_images:
            errors.append(f"manifest rad {row_index}: duplikat image-felt {image_rel}")
            continue
        seen_images.add(image_rel)
        if split not in {"train", "val", "test"}:
            errors.append(f"manifest rad {row_index}: ukjent split {split!r}")
            continue
        if not group:
            errors.append(f"manifest rad {row_index}: tom group")
            continue
        if len(expected_sha) != 64 or any(char not in "0123456789abcdef" for char in expected_sha):
            errors.append(f"manifest rad {row_index}: ugyldig sha256")
            continue
        label_path = source_root / "labels" / split / f"{Path(image_rel).stem}.txt"
        if canonical_index is not None:
            # Hent den byte-identiske originalen via manifestets sha256.
            resolved = canonical_index.get(expected_sha)
            if resolved is None:
                errors.append(f"manifest rad {row_index}: kanonisk original mangler for sha256 {expected_sha}")
                continue
            image_path = resolved
        else:
            image_path = source_root / image_rel
            if not image_path.is_file():
                errors.append(f"manifest rad {row_index}: bilde mangler: {image_path}")
                continue
        if not label_path.is_file():
            errors.append(f"manifest rad {row_index}: label mangler: {label_path}")
            continue
        label_sha = file_sha256(label_path)
        labels, yolo_class_ids, box_count, label_errors = _parse_yolo_labels(label_path, len(class_names))
        errors.extend(label_errors)
        manifest_class_names, manifest_class_errors = _parse_manifest_classes(
            row.get("classes"), class_names, row_index
        )
        errors.extend(manifest_class_errors)
        yolo_class_names = tuple(sorted(class_names[class_id] for class_id in yolo_class_ids))
        if manifest_class_names != yolo_class_names:
            errors.append(
                f"manifest rad {row_index}: classes {list(manifest_class_names)} avviker fra "
                f"YOLO-klasser {list(yolo_class_names)}"
            )
        try:
            expected_box_count = int(row.get("box_count") or "")
        except ValueError:
            expected_box_count = -1
            errors.append(f"manifest rad {row_index}: ugyldig box_count")
        if expected_box_count != box_count:
            errors.append(f"manifest rad {row_index}: box_count {expected_box_count} avviker fra label {box_count}")
        confirmed_negative = bool_from_csv(row.get("confirmed_negative"))
        if confirmed_negative and any(labels):
            errors.append(f"manifest rad {row_index}: bekreftet negativ har positive YOLO-labels")
        if not confirmed_negative and not any(labels):
            errors.append(f"manifest rad {row_index}: tom label uten confirmed_negative")
        actual_sha = file_sha256(image_path)
        if actual_sha != expected_sha:
            hash_mismatches.append({"image": image_rel, "expected": expected_sha, "actual": actual_sha})
        samples.append(
            Sample(
                image_rel,
                str(image_path),
                split,
                group,
                expected_sha,
                actual_sha,
                label_sha,
                manifest_class_names,
                labels,
                box_count,
                confirmed_negative,
            )
        )
    return SourceRead(samples, class_names, source_root, errors, hash_mismatches, canonical_root)


def summarize_samples(samples: Iterable[Sample], class_names: list[str]) -> dict[str, Any]:
    rows = list(samples)
    by_split: dict[str, list[Sample]] = defaultdict(list)
    for row in rows:
        by_split[row.split].append(row)
    summary: dict[str, Any] = {"images": len(rows), "classes": class_names, "splits": {}}
    for split in ("train", "val", "test"):
        split_rows = by_split.get(split, [])
        summary["splits"][split] = {
            "images": len(split_rows),
            "groups": len({row.group for row in split_rows}),
            "positive_images": {name: sum(row.labels[index] for row in split_rows) for index, name in enumerate(class_names)},
            "confirmed_negatives": sum(row.confirmed_negative for row in split_rows),
            "boxes": sum(row.box_count for row in split_rows),
        }
    summary["positive_multilabel_images"] = sum(sum(row.labels) > 1 for row in rows)
    return summary


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_manifest(path: Path, source: SourceRead) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        for sample in source.samples:
            handle.write(json.dumps(sample.as_json(source.class_names), ensure_ascii=False, sort_keys=True) + "\n")


def copy_config_snapshot(config: dict[str, Any], output: Path) -> None:
    path = output / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(Path(config["_config_path"]).read_text(encoding="utf-8"), encoding="utf-8")
