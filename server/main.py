import os
import io
import math
import base64
import hashlib
import json
import shutil
import threading
import time
from typing import List, Optional, Union
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="Rørinspektør YOLO Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# WRc / EN 13508-2 class map — class names match YOLO training labels
CLASS_MAP = {
    "sprekk_lang":      ("CRL", "Sprekk (langsgående)"),
    "sprekk_tverr":     ("CRC", "Sprekk (tverrgående)"),
    "rorbrudd":         ("BAB", "Rørbrudd"),
    "hull":             ("BAH", "Hull i rørvegg"),
    "avskalling":       ("BGA", "Avskalling/betongfall"),
    "gjengroing":       ("BAC", "Gjengroing"),
    "rotinntrenging":   ("RSA", "Rotinntrenging"),
    "deformasjon":      ("DAF", "Deformasjon"),
    "deformasjon_v":    ("DAG", "Deformasjon (vertikal)"),
    "deformasjon_h":    ("DAH", "Deformasjon (horisontal)"),
    "svanke":           ("SAA", "Svanke (hengende rør)"),
    "feilstilling":     ("MSA", "Feilstilling"),
    "korrugering":      ("CCG", "Korrugering"),
    "korrosjon":        ("CCF", "Korrosjon"),
    "overflateskade":   ("CCB", "Overflateskade/forvitring"),
    "avleiring":        ("DEB", "Avleiring (løs)"),
    "avleiring_fast":   ("DEH", "Avleiring (fast)"),
    "cement_utstikk":   ("DBC", "Sement/mørtelutstikk"),
    "hinder_fast":      ("OBA", "Hinder (fastsittende)"),
    "hinder_avleiret":  ("OBB", "Hinder (avleiret)"),
    "fremmedlegeme":    ("OBC", "Fremmedlegeme"),
    "skjot_forsk":      ("DJO", "Forskjøvet skjøt"),
    "apen_skjot":       ("DJL", "Åpen skjøt"),
    "mangelfull_skjot": ("JAB", "Skjøt (pakning mangler)"),
    "skjot_infiltr":    ("JAC", "Skjøt (infiltrasjon)"),
    "stikkledning":     ("LCA", "Stikkledning (tilkobling)"),
    "stikkl_forsk":     ("LCB", "Stikkledning (forskjøvet)"),
    "stikkl_skadet":    ("LCD", "Stikkledning (skadet)"),
    "innfiltrasjon":    ("IAA", "Innfiltrasjon/lekkasje"),
    "vannlinje":        ("VAA", "Vannlinje/oppstuvning"),
}

CLASS_NAMES = list(CLASS_MAP.keys())
CLASS_TO_ID = {name: i for i, name in enumerate(CLASS_NAMES)}

_model = None
_training_state = {
    "running": False,
    "phase": "idle",
    "epoch": 0,
    "total_epochs": 0,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "samples": 0,
    "metrics": None,
}


def get_model():
    global _model
    if _model is None:
        from ultralytics import YOLO
        path = "best.pt" if os.path.exists("best.pt") else "yolov8n.pt"
        _model = YOLO(path)
        print(f"[YOLO] Loaded model: {path}")
    return _model


def reload_model():
    global _model
    _model = None
    return get_model()


def estimate_klokke(x: float, y: float) -> str:
    dx = x - 0.5
    dy = 0.5 - y
    angle = math.degrees(math.atan2(dx, dy)) % 360
    hour = round(angle / 30) % 12
    return str(hour) if hour > 0 else "12"


class Frame(BaseModel):
    base64Jpeg: str
    timeSeconds: float
    distanceMeters: float
    frameId: Optional[str] = None


class AnalyzeRequest(BaseModel):
    frames: List[Frame]
    analysisId: Optional[str] = None
    # Brukes ikke i analysen. Tall godtas, så en jobb med dim som tall (f.eks. fra
    # sikkerhetskopi) ikke avvises med 422 før modellen i det hele tatt kjører.
    dim: Optional[Union[str, int, float]] = "150"
    material: Optional[str] = "Plast"


class DatasetEntry(BaseModel):
    image_url: str          # data:image/jpeg;base64,...
    observation_type: str   # class name e.g. "sprekk_lang"
    kode: Optional[str] = None
    severity: Optional[int] = 3


