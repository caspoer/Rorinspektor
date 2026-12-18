import os
import io
import math
import base64
import json
import shutil
import tempfile
import threading
import time
from typing import List, Optional
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from dataset_preparation import (
    prepare_detection_dataset,
    training_taxonomy,
    validate_frozen_manifest,
)
from candidate_evaluation import evaluate_candidate_run
from inference_contract import (
    InferenceContractError,
    load_inference_contract,
    operational_classes_for,
    sha256_file,
    validate_model_names,
)
from training_contract import TrainingContractError, validate_training_provenance

app = FastAPI(title="RÃ¸rinspektÃ¸r YOLO Server")

# Alle modell- og treningsfiler skal være knyttet til servermappen, ikke til
# mappen brukeren tilfeldigvis stod i da start_server.bat ble kjørt.
SERVER_DIR = Path(__file__).resolve().parent
YOLO_MODEL_PATH = Path(
    os.environ.get("YOLO_MODEL_PATH", str(SERVER_DIR / "best.pt"))
).expanduser()
YOLO_MODEL_CONTRACT_PATH = Path(
    os.environ.get("YOLO_MODEL_CONTRACT_PATH", str(SERVER_DIR / "model_contract.json"))
).expanduser()

# Denne serveren har ingen autentisering â€” hvem som helst med URL-en kan kalle
# /analyze og /train. CORS begrenser kun hvilke nettsider en nettleser lar
# kjÃ¸re JS lese svaret, ikke direkte kall (curl, servere, apper). Standard er
# Ã¥pent siden serveren typisk selv-hostes av Ã©n bruker for privat bruk; sett
# ALLOWED_ORIGINS (kommaseparert) i miljÃ¸et for Ã¥ stramme inn.
_allowed_origins = os.environ.get("ALLOWED_ORIGINS", "*")
CORS_ORIGINS = ["*"] if _allowed_origins == "*" else [o.strip() for o in _allowed_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WRc / EN 13508-2 class map â€” class names match YOLO training labels
CLASS_MAP = {
    "sprekk_lang":      ("CRL", "Sprekk (langsgÃ¥ende)"),
    "sprekk_tverr":     ("CRC", "Sprekk (tverrgÃ¥ende)"),
    "rorbrudd":         ("BAB", "RÃ¸rbrudd"),
    "hull":             ("BAH", "Hull i rÃ¸rvegg"),
    "avskalling":       ("BGA", "Avskalling/betongfall"),
    "gjengroing":       ("BAC", "Gjengroing"),
    "rotinntrenging":   ("RSA", "Rotinntrenging"),
    "deformasjon":      ("DAF", "Deformasjon"),
    "deformasjon_v":    ("DAG", "Deformasjon (vertikal)"),
    "deformasjon_h":    ("DAH", "Deformasjon (horisontal)"),
    "svanke":           ("SAA", "Svanke (hengende rÃ¸r)"),
    "feilstilling":     ("MSA", "Feilstilling"),
    "korrugering":      ("CCG", "Korrugering"),
    "korrosjon":        ("CCF", "Korrosjon"),
    "overflateskade":   ("CCB", "Overflateskade/forvitring"),
    "avleiring":        ("DEB", "Avleiring (lÃ¸s)"),
    "avleiring_fast":   ("DEH", "Avleiring (fast)"),
    "cement_utstikk":   ("DBC", "Sement/mÃ¸rtelutstikk"),
    "hinder_fast":      ("OBA", "Hinder (fastsittende)"),
    "hinder_avleiret":  ("OBB", "Hinder (avleiret)"),
    "fremmedlegeme":    ("OBC", "Fremmedlegeme"),
    "skjot_forsk":      ("DJO", "ForskjÃ¸vet skjÃ¸t"),
    "apen_skjot":       ("DJL", "Ã…pen skjÃ¸t"),
    "mangelfull_skjot": ("JAB", "SkjÃ¸t (pakning mangler)"),
    "skjot_infiltr":    ("JAC", "SkjÃ¸t (infiltrasjon)"),
    "stikkledning":     ("LCA", "Stikkledning (tilkobling)"),
    "stikkl_forsk":     ("LCB", "Stikkledning (forskjÃ¸vet)"),
    "stikkl_skadet":    ("LCD", "Stikkledning (skadet)"),
    "innfiltrasjon":    ("IAA", "Innfiltrasjon/lekkasje"),
    "vannlinje":        ("VAA", "Vannlinje/oppstuvning"),
    "retningsendring":  ("BDB", "Retningsendring"),
    "materialendring":  ("BCA", "Materialendring"),
}

CLASS_NAMES = list(CLASS_MAP.keys())
CLASS_TO_ID = {name: i for i, name in enumerate(CLASS_NAMES)}

# Den nye, manuelt annoterte modellen er med hensikt en én-klassesmodell. Den
# avgjør bare om det finnes en mulig observasjon, ikke hvilken WRC-type den er.
# Ikke bruk en generell fallback her: ukjente klasser fra f.eks. COCO skal
# fortsatt forkastes. Bare den eksplisitte modellen-klassen blir sendt til
# menneskelig klassifisering i appen.
GENERIC_OBSERVATION_CLASS = "observasjon"
GENERIC_OBSERVATION = ("OBS", "Uavklart observasjon — velg type ved gjennomgang")


def resolve_detection_class(cls_name: str):
    """Returner app-klassifisering for kjente YOLO-klasser, ellers ``None``."""
    if cls_name == GENERIC_OBSERVATION_CLASS:
        return GENERIC_OBSERVATION
    return CLASS_MAP.get(cls_name)

MATERIAL_CLASSES = [
    "mat_plast", "mat_betong", "mat_leire", "mat_stojejern",
    "mat_stal", "mat_grp", "mat_asbest",
]
MATERIAL_MODEL_PATH = SERVER_DIR / "best_material.pt"

_model = None
_inference_contract = None
_material_model = None

_training_state = {
    "running": False,
    "phase": "idle",
    "epoch": 0,
    "total_epochs": 0,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "samples": 0,
    "dataset_summary": None,
    "dataset_version_id": None,
    "dataset_fingerprint": None,
    "taxonomy_version": None,
    "class_map": None,
    "run_id": None,
    "artifact_dir": None,
    "best_epoch": None,
    "validation_threshold": None,
    "diagnostic_threshold": None,
    "threshold_selection": None,
    "subtype_evaluation": None,
    "visual_miss_analysis": None,
    "evaluation_artifacts": None,
    "environment": None,
    "registration_manifest": None,
    "candidate_weights": None,
    "activation_required": False,
}

_material_training_state = {
    "running": False,
    "phase": "idle",
    "epoch": 0,
    "total_epochs": 0,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "samples": 0,
}


def get_model():
    global _model, _inference_contract
    if _model is None:
        from ultralytics import YOLO
        contract = load_inference_contract(YOLO_MODEL_PATH, YOLO_MODEL_CONTRACT_PATH)
        model = YOLO(str(YOLO_MODEL_PATH))
        validate_model_names(model.names, contract["classMap"])
        _model = model
        _inference_contract = contract
        print(
            f"[YOLO] Loaded approved model: {YOLO_MODEL_PATH} "
            f"({contract['taxonomyVersion']}, threshold={contract['validationThreshold']})"
        )
    return _model


def reload_model():
    global _model, _inference_contract
    _model = None
    _inference_contract = None
    return get_model()


def get_inference_contract():
    global _inference_contract
    if _inference_contract is None:
        _inference_contract = load_inference_contract(
            YOLO_MODEL_PATH, YOLO_MODEL_CONTRACT_PATH
        )
    return _inference_contract


def get_material_model():
    global _material_model
    if _material_model is None and MATERIAL_MODEL_PATH.exists():
        from ultralytics import YOLO
        _material_model = YOLO(str(MATERIAL_MODEL_PATH))
        print(f"[YOLO] Loaded material model: {MATERIAL_MODEL_PATH}")
    return _material_model


def reload_material_model():
    global _material_model
    _material_model = None
    return get_material_model()


def estimate_klokke(x: float, y: float) -> str:
    dx = x - 0.5
    dy = 0.5 - y
    angle = math.degrees(math.atan2(dx, dy)) % 360
    hour = round(angle / 30) % 12
    return str(hour) if hour > 0 else "12"


def confidence_to_grad(conf: float) -> int:
    if conf >= 0.80: return 5
    if conf >= 0.65: return 4
    if conf >= 0.50: return 3
    return 2


class Frame(BaseModel):
    base64Jpeg: str
    timeSeconds: float
    distanceMeters: float


class AnalyzeRequest(BaseModel):
    frames: List[Frame]
    dim: Optional[str] = "150"
    material: Optional[str] = "Plast"


class BBox(BaseModel):
    cx: float
    cy: float
    w: float
    h: float


class DatasetEntry(BaseModel):
    image_url: str          # data:image/jpeg;base64,...
    observation_type: str   # class name e.g. "sprekk_lang"
    kode: Optional[str] = None
    severity: Optional[int] = 3
    bbox: Optional[BBox] = None   # normalisert avgrensningsboks (YOLO-format)
    position: Optional[str] = None  # f.eks. "kl. 3" â€” klokkestilling
    source_file: Optional[str] = None
    group_id: Optional[str] = None
    inspection_group: Optional[str] = None
    video_id: Optional[str] = None
    video_sha256: Optional[str] = None
    video_link_status: Optional[str] = None
    video_link_confirmed: bool = False
    report_group: Optional[str] = None
    verified: bool = False
    negative_confirmed: bool = False


class TrainRequest(BaseModel):
    entries: List[DatasetEntry]
    epochs: Optional[int] = 50
    seed: int = 42
    split_seed: int
    minimum_class_boxes: int = 20
    maximum_class_ratio: float = 3.0
    minimum_confirmed_negatives: int = 20
    dataset_version_id: str
    dataset_fingerprint: str
    dataset_status: str
    taxonomy_version: str
    split_manifest: dict


@app.get("/health")
def health():
    try:
        inference_contract = load_inference_contract(
            YOLO_MODEL_PATH, YOLO_MODEL_CONTRACT_PATH
        )
        inference = {
            "operationalReady": True,
            "taxonomyVersion": inference_contract["taxonomyVersion"],
            "validationThreshold": inference_contract["validationThreshold"],
            "thresholdSource": "validation-frozen",
            "weightsSha256": inference_contract["weightsSha256"],
            "operationalAggregates": inference_contract["operationalAggregates"],
        }
    except InferenceContractError as error:
        inference = {"operationalReady": False, "error": str(error)}
    return {
        "status": "ok",
        "model": str(YOLO_MODEL_PATH) if YOLO_MODEL_PATH.is_file() else None,
        "inference": inference,
        "material_model": "best_material.pt" if MATERIAL_MODEL_PATH.exists() else None,
        "training": _training_state,
        "material_training": _material_training_state,
    }


@app.post("/extract-frames")
async def extract_frames_endpoint(
    file: UploadFile = File(...),
    interval_seconds: float = Form(3.0),
    hastighet: float = Form(0.1),
    max_width: int = Form(640),
):
    """Decode any video (incl. proprietary DVR MJPEG-AVI) with OpenCV/ffmpeg
    and return sampled frames re-encoded as standard JPEGs the browser can show."""
    import cv2

    suffix = os.path.splitext(file.filename or "")[1] or ".avi"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(await file.read())
        tmp.close()

        cap = cv2.VideoCapture(tmp.name)
        if not cap.isOpened():
            return {"error": "Kunne ikke Ã¥pne videofilen pÃ¥ serveren.", "frames": []}

        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        if fps <= 0 or fps > 240:
            fps = 25
        step = max(1, int(round(interval_seconds * fps)))

        frames = []
        idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if idx % step == 0:
                h, w = frame.shape[:2]
                scale = min(1.0, max_width / w) if w else 1.0
                if scale < 1.0:
                    frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
                ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
                if ok:
                    t = idx / fps
                    frames.append({
                        "timeSeconds": round(t, 2),
                        "distanceMeters": round(t * hastighet, 2),
                        "base64Jpeg": base64.b64encode(buf).decode("ascii"),
                    })
            idx += 1
        cap.release()
        return {"frames": frames, "fps": fps, "total_frames": idx}
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    from PIL import Image

    try:
        yolo = get_model()
        inference_contract = get_inference_contract()
    except (InferenceContractError, OSError, RuntimeError) as error:
        raise HTTPException(
            status_code=503,
            detail=f"Ingen godkjent operasjonell modell: {error}",
        ) from error

    threshold = inference_contract["validationThreshold"]
    findings = []

    for frame in req.frames:
        img_bytes = base64.b64decode(frame.base64Jpeg)
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

        results = yolo(img, conf=threshold, verbose=False)
        for result in results:
            for box_index, box in enumerate(result.boxes):
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                if conf < threshold:
                    continue
                cls_name = yolo.names[cls_id]
                resolved_class = resolve_detection_class(cls_name)
                if resolved_class is None:
                    continue
                kode, navn = resolved_class
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = ((x1 + x2) / 2) / img.width
                cy = ((y1 + y2) / 2) / img.height
                bw = (x2 - x1) / img.width
                bh = (y2 - y1) / img.height
                klokke = estimate_klokke(cx, cy)

                findings.append({
                    "id": f"OBS-{int(frame.timeSeconds * 1000)}-{cls_id}-{box_index}",
                    "kode": kode, "type": cls_name, "internalClass": cls_name,
                    "operationalClasses": operational_classes_for(
                        cls_name, inference_contract["operationalAggregates"]
                    ),
                    "operationalClass": (
                        "FP" if cls_name in inference_contract["operationalAggregates"].get("FP", [])
                        else cls_name
                    ),
                    "navn": navn,
                    "grad": confidence_to_grad(conf), "klokke": klokke, "merknad": "",
                    "avstand": frame.distanceMeters, "frameTime": frame.timeSeconds,
                    "frameBase64": frame.base64Jpeg,
                    "bbox": {"cx": cx, "cy": cy, "w": bw, "h": bh},
                    "confidence": round(conf * 100), "status": "pending",
                })

    # Material classification per frame (requires trained best_material.pt)
    material_per_frame = []
    mat_model = get_material_model()
    if mat_model:
        from PIL import Image as PILImage
        for frame in req.frames:
            try:
                img_bytes = base64.b64decode(frame.base64Jpeg)
                img = PILImage.open(io.BytesIO(img_bytes)).convert("RGB")
                cls_results = mat_model(img, verbose=False)
                top1 = int(cls_results[0].probs.top1)
                conf = float(cls_results[0].probs.top1conf)
                mat_name = mat_model.names[top1] if conf >= 0.40 else None
                material_per_frame.append({
                    "frameTime": frame.timeSeconds,
                    "distanceMeters": frame.distanceMeters,
                    "material": mat_name,
                    "confidence": round(conf * 100),
                })
            except Exception:
                material_per_frame.append({
                    "frameTime": frame.timeSeconds,
                    "distanceMeters": frame.distanceMeters,
                    "material": None,
                    "confidence": 0,
                })

    return {
        "findings": findings,
        "materialPerFrame": material_per_frame,
        "inference": {
            "taxonomyVersion": inference_contract["taxonomyVersion"],
            "validationThreshold": threshold,
            "thresholdSource": "validation-frozen",
            "weightsSha256": inference_contract["weightsSha256"],
            "operationalAggregates": inference_contract["operationalAggregates"],
        },
    }


def _prepare_dataset(entries, root: Path):
    """Compatibility wrapper for the default versioned app dataset builder."""
    return prepare_detection_dataset(entries, root)


def _write_training_metadata(path: Path, metadata: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    temporary.replace(path)


def _runtime_environment() -> dict:
    import platform
    import sys
    import torch
    import ultralytics

    gpu_names = [
        torch.cuda.get_device_name(index)
        for index in range(torch.cuda.device_count())
    ] if torch.cuda.is_available() else []
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "gpu": ", ".join(gpu_names) if gpu_names else "CPU",
        "cuda_available": torch.cuda.is_available(),
        "cuda": str(torch.version.cuda or "not_available"),
        "pytorch": str(torch.__version__),
        "ultralytics": str(ultralytics.__version__),
    }


def _checkpoint_epoch(best_path: Path) -> Optional[int]:
    try:
        import torch
        checkpoint = torch.load(best_path, map_location="cpu", weights_only=False)
        epoch = checkpoint.get("epoch") if isinstance(checkpoint, dict) else None
        return int(epoch) + 1 if epoch is not None else None
    except Exception:
        return None


def _run_training(
    entries,
    epochs: int,
    training_seed: int,
    split_seed: int,
    minimum_class_boxes: int,
    maximum_class_ratio: float,
    minimum_confirmed_negatives: int,
    dataset_version_id: str,
    dataset_fingerprint: str,
    taxonomy_version: str,
    split_manifest: dict,
):
    global _training_state
    safe_dataset_id = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in dataset_version_id
    )[:80] or "dataset"
    run_id = (
        f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}_"
        f"{safe_dataset_id}_{dataset_fingerprint.removeprefix('SHA256:')[:12]}"
    )
    root = SERVER_DIR / "training_runs" / run_id
    metadata_path = root / "training_metadata.json"
    metadata = {
        "schema_version": 2,
        "status": "preparing",
        "run_id": run_id,
        "dataset": {
            "version_id": dataset_version_id,
            "fingerprint": dataset_fingerprint,
            "taxonomy_version": taxonomy_version,
            "split_seed": split_seed,
            "split_manifest": split_manifest,
        },
        "training": {
            "epochs_requested": epochs,
            "seed": training_seed,
            "image_size": 640,
            "batch": 8,
            "deterministic": True,
            "minimum_class_boxes": minimum_class_boxes,
            "maximum_class_ratio": maximum_class_ratio,
            "minimum_confirmed_negatives": minimum_confirmed_negatives,
            "class_map": split_manifest["classMap"],
        },
        "started_at_unix": time.time(),
        "validation_threshold": None,
    }
    try:
        _training_state.update({
            "running": True, "phase": "preparing", "epoch": 0, "total_epochs": epochs,
            "started_at": time.time(), "finished_at": None, "error": None,
            "dataset_summary": None, "dataset_version_id": dataset_version_id,
            "dataset_fingerprint": dataset_fingerprint, "run_id": run_id,
            "taxonomy_version": taxonomy_version,
            "class_map": split_manifest["classMap"],
            "artifact_dir": str(root), "best_epoch": None,
            "validation_threshold": None, "diagnostic_threshold": None,
            "threshold_selection": None, "subtype_evaluation": None,
            "visual_miss_analysis": None, "evaluation_artifacts": None,
            "environment": None, "registration_manifest": None,
            "candidate_weights": None,
            "activation_required": False,
        })
        _write_training_metadata(metadata_path, metadata)

        summary = prepare_detection_dataset(
            entries,
            root,
            taxonomy_version=taxonomy_version,
            seed=split_seed,
            minimum_class_boxes=minimum_class_boxes,
            maximum_class_ratio=maximum_class_ratio,
            minimum_confirmed_negatives=minimum_confirmed_negatives,
        )
        validate_frozen_manifest(summary, split_manifest, split_seed)
        _training_state["samples"] = summary["unique_images"]
        _training_state["dataset_summary"] = summary
        metadata["dataset"]["prepared_summary"] = summary

        from ultralytics import YOLO

        environment = _runtime_environment()
        metadata["environment"] = environment
        _training_state["environment"] = environment
        metadata["status"] = "training"
        _write_training_metadata(metadata_path, metadata)

        _training_state["phase"] = "training"

        base = str(YOLO_MODEL_PATH) if YOLO_MODEL_PATH.is_file() else "yolov8n.pt"
        model = YOLO(base)

        def on_epoch_end(trainer):
            _training_state["epoch"] = int(trainer.epoch) + 1

        model.add_callback("on_train_epoch_end", on_epoch_end)

        results = model.train(
            data=str(root / "data.yaml"),
            epochs=epochs, imgsz=640, batch=8,
            project=str(root), name="run",
            exist_ok=True, verbose=False,
            seed=training_seed, deterministic=True,
        )

        best_path = root / "run" / "weights" / "best.pt"
        best_epoch = _checkpoint_epoch(best_path) if best_path.exists() else None

        evaluation = None
        if best_path.exists():
            metadata["status"] = "evaluating_candidate"
            _training_state["phase"] = "evaluating_candidate"
            _write_training_metadata(metadata_path, metadata)
            candidate_model = YOLO(str(best_path))
            taxonomy = training_taxonomy(taxonomy_version)
            evaluation = evaluate_candidate_run(
                candidate_model,
                root,
                {int(class_id): class_name for class_id, class_name in taxonomy["classMap"].items()},
                taxonomy["evaluationKeyByClass"],
            )

        metrics = {}
        for key, value in (getattr(results, "results_dict", {}) or {}).items():
            try:
                metrics[str(key)] = float(value)
            except (TypeError, ValueError):
                metrics[str(key)] = str(value)
        registration_manifest = None
        if evaluation and best_path.exists():
            subtype_path = root / "subtype_report.json"
            visual_miss_path = root / "visual_miss_report.pdf"
            registration_manifest = {
                "schemaVersion": 1,
                "datasetVersionId": dataset_version_id,
                "datasetFingerprint": dataset_fingerprint,
                "name": f"candidate-{run_id}",
                "seed": training_seed,
                "bestEpoch": best_epoch,
                "validationThreshold": evaluation["validation_threshold"],
                "taxonomyVersion": taxonomy_version,
                "classMap": split_manifest["classMap"],
                "thresholdSelection": {
                    "split": "validation",
                    "frozen": True,
                    "diagnosticOnly": True,
                    "diagnosticThreshold": evaluation["diagnostic_threshold"],
                },
                "environment": environment,
                "subtypeEvaluation": {
                    "groupsEvaluated": evaluation["subtype_evaluation"]["groupsEvaluated"],
                    "classes": evaluation["subtype_evaluation"]["classes"],
                },
                "visualMissAnalysis": evaluation["visual_miss_analysis"],
                "metrics": metrics,
                "status": "candidate",
                "files": {
                    "weights": {
                        "filename": "best.pt",
                        "kind": "model",
                        "path": str(best_path.resolve()),
                        "sha256": sha256_file(best_path),
                    },
                    "subtypeReport": {
                        "filename": "subtype_report.json",
                        "kind": "other",
                        "path": str(subtype_path.resolve()),
                        "sha256": sha256_file(subtype_path),
                    },
                    "visualMissReport": {
                        "filename": "visual_miss_report.pdf",
                        "kind": "other",
                        "path": str(visual_miss_path.resolve()),
                        "sha256": sha256_file(visual_miss_path),
                    },
                },
            }
            registration_path = root / "candidate_registration.json"
            registration_path.write_text(
                json.dumps(registration_manifest, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            evaluation["artifacts"]["candidate_registration.json"] = str(registration_path.resolve())
        metadata.update({
            "status": "candidate_ready" if best_path.exists() else "done_without_checkpoint",
            "finished_at_unix": time.time(),
            "best_epoch": best_epoch,
            "validation_threshold": evaluation["validation_threshold"] if evaluation else None,
            "diagnostic_threshold": evaluation["diagnostic_threshold"] if evaluation else None,
            "threshold_selection": evaluation["threshold_selection"] if evaluation else None,
            "subtype_evaluation": evaluation["subtype_evaluation"] if evaluation else None,
            "visual_miss_analysis": evaluation["visual_miss_analysis"] if evaluation else None,
            "evaluation_artifacts": evaluation["artifacts"] if evaluation else None,
            "registration_manifest": registration_manifest,
            "candidate_weights": str(best_path) if best_path.exists() else None,
            "candidate_weights_sha256": sha256_file(best_path) if best_path.exists() else None,
            "activation_status": "candidate_only",
            "activation_eligible": False,
            "activation_requirements": [
                "subtype evaluation passed",
                "visual miss report reviewed",
                "validation-selected threshold frozen",
                "approved model contract written",
            ],
            "metrics": metrics,
        })
        _write_training_metadata(metadata_path, metadata)
        _training_state.update({
            "phase": "candidate_ready" if best_path.exists() else "done_without_checkpoint",
            "running": False, "finished_at": time.time(),
            "best_epoch": best_epoch,
            "validation_threshold": evaluation["validation_threshold"] if evaluation else None,
            "diagnostic_threshold": evaluation["diagnostic_threshold"] if evaluation else None,
            "threshold_selection": evaluation["threshold_selection"] if evaluation else None,
            "subtype_evaluation": evaluation["subtype_evaluation"] if evaluation else None,
            "visual_miss_analysis": evaluation["visual_miss_analysis"] if evaluation else None,
            "evaluation_artifacts": evaluation["artifacts"] if evaluation else None,
            "registration_manifest": registration_manifest,
            "candidate_weights": str(best_path) if best_path.exists() else None,
            "activation_required": best_path.exists(),
        })

    except Exception as e:
        metadata.update({"status": "error", "error": str(e), "finished_at_unix": time.time()})
        try:
            _write_training_metadata(metadata_path, metadata)
        except Exception:
            pass
        _training_state.update({
            "phase": "error", "running": False, "error": str(e), "finished_at": time.time(),
        })


@app.post("/train")
def train(req: TrainRequest, background_tasks: BackgroundTasks):
    if _training_state["running"]:
        return {"status": "already_running", "state": _training_state}

    dataset_version_id, fingerprint = _validate_training_provenance(req)

    epochs = max(10, min(req.epochs or 50, 200))
    background_tasks.add_task(
        _run_training,
        req.entries,
        epochs,
        req.seed,
        req.split_seed,
        req.minimum_class_boxes,
        req.maximum_class_ratio,
        req.minimum_confirmed_negatives,
        dataset_version_id,
        fingerprint,
        req.taxonomy_version,
        req.split_manifest,
    )

    return {
        "status": "started",
        "samples_received": len(req.entries),
        "epochs": epochs,
        "seed": req.seed,
        "split_seed": req.split_seed,
        "classes": list(training_taxonomy(req.taxonomy_version)["classMap"].values()),
        "minimum_class_boxes": req.minimum_class_boxes,
        "minimum_confirmed_negatives": req.minimum_confirmed_negatives,
        "dataset_version_id": dataset_version_id,
        "dataset_fingerprint": fingerprint,
    }


def _validate_training_provenance(req: TrainRequest) -> tuple[str, str]:
    try:
        return validate_training_provenance(req)
    except TrainingContractError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.get("/training-status")
def training_status():
    status = dict(_training_state)
    status["artifact_dir"] = None
    status["candidate_weights"] = "best.pt" if status.get("candidate_weights") else None
    artifacts = status.get("evaluation_artifacts")
    status["evaluation_artifacts"] = sorted(artifacts) if isinstance(artifacts, dict) else None
    manifest = status.get("registration_manifest")
    status["registration_manifest"] = _public_candidate_manifest(manifest) if isinstance(manifest, dict) else None
    return status


def _public_candidate_manifest(manifest: dict) -> dict:
    return {**manifest, "files": {
        key: {field: value for field, value in artifact.items() if field != "path"}
        for key, artifact in manifest["files"].items()
    }}


@app.get("/training-candidate/manifest")
def training_candidate_manifest():
    manifest = _training_state.get("registration_manifest")
    if _training_state.get("phase") != "candidate_ready" or not isinstance(manifest, dict):
        raise HTTPException(status_code=409, detail="Ingen ferdig evaluert kandidat er tilgjengelig.")
    # Local filesystem paths remain server-internal. The artifact endpoint below
    # exposes only the three explicitly allow-listed files.
    return _public_candidate_manifest(manifest)


@app.get("/training-candidate/artifacts/{artifact_key}")
def training_candidate_artifact(artifact_key: str):
    manifest = _training_state.get("registration_manifest")
    artifact_dir = _training_state.get("artifact_dir")
    if _training_state.get("phase") != "candidate_ready" or not isinstance(manifest, dict) or not artifact_dir:
        raise HTTPException(status_code=409, detail="Ingen ferdig evaluert kandidat er tilgjengelig.")
    artifact = manifest.get("files", {}).get(artifact_key)
    if not isinstance(artifact, dict) or artifact_key not in {"weights", "subtypeReport", "visualMissReport"}:
        raise HTTPException(status_code=404, detail="Ukjent kandidat-artefakt.")
    root = Path(artifact_dir).resolve()
    path = Path(str(artifact.get("path") or "")).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=409, detail="Kandidat-artefakten mangler eller ligger utenfor treningspakken.")
    media_types = {
        "weights": "application/octet-stream",
        "subtypeReport": "application/json",
        "visualMissReport": "application/pdf",
    }
    return FileResponse(path, media_type=media_types[artifact_key], filename=artifact["filename"])


class MaterialDatasetEntry(BaseModel):
    image_url: str
    observation_type: str   # e.g. "mat_plast"


class MaterialTrainRequest(BaseModel):
    entries: List[MaterialDatasetEntry]
    epochs: Optional[int] = 30


def _prepare_material_dataset(entries, root: Path):
    """Write YOLOv8 classification dataset: root/train/<class>/img.jpg"""
    from PIL import Image
    import random

    by_class = {}
    for e in entries:
        if e.observation_type.startswith("mat_") and e.image_url.startswith("data:image"):
            by_class.setdefault(e.observation_type, []).append(e)

    total = 0
    for cls_name, cls_entries in by_class.items():
        random.shuffle(cls_entries)
        split = max(1, int(len(cls_entries) * 0.8))
        sets = [("train", cls_entries[:split]), ("val", cls_entries[split:] if len(cls_entries) > 1 else cls_entries[:1])]
        for split_name, split_entries in sets:
            out_dir = root / split_name / cls_name
            out_dir.mkdir(parents=True, exist_ok=True)
            for i, e in enumerate(split_entries):
                try:
                    b64 = e.image_url.split(",", 1)[1]
                    img_bytes = base64.b64decode(b64)
                    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                    img.save(out_dir / f"img_{i:05d}.jpg", "JPEG", quality=85)
                    if split_name == "train":
                        total += 1
                except Exception as ex:
                    print(f"[material-train] Skipped {cls_name}/{i}: {ex}")
    return total


def _run_material_training(entries, epochs: int):
    global _material_training_state
    try:
        _material_training_state.update({
            "running": True, "phase": "preparing", "epoch": 0, "total_epochs": epochs,
            "started_at": time.time(), "finished_at": None, "error": None,
        })

        root = SERVER_DIR / "material_training_run"
        if root.exists(): shutil.rmtree(root)

        count = _prepare_material_dataset(entries, root)
        _material_training_state["samples"] = count
        if count < 4:
            raise RuntimeError(f"For lite data: {count} prÃ¸ver (trenger minst 4)")

        from ultralytics import YOLO

        _material_training_state["phase"] = "training"

        base = str(MATERIAL_MODEL_PATH) if MATERIAL_MODEL_PATH.exists() else "yolov8n-cls.pt"
        model = YOLO(base)

        def on_epoch_end(trainer):
            _material_training_state["epoch"] = int(trainer.epoch) + 1

        model.add_callback("on_train_epoch_end", on_epoch_end)

        model.train(
            data=str(root),
            epochs=epochs, imgsz=224, batch=16,
            project=str(root), name="run",
            exist_ok=True, verbose=False,
        )

        best_path = root / "run" / "weights" / "best.pt"
        if best_path.exists():
            shutil.copy(best_path, str(MATERIAL_MODEL_PATH))
            reload_material_model()

        _material_training_state.update({"phase": "done", "running": False, "finished_at": time.time()})

    except Exception as e:
        _material_training_state.update({
            "phase": "error", "running": False, "error": str(e), "finished_at": time.time(),
        })


@app.post("/train-material")
def train_material(req: MaterialTrainRequest, background_tasks: BackgroundTasks):
    if _material_training_state["running"]:
        return {"status": "already_running", "state": _material_training_state}

    epochs = max(10, min(req.epochs or 30, 200))
    background_tasks.add_task(_run_material_training, req.entries, epochs)

    return {
        "status": "started",
        "samples_received": len(req.entries),
        "epochs": epochs,
    }


@app.get("/training-status-material")
def training_status_material():
    return _material_training_state


@app.get("/export-material-classes")
def export_material_classes():
    mat_model = get_material_model()
    if mat_model and hasattr(mat_model, 'names'):
        return [{"id": name, "label": name.replace("mat_", "").replace("_", " ").title()}
                for name in mat_model.names.values()]
    return [{"id": c, "label": c.replace("mat_", "").replace("_", " ").title()} for c in MATERIAL_CLASSES]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
