"""Eksplisitte porter før full ML-002-trening.

Ingen attestasjonsfil genereres av kode. De er menneskelige bekreftelser på
usikkerhet som ikke kan bevises fra den pseudonymiserte snapshoten.
"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any

from .preprocessing_identity import preprocessing_identity

class ReadinessBlocked(RuntimeError):
    pass


ATTESTATION_KINDS = {
    "overlay": "manual_overlay_audit",
    "groups": "physical_group_provenance",
    "source_hash": "source_hash_semantics",
    "mask_box": "manual_mask_box_review",
}


def _read_attestation(path_value: str | None, expected_kind: str, fingerprint: str, *, preprocessing_fingerprint: str | None = None, overlap: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path_value:
        return {"valid": False, "reason": "mangler"}
    path = Path(path_value).expanduser().resolve()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"valid": False, "reason": f"kan ikke lese JSON: {exc}", "path": str(path)}
    required = {"kind", "source_fingerprint", "approved_for_full_training", "reviewer", "reviewed_at"}
    if not isinstance(raw, dict) or not required.issubset(raw):
        return {"valid": False, "reason": f"mangler felter: {sorted(required)}", "path": str(path)}
    if raw["kind"] != expected_kind:
        return {"valid": False, "reason": f"kind må være {expected_kind}", "path": str(path)}
    if raw["source_fingerprint"] != fingerprint:
        return {"valid": False, "reason": "attestasjonen gjelder en annen kilde", "path": str(path)}
    if expected_kind in {"manual_overlay_audit", "manual_mask_box_review"} and raw.get("preprocessing_fingerprint") != preprocessing_fingerprint:
        return {"valid": False, "reason": "preprocessing-fingeravtrykket mangler eller gjelder en annen maskering/kjøretid", "path": str(path)}
    if raw["approved_for_full_training"] is not True:
        return {"valid": False, "reason": "approved_for_full_training er ikke true", "path": str(path)}
    if not isinstance(raw["reviewer"], str) or not raw["reviewer"].strip():
        return {"valid": False, "reason": "reviewer mangler", "path": str(path)}
    if not isinstance(raw["reviewed_at"], str) or not raw["reviewed_at"].strip():
        return {"valid": False, "reason": "reviewed_at mangler", "path": str(path)}
    if expected_kind == "source_hash_semantics" and not raw.get("accepted_manifest_file_hash_mode"):
        return {
            "valid": False,
            "reason": "source_hash-attestasjon må forklare accepted_manifest_file_hash_mode",
            "path": str(path),
        }
    if expected_kind == "manual_mask_box_review" and (not overlap
            or raw.get("overlap_fingerprint") != overlap["overlap_fingerprint"]
            or raw.get("review_scope") != "all_overlapping_boxes"
            or type(raw.get("reviewed_box_count")) is not int
            or raw["reviewed_box_count"] != overlap["candidate_count"]
            or not isinstance(raw.get("notes"), str) or not raw["notes"].strip()):
        return {"valid": False, "reason": "maskeboks-attestasjon må dokumentere alle overlappende bokser, riktig fingerprint og notater"}
    return {
        "valid": True,
        "path": str(path),
        "reviewer": raw["reviewer"],
        "reviewed_at": raw["reviewed_at"],
        "kind": raw["kind"],
    }


def _mask_box_attestation(path_value: str | None, fingerprint: str, preprocessing_fingerprint: str, overlap: dict[str, Any]) -> dict[str, Any]:
    return _read_attestation(path_value, ATTESTATION_KINDS["mask_box"], fingerprint,
                             preprocessing_fingerprint=preprocessing_fingerprint, overlap=overlap)


def _valid_overlap_report(overlap: Any, source_fingerprint: str, preprocessing_fingerprint: str, summary: dict[str, Any]) -> bool:
    if not isinstance(overlap, dict) or overlap.get("status") != "complete" or overlap.get("mask_enabled") is not True:
        return False
    if overlap.get("source_fingerprint") != source_fingerprint or overlap.get("preprocessing_fingerprint") != preprocessing_fingerprint:
        return False
    candidates = overlap.get("candidates")
    if not isinstance(candidates, list) or type(overlap.get("candidate_count")) is not int or overlap["candidate_count"] != len(candidates):
        return False
    try:
        expected_box_count = sum(summary["splits"][split]["boxes"] for split in ("train", "val", "test"))
        if type(overlap.get("box_count")) is not int or overlap["box_count"] != expected_box_count:
            return False
        evidence = {"schema_version": 1, "source_fingerprint": source_fingerprint,
                    "preprocessing_fingerprint": preprocessing_fingerprint, "candidates": candidates}
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        return overlap.get("schema_version") == 1 and overlap.get("overlap_fingerprint") == digest
    except (TypeError, KeyError, ValueError):
        return False


def source_hash_waiver_ok(image_source: dict[str, Any]) -> bool:
    """Avgjør om hash-semantikk-attestasjonen trygt kan DROPPES.

    Attestasjonen finnes for å dokumentere det kjente avviket mellom manifestets
    SHA-256 og de faktiske bildebytene. Den kan bare droppes dersom det ikke
    lenger finnes et avvik å attestere — altså når kilden gir bytes som er
    byte-identiske med manifestet.

    `image_source` kommer fra audit["image_source"] og har:
      - "mode": "canonical_manifest_originals" | "snapshot_files_as_is"
      - "actual_bytes_match_manifest": bool
      - "canonical_images_root": str | None

    Returner True når det er forsvarlig å droppe attestasjonen, ellers False
    (da legger porten på en blocker og full trening forblir stengt).

    Regel: waiveren nektes bare når auditen POSITIVT viser at bytene ikke
    matcher manifestet. Da finnes det et reelt provenanseavvik som fortsatt må
    attesteres, og et flagg alene får ikke slå porten av. Mangler feltet (eldre
    audit uten image_source) beholdes den eksisterende kontrakten «flagg av =
    ingen port».
    """
    return image_source.get("actual_bytes_match_manifest") is not False


def _statistical_failures(summary: dict[str, Any], minimums: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if summary["images"] < int(minimums.get("min_total_images", 0)):
        failures.append(f"bare {summary['images']} bilder, minimum er {minimums['min_total_images']}")
    for split, positive_key, group_key in (
        ("train", "min_positive_images_train_per_class", "min_groups_train"),
        ("val", "min_positive_images_val_per_class", "min_groups_val"),
        ("test", "min_positive_images_test_per_class", "min_groups_test"),
    ):
        details = summary["splits"][split]
        minimum_positive = int(minimums.get(positive_key, 0))
        for label, count in details["positive_images"].items():
            if count < minimum_positive:
                failures.append(f"{split}/{label}: {count} positive bilder, minimum er {minimum_positive}")
        minimum_groups = int(minimums.get(group_key, 0))
        if details["groups"] < minimum_groups:
            failures.append(f"{split}: {details['groups']} grupper, minimum er {minimum_groups}")
    if minimums.get("require_positive_multilabel_cooccurrence") and not summary["positive_multilabel_images"]:
        failures.append("ingen positive multilabel-samforekomster")
    return failures


def assess_readiness(
    config: dict[str, Any],
    audit: dict[str, Any],
    *,
    overlay_attestation: str | None = None,
    group_attestation: str | None = None,
    source_hash_attestation: str | None = None,
    mask_box_attestation: str | None = None,
    allow_insufficient_data: bool = False,
) -> dict[str, Any]:
    """Returner begrunnet status. Bare statistikk kan overstyres med flagg."""
    readiness = config.get("readiness", {})
    fingerprint = audit["source_fingerprint"]
    preprocessing = preprocessing_identity(config.get("preprocessing", {}))
    attestations = {
        "overlay": _read_attestation(overlay_attestation, ATTESTATION_KINDS["overlay"], fingerprint, preprocessing_fingerprint=preprocessing["fingerprint"]),
        "groups": _read_attestation(group_attestation, ATTESTATION_KINDS["groups"], fingerprint),
        "source_hash": _read_attestation(source_hash_attestation, ATTESTATION_KINDS["source_hash"], fingerprint),
    }
    blockers: list[str] = []
    hard_failures = audit["integrity"]["hard_failures"]
    for failure in hard_failures:
        if failure["kind"] == "manifest_file_sha256_provenance_mismatch" and attestations["source_hash"]["valid"]:
            continue
        blockers.append(f"integritet: {failure['kind']}")
    if readiness.get("require_manual_overlay_attestation", True) and not attestations["overlay"]["valid"]:
        blockers.append(f"overlegg-attestasjon: {attestations['overlay']['reason']}")
    if readiness.get("require_physical_group_attestation", True) and not attestations["groups"]["valid"]:
        blockers.append(f"fysisk-gruppe-attestasjon: {attestations['groups']['reason']}")
    if config.get("preprocessing", {}).get("overlay_mask", {}).get("enabled"):
        overlap = audit.get("mask_box_overlap")
        if not _valid_overlap_report(overlap, fingerprint, preprocessing["fingerprint"], audit["sample_summary"]):
            attestations["mask_box"] = {"valid": False, "reason": "boks/mask-audit mangler, er ufullstendig eller gjelder andre data/preprocessing"}
            blockers.append(f"maskeboks-audit: {attestations['mask_box']['reason']}")
        elif overlap["candidate_count"]:
            attestations["mask_box"] = _mask_box_attestation(mask_box_attestation, fingerprint, preprocessing["fingerprint"], overlap)
            if not attestations["mask_box"]["valid"]:
                blockers.append(f"maskeboks-attestasjon: {attestations['mask_box']['reason']}")
        else:
            attestations["mask_box"] = {"valid": True, "reason": "dokumentert null geometriske overlapp"}
    else:
        attestations["mask_box"] = {"valid": True, "reason": "maskering er deaktivert"}
    if readiness.get("require_source_hash_attestation", True):
        if not attestations["source_hash"]["valid"]:
            blockers.append(f"hash-semantikk-attestasjon: {attestations['source_hash']['reason']}")
    else:
        # Attestasjonen er eksplisitt slått av (sti A). Porten stoler ikke blindt
        # på flagget: den krever at auditen viser at gapet faktisk er lukket.
        image_source = audit.get("image_source", {})
        if not source_hash_waiver_ok(image_source):
            blockers.append(
                "hash-attestasjon er slått av, men provenansgapet er ikke dokumentert lukket "
                f"(mode={image_source.get('mode')!r}, bytes_match={image_source.get('actual_bytes_match_manifest')})"
            )

    statistical = _statistical_failures(audit["sample_summary"], readiness.get("minimums", {}))
    if statistical and not allow_insufficient_data:
        blockers.extend(f"statistikk: {reason}" for reason in statistical)
    return {
        "schema_version": 1,
        "source_fingerprint": fingerprint,
        "preprocessing_identity": preprocessing,
        "ready_for_full_training": not blockers,
        "blockers": blockers,
        "statistical_failures": statistical,
        "allow_insufficient_data_used": bool(allow_insufficient_data),
        "attestations": attestations,
        "note": "--allow-insufficient-data kan bare overstyre statistikk, aldri integritet eller manglende attestasjoner.",
    }


def require_full_readiness(status: dict[str, Any]) -> None:
    if not status["ready_for_full_training"]:
        details = "\n- ".join(status["blockers"])
        raise ReadinessBlocked(f"Full trening er blokkert av ML-002 readiness gate:\n- {details}")