class TrainRequest(BaseModel):
    entries: List[DatasetEntry]
    epochs: Optional[int] = 50


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model": "best.pt" if os.path.exists("best.pt") else "yolov8n.pt (placeholder)",
        "training": _training_state,
    }


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    from PIL import Image

    # Validate the entire request before loading/running the model. Otherwise a
    # bad later image could silently produce a misleading partial result.
    decoded = []
    for index, frame in enumerate(req.frames):
        try:
            img_bytes = base64.b64decode(frame.base64Jpeg, validate=True)
            with Image.open(io.BytesIO(img_bytes)) as source:
                img = source.convert("RGB")
            decoded.append((frame, img, hashlib.sha256(img_bytes).hexdigest()))
        except Exception:
            # Avoid returning or logging frame contents or decoder details.
            raise HTTPException(status_code=422, detail=f"Bilde {index + 1} kunne ikke dekodes. Analysen ble stoppet uten delvise resultater.") from None

    yolo = get_model()
    findings = []
    for frame, img, image_digest in decoded:

        results = yolo(img, verbose=False)
        box_ordinal = 0
        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                if conf < 0.35: continue
                cls_name = yolo.names[cls_id]
                kode, navn = CLASS_MAP.get(cls_name, (cls_name.upper()[:6], cls_name))
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = ((x1 + x2) / 2) / img.width
                cy = ((y1 + y2) / 2) / img.height
                klokke = estimate_klokke(cx, cy)

                # Analysis/frame IDs distinguish identical frames from separate
                # videos and batches. For legacy callers, image hash and time
                # give a deterministic fallback but cannot identify a video.
                identity = [req.analysisId, frame.frameId, frame.timeSeconds,
                            image_digest, cls_id, [x1, y1, x2, y2], box_ordinal]
                finding_id = hashlib.sha256(json.dumps(identity, ensure_ascii=True,
                                                      separators=(',', ':')).encode('utf-8')).hexdigest()
                box_ordinal += 1
                findings.append({
                    "id": f"OBS-{finding_id}",
                    "kode": kode, "type": cls_name, "navn": navn,
                    # Detection confidence is not an assessment of defect severity.
                    "grad": None, "gradeSource": "not_assessed", "klokke": klokke, "merknad": "",
                    "avstand": frame.distanceMeters, "frameTime": frame.timeSeconds,
                    "analysisId": req.analysisId, "frameId": frame.frameId,
                    "frameBase64": frame.base64Jpeg,
                    "confidence": round(conf * 100), "status": "pending",
                })

    return {"findings": findings}


def _prepare_dataset(entries, root: Path):
    """Convert app dataset entries to YOLO directory structure."""
    from PIL import Image
    import random

    images_train = root / "images" / "train"
    images_val = root / "images" / "val"
    labels_train = root / "labels" / "train"
    labels_val = root / "labels" / "val"

    for d in (images_train, images_val, labels_train, labels_val):
        d.mkdir(parents=True, exist_ok=True)

    valid = []
    for e in entries:
        if not e.image_url or not e.image_url.startswith("data:image"):
            continue
        if e.observation_type not in CLASS_TO_ID:
            continue
        valid.append(e)

    if not valid:
        return 0

    random.shuffle(valid)
    split = max(1, int(len(valid) * 0.8))
    train_set = valid[:split]
    val_set = valid[split:] if len(valid) > 1 else valid[:1]

    def write_pair(entries_list, img_dir, lbl_dir):
        for i, e in enumerate(entries_list):
            try:
                b64 = e.image_url.split(",", 1)[1]
                img_bytes = base64.b64decode(b64)
                img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                img_path = img_dir / f"img_{i:05d}.jpg"
                img.save(img_path, "JPEG", quality=85)
                cls_id = CLASS_TO_ID[e.observation_type]
                # Use whole-image bounding box since app doesn't store bbox yet
                lbl_path = lbl_dir / f"img_{i:05d}.txt"
                lbl_path.write_text(f"{cls_id} 0.5 0.5 0.9 0.9\n")
            except Exception as ex:
                print(f"[train] Skipped entry {i}: {ex}")

    write_pair(train_set, images_train, labels_train)
    write_pair(val_set, images_val, labels_val)

    yaml = root / "data.yaml"
    yaml.write_text(
        f"path: {root.absolute()}\n"
        f"train: images/train\n"
        f"val: images/val\n"
        f"nc: {len(CLASS_NAMES)}\n"
        f"names: {json.dumps(CLASS_NAMES)}\n"
    )

    return len(valid)


