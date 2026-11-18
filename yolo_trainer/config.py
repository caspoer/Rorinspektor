"""Felles konfigurasjon, stier og taksonomikontrakt.

Taksonomien leses fra ``server/dataset_taxonomies.json`` slik at Node-appen,
inferensserveren og treningsserveren deler samme fryste kontrakt. Denne
modulen importerer bevisst ikke ultralytics/torch; serverprosessen skal kunne
kjøre uten GPU-avhengighetene installert.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent

TAXONOMY_CONTRACT_PATH = Path(
    os.environ.get(
        "YOLO_TRAINER_TAXONOMY_CONTRACT",
        str(REPO_ROOT / "server" / "dataset_taxonomies.json"),
    )
)
WORKSPACE_DIR = Path(
    os.environ.get("YOLO_TRAINER_WORKSPACE", str(PACKAGE_DIR / "workspace"))
).resolve()
DEFAULT_TAXONOMY_VERSION = os.environ.get(
    "YOLO_TRAINER_TAXONOMY", "pipe-findings-v2-draft"
)
DEFAULT_MODEL_PATH = Path(
    os.environ.get("YOLO_TRAINER_MODEL", str(REPO_ROOT / "yolo26n.pt"))
)
TRAINER_TOKEN = os.environ.get("YOLO_TRAINER_TOKEN", "").strip()
API_HOST = os.environ.get("YOLO_TRAINER_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("YOLO_TRAINER_PORT", "8010"))

VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".wmv"}
FRAME_SUFFIXES = {".jpg", ".jpeg", ".png"}
LABEL_DECIMALS = 8


class TrainerError(Exception):
    """Feil som kan oversettes direkte til en HTTP-respons."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def workspace() -> Path:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_DIR


def frames_root() -> Path:
    path = workspace() / "frames"
    path.mkdir(parents=True, exist_ok=True)
    return path


def projects_root() -> Path:
    path = workspace() / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def datasets_root() -> Path:
    path = workspace() / "datasets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def runs_root() -> Path:
    path = workspace() / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def videos_manifest_path() -> Path:
    return workspace() / "videos.jsonl"


def load_contract() -> dict[str, Any]:
    if not TAXONOMY_CONTRACT_PATH.is_file():
        raise TrainerError(
            500,
            f"Fant ikke taksonomikontrakten: {TAXONOMY_CONTRACT_PATH}",
        )
    try:
        contract = read_json(TAXONOMY_CONTRACT_PATH)
    except json.JSONDecodeError as exc:
        raise TrainerError(500, f"Taksonomikontrakten er ugyldig JSON: {exc}") from exc
    if not isinstance(contract.get("taxonomies"), dict):
        raise TrainerError(500, "Taksonomikontrakten mangler 'taxonomies'.")
    return contract


def load_taxonomy(version: str | None = None) -> dict[str, Any]:
    resolved = (version or DEFAULT_TAXONOMY_VERSION).strip()
    contract = load_contract()
    taxonomy = contract["taxonomies"].get(resolved)
    if taxonomy is None:
        raise TrainerError(400, f"Ukjent taksonomiversjon: {resolved}")
    if not taxonomy.get("trainingSupported"):
        raise TrainerError(409, f"Taksonomien {resolved} støtter ikke trening.")
    class_map = taxonomy.get("classMap") or {}
    if not class_map:
        raise TrainerError(500, f"Taksonomien {resolved} mangler klassekart.")
    indices = sorted(int(key) for key in class_map)
    if indices != list(range(len(indices))):
        raise TrainerError(
            500,
            f"Taksonomien {resolved} har ikke sammenhengende klasseindekser fra 0.",
        )
    return {"version": resolved, **taxonomy}


def class_names(taxonomy: dict[str, Any]) -> list[str]:
    class_map = taxonomy["classMap"]
    return [class_map[str(index)] for index in range(len(class_map))]


def class_map_int(taxonomy: dict[str, Any]) -> dict[int, str]:
    return {int(key): value for key, value in taxonomy["classMap"].items()}


def freeze_policy(taxonomy: dict[str, Any]) -> dict[str, Any]:
    policy = taxonomy.get("freezePolicy")
    if not isinstance(policy, dict):
        raise TrainerError(
            500, f"Taksonomien {taxonomy['version']} mangler frysepolicy."
        )
    return policy


def manifest_for_dataset(taxonomy: dict[str, Any]) -> dict[str, Any]:
    """Feltene Node-appen og `server/training_contract.py` forventer."""
    return {
        "taxonomyVersion": taxonomy["version"],
        "classMap": {str(key): value for key, value in class_map_int(taxonomy).items()},
        "evaluationKeyByClass": taxonomy.get("evaluationKeyByClass") or {},
        "operationalAggregates": taxonomy.get("operationalAggregates") or {},
        "freezePolicy": freeze_policy(taxonomy),
    }
