import os
import io
import math
import base64
from typing import List, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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

_model = None


def get_model():
    global _model
    if _model is None:
        from ultralytics import YOLO
        path = "best.pt" if os.path.exists("best.pt") else "yolov8n.pt"
        _model = YOLO(path)
        print(f"[YOLO] Loaded model: {path}")
    return _model


def estimate_klokke(x: float, y: float) -> str:
    """Map normalized (x,y) bounding box center to clock position."""
    dx = x - 0.5
    dy = 0.5 - y
    angle = math.degrees(math.atan2(dx, dy)) % 360
    hour = round(angle / 30) % 12
    return str(hour) if hour > 0 else "12"


def confidence_to_grad(conf: float) -> int:
    if conf >= 0.80:
        return 5
    if conf >= 0.65:
        return 4
    if conf >= 0.50:
        return 3
    return 2


class Frame(BaseModel):
    base64Jpeg: str
    timeSeconds: float
    distanceMeters: float


class AnalyzeRequest(BaseModel):
    frames: List[Frame]
    dim: Optional[str] = "150"
    material: Optional[str] = "Plast"


@app.get("/health")
def health():
    return {"status": "ok", "model": "best.pt" if os.path.exists("best.pt") else "yolov8n.pt (placeholder)"}


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    from PIL import Image

    yolo = get_model()
    findings = []

    for frame in req.frames:
        img_bytes = base64.b64decode(frame.base64Jpeg)
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

        results = yolo(img, verbose=False)

        seen = set()
        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                if conf < 0.35:
                    continue
                cls_name = yolo.names[cls_id]
                if cls_name in seen:
                    continue
                seen.add(cls_name)

                kode, navn = CLASS_MAP.get(cls_name, (cls_name.upper()[:6], cls_name))

                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = ((x1 + x2) / 2) / img.width
                cy = ((y1 + y2) / 2) / img.height
                klokke = estimate_klokke(cx, cy)

                findings.append({
                    "id": f"OBS-{int(frame.timeSeconds * 1000)}-{cls_id}",
                    "kode": kode,
                    "type": cls_name,
                    "navn": navn,
                    "grad": confidence_to_grad(conf),
                    "klokke": klokke,
                    "merknad": "",
                    "avstand": frame.distanceMeters,
                    "frameTime": frame.timeSeconds,
                    "frameBase64": frame.base64Jpeg,
                    "confidence": round(conf * 100),
                    "status": "pending",
                })

    return {"findings": findings}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
