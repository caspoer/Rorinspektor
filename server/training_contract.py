"""Pure validation of frozen dataset provenance before a training task starts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dataset_preparation import DatasetPreparationError, training_taxonomy


@dataclass(frozen=True)
class TrainingContractError(ValueError):
    status_code: int
    detail: str

    def __str__(self) -> str:
        return self.detail


def validate_training_provenance(request: Any) -> tuple[str, str]:
    """Validate one request-like object without depending on FastAPI or Pydantic."""
    dataset_version_id = request.dataset_version_id.strip()
    fingerprint = request.dataset_fingerprint.strip().upper()
    fingerprint_hex = fingerprint.removeprefix("SHA256:")
    if request.dataset_status != "frozen":
        raise TrainingContractError(409, "Datasettversjonen er ikke fryst.")
    if not dataset_version_id:
        raise TrainingContractError(400, "Datasettversjon-ID mangler.")
    if not fingerprint.startswith("SHA256:") or len(fingerprint_hex) != 64 or any(
        character not in "0123456789ABCDEF" for character in fingerprint_hex
    ):
        raise TrainingContractError(400, "Datasettets SHA-256-fingeravtrykk er ugyldig.")
    try:
        taxonomy = training_taxonomy(request.taxonomy_version)
    except DatasetPreparationError as exc:
        raise TrainingContractError(409, str(exc)) from exc

    manifest = request.split_manifest
    if manifest.get("taxonomyVersion") != request.taxonomy_version:
        raise TrainingContractError(409, "Splitmanifestet og treningskallet har ulik taksonomiversjon.")
    if manifest.get("trainingSeed") != request.seed:
        raise TrainingContractError(409, "Splitmanifestet og treningskallet har ulik treningsseed.")
    if manifest.get("splitSeed") != request.split_seed:
        raise TrainingContractError(409, "Splitmanifestet og treningskallet har ulik split-seed.")

    class_map = manifest.get("classMap") or {}
    training_classes = list(taxonomy["classMap"].values())
    ordered_classes = [
        class_map.get(str(index), class_map.get(index))
        for index in range(len(training_classes))
    ]
    if ordered_classes != training_classes or len(class_map) != len(training_classes):
        raise TrainingContractError(409, "Splitmanifestets klassekart samsvarer ikke med treningstaksonomien.")
    if manifest.get("evaluationKeyByClass") != taxonomy.get("evaluationKeyByClass"):
        raise TrainingContractError(409, "Splitmanifestets evalueringsnøkler samsvarer ikke med treningstaksonomien.")
    if manifest.get("operationalAggregates") != taxonomy.get("operationalAggregates"):
        raise TrainingContractError(409, "Splitmanifestets operasjonelle aggregater samsvarer ikke med treningstaksonomien.")

    freeze_policy = taxonomy["freezePolicy"]
    if manifest.get("freezePolicy") != freeze_policy:
        raise TrainingContractError(409, "Splitmanifestets frysepolicy samsvarer ikke med treningstaksonomien.")
    requested_policy = {
        "minBoxesPerClass": request.minimum_class_boxes,
        "maxClassRatio": request.maximum_class_ratio,
        "minConfirmedNegatives": request.minimum_confirmed_negatives,
    }
    for key, value in requested_policy.items():
        if value != freeze_policy[key]:
            raise TrainingContractError(409, f"Treningskallet avviker fra fryst policy: {key}.")
    return dataset_version_id, fingerprint
