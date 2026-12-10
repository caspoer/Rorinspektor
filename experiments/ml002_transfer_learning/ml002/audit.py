"""Lokale data-/lekkasjekontroller for ML-002."""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from .core import SourceRead, summarize_samples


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


def _near_duplicate_candidates(source: SourceRead, threshold: int) -> list[dict[str, Any]]:
    hashes = {sample.image_rel: perceptual_hash(sample.image_path) for sample in source.samples}
    candidates: list[dict[str, Any]] = []
    for left, right in itertools.combinations(source.samples, 2):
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


def run_audit(config: dict[str, Any], source: SourceRead) -> dict[str, Any]:
    integrity = config["integrity"]
    group_collisions = _group_split_issues(source)
    exact_duplicates = _exact_duplicate_sets(source)
    threshold = int(integrity["near_duplicate_hamming_threshold"])
    near_duplicates = _near_duplicate_candidates(source, threshold)

    cross_split_exact = [item for item in exact_duplicates if item["cross_split"]]
    cross_split_near = [item for item in near_duplicates if item["cross_split"]]
    hard_failures: list[dict[str, Any]] = []
    if source.errors:
        hard_failures.append({"kind": "source_structure_or_label", "count": len(source.errors)})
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
