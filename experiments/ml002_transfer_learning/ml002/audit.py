"""Lokale data-/lekkasjekontroller for ML-002."""

from __future__ import annotations

import itertools
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from .core import SourceRead, file_sha256, summarize_samples
from .preprocessing_identity import preprocessing_identity


def _dct_matrix(size: int):
    import numpy as np

    frequencies = np.arange(size, dtype=np.float64)[:, None]
    positions = np.arange(size, dtype=np.float64)[None, :]
    matrix = np.cos((math.pi / size) * frequencies * (positions + 0.5))
    matrix[0, :] *= math.sqrt(1.0 / size)
    matrix[1:, :] *= math.sqrt(2.0 / size)
    return matrix


def perceptual_hash(image_path: str | Path, *, size: int = 32, low_frequency: int = 8) -> tuple[int, ...]:
    """DCT-pHash uten nettverk eller modellvekter; kandidatkontroll, ikke fasit."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - depends on local environment
        raise RuntimeError("pHash-audit trenger lokale Pillow og NumPy; ingenting installeres automatisk.") from exc
    with Image.open(image_path) as image:
        grayscale = image.convert("L").resize((size, size), Image.Resampling.LANCZOS)
        pixels = np.asarray(grayscale, dtype=np.float64)
    matrix = _dct_matrix(size)
    dct = matrix @ pixels @ matrix.T
    block = dct[:low_frequency, :low_frequency].copy()
    values = block.flatten()[1:]  # utelat DC-leddet
    median = float(np.median(values))
    return tuple(int(value > median) for value in block.flatten())


def hamming_distance(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    if len(left) != len(right):
        raise ValueError("Kan ikke sammenligne pHash med ulik størrelse")
    return sum(a != b for a, b in zip(left, right))


def _group_split_issues(source: SourceRead) -> list[dict[str, Any]]:
    occurrences: dict[str, set[str]] = defaultdict(set)
    for sample in source.samples:
        occurrences[sample.group].add(sample.split)
    return [
        {"group": group, "splits": sorted(splits)}
        for group, splits in sorted(occurrences.items())
        if len(splits) > 1
    ]


def _exact_duplicate_sets(source: SourceRead) -> list[dict[str, Any]]:
    by_hash: dict[str, list[Any]] = defaultdict(list)
    for sample in source.samples:
        by_hash[sample.actual_sha256].append(sample)
    duplicates: list[dict[str, Any]] = []
    for digest, samples in sorted(by_hash.items()):
        if len(samples) > 1:
            duplicates.append(
                {
                    "actual_sha256": digest,
                    "images": [sample.image_rel for sample in samples],
                    "splits": sorted({sample.split for sample in samples}),
                    "groups": sorted({sample.group for sample in samples}),
                    "cross_split": len({sample.split for sample in samples}) > 1,
                }
            )
    return duplicates


def _near_duplicate_candidates(
    source: SourceRead, threshold: int, decode_errors: list[dict[str, str]] | None = None
) -> list[dict[str, Any]]:
    """pHash-kandidater. Bilder som ikke kan dekodes stopper ikke auditen.

    Et ødelagt/avkortet bilde kan ha riktig filhash og likevel feile ved
    dekoding. Feilen legges i `decode_errors` (hvis gitt), bildet hoppes over i
    sammenligningen, og resten av auditen fortsetter slik at audit/readiness
    fortsatt skrives og feilen blir synlig som integritetsfeil.
    """
    hashes: dict[str, tuple[int, ...]] = {}
    for sample in source.samples:
        try:
            hashes[sample.image_rel] = perceptual_hash(sample.image_path)
        except (OSError, ValueError, SyntaxError) as exc:
            if decode_errors is not None:
                decode_errors.append({"image": sample.image_rel, "split": sample.split,
                                      "error": f"{type(exc).__name__}: {exc}"})
    readable = [sample for sample in source.samples if sample.image_rel in hashes]
    candidates: list[dict[str, Any]] = []
    for left, right in itertools.combinations(readable, 2):
        distance = hamming_distance(hashes[left.image_rel], hashes[right.image_rel])
        if distance <= threshold:
            candidates.append(
                {
                    "left": left.image_rel,
                    "right": right.image_rel,
                    "hamming_distance": distance,
                    "left_split": left.split,
                    "right_split": right.split,
                    "left_group": left.group,
                    "right_group": right.group,
                    "cross_split": left.split != right.split,
                    "same_group": left.group == right.group,
                    "classification": "near_duplicate_candidate_not_automatically_merged",
                }
            )
    return sorted(candidates, key=lambda item: (item["hamming_distance"], item["left"], item["right"]))


def _union_area(rectangles: list[tuple[float, float, float, float]]) -> float:
    """Areal av rektangelunion ved x-sveip; overlapp telles bare én gang."""
    x_edges = sorted({x for x0, _, x1, _ in rectangles for x in (x0, x1)})
    area = 0.0
    for left, right in zip(x_edges, x_edges[1:]):
        intervals = sorted((y0, y1) for x0, y0, x1, y1 in rectangles if x0 < right and x1 > left)
        if not intervals:
            continue
        low, high = intervals[0]
        y_length = 0.0
        for y0, y1 in intervals[1:]:
            if y0 > high:
                y_length += high - low
                low, high = y0, y1
            else:
                high = max(high, y1)
        area += (right - left) * (y_length + high - low)
    return area


def _mask_rectangles(preprocessing: dict[str, Any]) -> list[tuple[float, float, float, float]]:
    overlay = preprocessing.get("overlay_mask", {})
    if not overlay.get("enabled"):
        return []
    rectangles = overlay.get("rectangles", [])
    if not isinstance(rectangles, list):
        raise ValueError("Maskerektangler må være en liste")
    result = []
    for rectangle in rectangles:
        if not isinstance(rectangle, (list, tuple)) or len(rectangle) != 4:
            raise ValueError("Maskerektangel må ha fire koordinater")
        x0, y0, x1, y1 = (float(value) for value in rectangle)
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or not (0 <= x0 <= x1 <= 1 and 0 <= y0 <= y1 <= 1):
            raise ValueError("Ugyldige normaliserte maskerektangler")
        result.append((x0, y0, x1, y1))
    return result


def _box_mask_fraction(box: tuple[float, float, float, float], rectangles: list[tuple[float, float, float, float]]) -> float:
    """Brøkdel av YOLO-boksens areal innen maskenes geometriske union."""
    cx, cy, width, height = box
    left, top, right, bottom = cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2
    intersections = []
    for x0, y0, x1, y1 in rectangles:
        a, b, c, d = max(left, x0), max(top, y0), min(right, x1), min(bottom, y1)
        if a < c and b < d:
            intersections.append((a, b, c, d))
    return min(1.0, max(0.0, _union_area(intersections) / (width * height)))


def _pixel_mask_rectangles(rectangles: list[tuple[float, float, float, float]], width: int, height: int) -> list[tuple[float, float, float, float]]:
    """Gjenspeil ImageDraws avrunding og inkluderende sluttpiksel i dataset.py."""
    if width <= 0 or height <= 0:
        raise ValueError("Ugyldige bildedimensjoner")
    output = []
    for x0, y0, x1, y1 in rectangles:
        left = min(width, round(x0 * width))
        top = min(height, round(y0 * height))
        right = min(width, round(x1 * width) + 1)
        bottom = min(height, round(y1 * height) + 1)
        if left < right and top < bottom:
            output.append((left / width, top / height, right / width, bottom / height))
    return output


def audit_mask_box_overlap(config: dict[str, Any], source: SourceRead) -> dict[str, Any]:
    """Audit av alle labels mot masken; leser kun kilden og endrer aldri labels."""
    preprocessing = config.get("preprocessing", {})
    identity = preprocessing_identity(preprocessing)
    rectangles = _mask_rectangles(preprocessing)
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for sample in source.samples:
        label_path = source.source_root / "labels" / sample.split / f"{Path(sample.image_rel).stem}.txt"
        try:
            from PIL import Image
            if file_sha256(Path(sample.image_path)) != sample.actual_sha256:
                raise ValueError("bilde-hash endret etter innlesing")
            with Image.open(sample.image_path) as image:
                effective_rectangles = _pixel_mask_rectangles(rectangles, *image.size)
            if file_sha256(label_path) != sample.label_sha256:
                raise ValueError("label-hash endret etter innlesing")
            lines = label_path.read_text(encoding="utf-8").splitlines()
            count = 0
            for line_number, line in enumerate(lines, 1):
                if not line.strip():
                    continue
                tokens = line.split()
                if len(tokens) != 5:
                    raise ValueError(f"ugyldig YOLO-rad {line_number}")
                class_id = int(tokens[0])
                cx, cy, width, height = (float(value) for value in tokens[1:])
                if not 0 <= class_id < len(source.class_names) or not all(math.isfinite(v) for v in (cx, cy, width, height)) or not (0 <= cx <= 1 and 0 <= cy <= 1 and 0 < width <= 1 and 0 < height <= 1):
                    raise ValueError(f"ugyldig YOLO-klasse eller geometri på rad {line_number}")
                count += 1
                fraction = _box_mask_fraction((cx, cy, width, height), effective_rectangles)
                rows.append({"image": sample.image_rel, "split": sample.split, "group": sample.group,
                             "class_id": class_id, "class_name": source.class_names[class_id],
                             "label_line": line_number, "box_xywh": [cx, cy, width, height],
                             "overlap_fraction": fraction})
            if count != sample.box_count:
                raise ValueError(f"antall bokser {count} avviker fra manifest {sample.box_count}")
        except (OSError, UnicodeError, ValueError, TypeError) as exc:
            errors.append(f"{sample.image_rel}: {exc}")
    candidates = [row for row in rows if row["overlap_fraction"] > 0]
    summary = {}
    for split in ("train", "val", "test"):
        subset = [row for row in rows if row["split"] == split]
        selected = [row for row in subset if row["overlap_fraction"] > 0]
        summary[split] = {"boxes": len(subset), "overlapping_boxes": len(selected),
                          "overlapping_images": len({row["image"] for row in selected}),
                          "at_least_half_masked": sum(row["overlap_fraction"] >= 0.5 for row in selected),
                          "fully_masked": sum(row["overlap_fraction"] >= 1 - 1e-9 for row in selected)}
    summary_by_class = {}
    for class_name in source.class_names:
        subset = [row for row in rows if row["class_name"] == class_name]
        selected = [row for row in subset if row["overlap_fraction"] > 0]
        summary_by_class[class_name] = {"boxes": len(subset), "overlapping_boxes": len(selected),
                                        "overlapping_images": len({row["image"] for row in selected}),
                                        "at_least_half_masked": sum(row["overlap_fraction"] >= 0.5 for row in selected),
                                        "fully_masked": sum(row["overlap_fraction"] >= 1 - 1e-9 for row in selected)}
    evidence = {"schema_version": 1, "source_fingerprint": source.source_fingerprint,
                "preprocessing_fingerprint": identity["fingerprint"], "candidates": candidates}
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {**evidence, "overlap_fingerprint": digest, "status": "incomplete" if errors or not source.samples or source.errors else "complete",
            "mask_enabled": bool(preprocessing.get("overlay_mask", {}).get("enabled")),
            "box_count": len(rows), "candidate_count": len(candidates), "summary_by_split": summary, "summary_by_class": summary_by_class,
            "errors": errors, "interpretation": "Geometrisk boks/mask-union med ImageDraws avrundede "
            "pikseldekning før resize; ikke visuell fasit. Alle kandidater må vurderes av fagperson."}


def run_audit(config: dict[str, Any], source: SourceRead) -> dict[str, Any]:
    integrity = config["integrity"]
    group_collisions = _group_split_issues(source)
    exact_duplicates = _exact_duplicate_sets(source)
    threshold = int(integrity["near_duplicate_hamming_threshold"])
    decode_errors: list[dict[str, str]] = []
    near_duplicates = _near_duplicate_candidates(source, threshold, decode_errors)

    cross_split_exact = [item for item in exact_duplicates if item["cross_split"]]
    cross_split_near = [item for item in near_duplicates if item["cross_split"]]
    hard_failures: list[dict[str, Any]] = []
    if source.errors:
        hard_failures.append({"kind": "source_structure_or_label", "count": len(source.errors)})
    if decode_errors:
        hard_failures.append({"kind": "image_decode_failure", "count": len(decode_errors),
                              "note": "Bildet har lest filhash, men kan ikke dekodes; nesten-duplikatkontrollen er ufullstendig."})
    if group_collisions:
        hard_failures.append({"kind": "group_cross_split", "count": len(group_collisions)})
    if integrity.get("fail_on_cross_split_exact_duplicates", True) and cross_split_exact:
        hard_failures.append({"kind": "exact_duplicate_cross_split", "count": len(cross_split_exact)})
    if integrity.get("fail_on_cross_split_near_duplicates", True) and cross_split_near:
        hard_failures.append({"kind": "near_duplicate_candidate_cross_split", "count": len(cross_split_near)})
    if integrity.get("require_manifest_sha256_match_for_full_training", True) and source.hash_mismatches:
        hard_failures.append(
            {
                "kind": "manifest_file_sha256_provenance_mismatch",
                "count": len(source.hash_mismatches),
                "note": "Hver mismatch må dokumenteres med godkjent hash-semantikk før full trening.",
            }
        )

    overlay = config.get("preprocessing", {}).get("overlay_mask", {})
    mask_box_audit = audit_mask_box_overlap(config, source)
    return {
        "schema_version": 1,
        "source_root": str(source.source_root),
        "source_fingerprint": source.source_fingerprint,
        "image_source": {
            # Hvor bildebytene faktisk kommer fra. Ved kanonisk kilde er filene
            # byte-identiske med manifestet, så provenansgapet er lukket uten
            # attestasjon.
            "mode": "canonical_manifest_originals" if source.canonical_image_source else "snapshot_files_as_is",
            "canonical_images_root": source.canonical_image_source,
            "actual_bytes_match_manifest": not source.hash_mismatches,
        },
        "sample_summary": summarize_samples(source.samples, source.class_names),
        "integrity": {
            # Dry-run kan fortsette for å gjøre avvik synlig, men dette er ikke
            # det samme som en bestått integritetsport.
            "dry_run_allowed": not source.errors and not group_collisions and not cross_split_exact and not cross_split_near,
            "passed_without_human_attestations": not hard_failures,
            "hard_failures": hard_failures,
            "source_errors": source.errors,
            "image_decode_errors": decode_errors,
            "group_cross_split": group_collisions,
            "actual_file_sha256_duplicate_sets": exact_duplicates,
            "manifest_sha256_mismatches": source.hash_mismatches,
        },
        "near_duplicate_audit": {
            "method": "local_dct_phash_32x32_low_frequency_8x8",
            "hamming_threshold": threshold,
            "candidate_count": len(near_duplicates),
            "candidates": near_duplicates,
            "interpretation": "Kandidater må vurderes manuelt; de er ikke automatisk duplikater.",
        },
        "mask_box_overlap": mask_box_audit,
        "overlay_leakage_assessment": {
            "status": "unknown_no_local_ocr_or_manual_attestation",
            "claim": "Denne auditten hevder ikke at observasjonskodeoverlegg er fraværende.",
            "mitigation": ("samme konfigurerte toppmaskering brukes for train, val og test"
                           if overlay.get("enabled") else "toppmaskering er ikke aktivert"),
            "masking_enabled": bool(overlay.get("enabled")),
            "normalized_rectangles": overlay.get("rectangles", []),
            "full_training_requires_manual_overlay_attestation": bool(
                config.get("readiness", {}).get("require_manual_overlay_attestation", True)
            ),
        },
        "physical_group_provenance": {
            "status": "unverified_from_pseudonymized_snapshot",
            "claim": "group-feltets splitisolasjon er kontrollert, men fysisk rør/inspeksjon er ikke bevist.",
            "full_training_requires_manual_group_attestation": bool(
                config.get("readiness", {}).get("require_physical_group_attestation", True)
            ),
        },
    }