def _run_training(entries, epochs: int):
    global _training_state
    try:
        _training_state.update({
            "running": True, "phase": "preparing", "epoch": 0, "total_epochs": epochs,
            "started_at": time.time(), "finished_at": None, "error": None,
            "metrics": None,
        })

        root = Path("./training_run")
        if root.exists(): shutil.rmtree(root)

        count = _prepare_dataset(entries, root)
        _training_state["samples"] = count
        if count < 4:
            raise RuntimeError(f"For lite data: {count} prøver (trenger minst 4)")

        from ultralytics import YOLO

        _training_state["phase"] = "training"

        base = "best.pt" if os.path.exists("best.pt") else "yolov8n.pt"
        model = YOLO(base)

        def on_epoch_end(trainer):
            _training_state["epoch"] = int(trainer.epoch) + 1

        model.add_callback("on_train_epoch_end", on_epoch_end)

        model.train(
            data=str(root / "data.yaml"),
            epochs=epochs, imgsz=640, batch=16,
            project="./training_run", name="run",
            exist_ok=True, verbose=False,
            # Augmentering tilpasset rørbilder: rotasjon (kameravinkel),
            # forskyvning, skalering, horisontal speiling, og kraftig HSV-V
            # for å håndtere variabel belysning i mørke rør
            degrees=15, translate=0.1, scale=0.5, fliplr=0.5, hsv_v=0.4,
        )

        # Ultralytics may write to project/name OR runs/detect/run depending
        # on version/CWD. Use trainer.save_dir as source of truth, fall back
        # to common locations.
        candidates = []
        try:
            if hasattr(model, "trainer") and model.trainer is not None:
                candidates.append(Path(model.trainer.save_dir) / "weights" / "best.pt")
        except Exception:
            pass
        candidates += [
            Path("./training_run/run/weights/best.pt"),
            Path("./runs/detect/run/weights/best.pt"),
            Path("./runs/detect/train/weights/best.pt"),
        ]
        best_path = next((p for p in candidates if p.exists()), None)
        if best_path is None:
            raise RuntimeError(
                "Trening fullført, men best.pt ble ikke skrevet. "
                f"Lette i: {', '.join(str(p) for p in candidates)}"
            )

        shutil.copy(best_path, "best.pt")
        reload_model()

        # Post-training validation for å rapportere modellkvalitet
        _training_state["phase"] = "validating"
        try:
            metrics = model.val(verbose=False)
            _training_state["metrics"] = {
                "mAP50": round(float(metrics.box.map50), 4),
                "mAP50_95": round(float(metrics.box.map), 4),
            }
        except Exception as ve:
            _training_state["metrics"] = {"error": str(ve)}

        _training_state.update({"phase": "done", "running": False, "finished_at": time.time()})

    except Exception as e:
        _training_state.update({
            "phase": "error", "running": False, "error": str(e), "finished_at": time.time(),
        })


@app.post("/train")
def train(req: TrainRequest, background_tasks: BackgroundTasks):
    if _training_state["running"]:
        return {"status": "already_running", "state": _training_state}

    epochs = max(10, min(req.epochs or 50, 200))
    background_tasks.add_task(_run_training, req.entries, epochs)

    return {
        "status": "started",
        "samples_received": len(req.entries),
        "epochs": epochs,
    }


@app.get("/training-status")
def training_status():
    return _training_state


@app.get("/model")
def download_model():
    path = "best.pt"
    if not os.path.exists(path):
        return {"error": "Ingen trent modell tilgjengelig. Tren modellen først."}
    return FileResponse(path, media_type="application/octet-stream", filename="best.pt")


@app.post("/model")
async def upload_model(file: UploadFile = File(...)):
    if not file.filename.endswith(".pt"):
        return {"error": "Filen må være en .pt PyTorch-modell"}
    content = await file.read()
    with open("best.pt", "wb") as f:
        f.write(content)
    reload_model()
    return {"status": "ok", "size_mb": round(len(content) / 1024 / 1024, 1)}


@app.post("/extract-frames")
async def extract_frames_endpoint(
    file: UploadFile = File(...),
    interval_seconds: float = Form(3.0),
    hastighet: float = Form(0.1),
):
    """Extract frames from a video file using OpenCV.

    Returns base64 JPEG frames at the requested interval with sharpness scoring.
    Handles formats browsers cannot decode (proprietary MJPEG, MPEG-4 Part 2/FMP4).
    The app only calls this for a server on the local network, so inspection
    video is not uploaded to cloud services. The temp file is deleted afterwards.
    """
    import cv2
    import numpy as np
    import tempfile

    content = await file.read()
    suffix = Path(file.filename or "video.avi").suffix or ".avi"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            return {"error": "Kunne ikke åpne videofilen. Kontroller at filen ikke er skadet."}

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            cap.release()
            return {"error": "Videofilen inneholder ingen frames."}

        interval_frames = max(1, round(interval_seconds * fps))
        candidates_per_interval = 4

        results = []
        target = 0

        while target < total_frames:
            end = min(total_frames, target + interval_frames)
            span = end - target
            n_cands = min(candidates_per_interval, span)
            step = (span - 1) / max(1, n_cands - 1)
            cand_indices = [target + round(i * step) for i in range(n_cands)]

            best_frame = None
            best_score = -1.0
            best_index = target

            for fi in cand_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, float(fi))
                ret, frame = cap.read()
                if not ret:
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                if score > best_score:
                    best_score = score
                    best_frame = frame
                    best_index = fi

            if best_frame is not None:
                h, w = best_frame.shape[:2]
                if w > 640:
                    scale = 640.0 / w
                    best_frame = cv2.resize(best_frame, (640, int(h * scale)))
                _, buf = cv2.imencode(".jpg", best_frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
                b64 = base64.b64encode(buf.tobytes()).decode("utf-8")
                # Tidspunktet til bildet som faktisk ble valgt, ikke starten av intervallet;
                # ellers blir avstandsestimatet (tid × hastighet) feil.
                time_s = best_index / fps
                results.append({
                    "timeSeconds": round(time_s, 3),
                    "distanceMeters": round(time_s * hastighet, 2),
                    "base64Jpeg": b64,
                    "sharpness": round(best_score, 1),
                })

            target += interval_frames

        cap.release()
        if not results:
            return {"error": "Serveren kunne ikke dekode noen bilder i videofilen."}
        return {"frames": results, "fps": round(fps, 2), "total_frames": total_frames}
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
