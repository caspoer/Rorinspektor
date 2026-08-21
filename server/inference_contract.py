import hashlib
import json
import math
from pathlib import Path


class InferenceContractError(RuntimeError):
    """Raised when an operational model is not safe to load."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _require_mapping(value, field_name: str) -> dict:
    if not isinstance(value, dict):
        raise InferenceContractError(f"{field_name} må være et objekt")
    return value


def _normalize_class_map(value) -> dict[int, str]:
    raw = _require_mapping(value, "model.classMap")
    normalized = {}
    for raw_id, raw_name in raw.items():
        try:
            class_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise InferenceContractError("model.classMap har en ugyldig klasse-ID") from exc
        if str(class_id) != str(raw_id):
            raise InferenceContractError("model.classMap må bruke kanoniske numeriske ID-er")
        name = str(raw_name).strip()
        if not name:
            raise InferenceContractError("model.classMap inneholder et tomt klassenavn")
        normalized[class_id] = name

    if not normalized or sorted(normalized) != list(range(len(normalized))):
        raise InferenceContractError("model.classMap må ha sammenhengende ID-er fra 0")
    if len(set(normalized.values())) != len(normalized):
        raise InferenceContractError("model.classMap inneholder dupliserte klassenavn")
    return normalized


def _normalize_aggregates(value, class_names: set[str]) -> dict[str, list[str]]:
    raw = _require_mapping(value, "inference.operationalAggregates")
    normalized = {}
    for raw_name, raw_members in raw.items():
        name = str(raw_name).strip()
        if not name or not isinstance(raw_members, list) or not raw_members:
            raise InferenceContractError("operasjonelle aggregater må ha navn og medlemmer")
        members = [str(member).strip() for member in raw_members]
        if any(not member for member in members) or len(set(members)) != len(members):
            raise InferenceContractError(f"aggregatet {name} har ugyldige medlemmer")
        unknown = sorted(set(members) - class_names)
        if unknown:
            raise InferenceContractError(
                f"aggregatet {name} viser til ukjente klasser: {', '.join(unknown)}"
            )
        normalized[name] = members

    expected_fp = {"stikkledning", "retningsendring"}
    if set(normalized.get("FP", [])) != expected_fp:
        raise InferenceContractError("FP må være nøyaktig TK ∪ RE")
    return normalized


def load_inference_contract(weights_path: Path, contract_path: Path) -> dict:
    weights_path = Path(weights_path)
    contract_path = Path(contract_path)
    if not weights_path.is_file():
        raise InferenceContractError("aktiv modellfil finnes ikke")
    if not contract_path.is_file():
        raise InferenceContractError("modellkontrakt finnes ikke")

    try:
        payload = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InferenceContractError("modellkontrakten kan ikke leses") from exc

    if payload.get("schemaVersion") != 1:
        raise InferenceContractError("modellkontrakten har ukjent schemaVersion")
    if payload.get("status") != "approved":
        raise InferenceContractError("modellen er ikke godkjent for operasjonell bruk")

    model = _require_mapping(payload.get("model"), "model")
    taxonomy_version = str(model.get("taxonomyVersion", "")).strip()
    if not taxonomy_version:
        raise InferenceContractError("model.taxonomyVersion mangler")
    class_map = _normalize_class_map(model.get("classMap"))

    expected_hash = str(model.get("weightsSha256", "")).strip().upper()
    if len(expected_hash) != 64 or any(character not in "0123456789ABCDEF" for character in expected_hash):
        raise InferenceContractError("model.weightsSha256 er ugyldig")
    actual_hash = sha256_file(weights_path)
    if actual_hash != expected_hash:
        raise InferenceContractError("modellfilens SHA-256 samsvarer ikke med kontrakten")

    inference = _require_mapping(payload.get("inference"), "inference")
    try:
        threshold = float(inference.get("validationThreshold"))
    except (TypeError, ValueError) as exc:
        raise InferenceContractError("inference.validationThreshold er ugyldig") from exc
    if not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise InferenceContractError("inference.validationThreshold må være i intervallet (0, 1]")

    selection = _require_mapping(inference.get("thresholdSelection"), "inference.thresholdSelection")
    if selection.get("split") != "validation" or selection.get("frozen") is not True:
        raise InferenceContractError("offisiell terskel må være fryst og valgt på valideringssettet")
    if selection.get("diagnosticOnly") is not True:
        raise InferenceContractError("lavterskelkjøring må være markert som kun diagnostisk")
    try:
        diagnostic_threshold = float(selection.get("diagnosticThreshold"))
    except (TypeError, ValueError) as exc:
        raise InferenceContractError("diagnostisk terskel er ugyldig") from exc
    if not math.isfinite(diagnostic_threshold) or not 0 < diagnostic_threshold < threshold:
        raise InferenceContractError("diagnostisk terskel må være lavere enn offisiell terskel")

    aggregates = _normalize_aggregates(
        inference.get("operationalAggregates"), set(class_map.values())
    )
    return {
        "schemaVersion": 1,
        "status": "approved",
        "taxonomyVersion": taxonomy_version,
        "classMap": class_map,
        "weightsSha256": actual_hash,
        "validationThreshold": threshold,
        "diagnosticThreshold": diagnostic_threshold,
        "operationalAggregates": aggregates,
    }


def validate_model_names(model_names, class_map: dict[int, str]) -> None:
    if isinstance(model_names, dict):
        try:
            normalized = {int(class_id): str(name) for class_id, name in model_names.items()}
        except (TypeError, ValueError) as exc:
            raise InferenceContractError("modellens innebygde klassekart er ugyldig") from exc
    elif isinstance(model_names, (list, tuple)):
        normalized = {class_id: str(name) for class_id, name in enumerate(model_names)}
    else:
        raise InferenceContractError("modellen mangler et lesbart klassekart")
    if normalized != class_map:
        raise InferenceContractError("modellens innebygde klassekart avviker fra kontrakten")


def operational_classes_for(class_name: str, aggregates: dict[str, list[str]]) -> list[str]:
    return [aggregate for aggregate, members in aggregates.items() if class_name in members]
