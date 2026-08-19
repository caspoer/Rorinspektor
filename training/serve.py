"""FastAPI-wrapper rundt den finjusterte Qwen2.5-VL-3B + LoRA-pipelinen fra
demo_full_report.py: Task A (bilde -> strukturerte avvik som JSON) etterfulgt
av Task B (avvik -> ferdig norsk rapporttekst), som ett HTTP-endepunkt.

IKKE start denne serveren mens en treningskjøring bruker GPU-en
(sjekk `nvidia-smi` først) — modellinnlasting her konkurrerer om samme VRAM.

Kjør lokalt: uvicorn serve:app --host 0.0.0.0 --port 8001
"""
import base64
import io
import json
import os
import re
import threading
from typing import Any, List, Optional

import torch
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

from tiltak import tiltakstekst

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
TASK_A_ADAPTER_PATH = os.environ.get(
    "VLM_TASK_A_ADAPTER_PATH",
    r"C:\rorinspektor-training\output_v4\best_lora_adapter",
)
TASK_B_ADAPTER_PATH = os.environ.get(
    "VLM_TASK_B_ADAPTER_PATH",
    r"C:\rorinspektor-training\output_taskb_clean\final_lora_adapter",
)
REPORT_MODE = os.environ.get("VLM_REPORT_MODE", "template").strip().lower()

TASK_A_PROMPT = (
    "Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen "
    '{"observasjoner": [{"kode", "grad" (1-5), "klokke" (12,1-11), "merknad", "confidence" (0-100)}]}. '
    'Returner {"observasjoner": []} hvis ingen avvik.'
)

# Samme skille som src/constants/observations.js sin isInfoType(): disse kodene
# er posisjonsmarkører, ikke avvik/skader.
INFO_KODER = {"LCA", "BDB", "BCA"}

STIL_EKSEMPEL = """Eksempel på ekte rapportstil (kun til inspirasjon for tone og struktur, ikke kopier innholdet):
"Bunnledningen er inspisert fra utvendig kum ved Brakkeriggen og frem til vavinkum, en strekning på ca. 30 meter.
Det er observert to lokale deformasjoner i rørledningen, ved ca. 12 meter og 20 meter. Det anbefales å utføre
punktreparasjon av begge de deformerte områdene for å utbedre skadene og sikre videre funksjon på ledningen." """

app = FastAPI(title="Rørinspektør VLM-server")

# Samme åpne-som-standard CORS-mønster som server/main.py: se ALLOWED_ORIGINS der.
_allowed_origins = os.environ.get("ALLOWED_ORIGINS", "*")
CORS_ORIGINS = ["*"] if _allowed_origins == "*" else [o.strip() for o in _allowed_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

_model = None
_processor = None
_model_lock = threading.Lock()


def get_model():
    global _model, _processor
    if _model is None:
        for adapter_path in (TASK_A_ADAPTER_PATH, TASK_B_ADAPTER_PATH):
            if not os.path.isdir(adapter_path):
                raise FileNotFoundError(f"Mangler VLM-adapter: {adapter_path}")
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True,
        )
        _processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=512 * 512)
        base = AutoModelForImageTextToText.from_pretrained(
            MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
        )
        _model = PeftModel.from_pretrained(base, TASK_A_ADAPTER_PATH, adapter_name="task_a")
        _model.load_adapter(TASK_B_ADAPTER_PATH, adapter_name="task_b")
        _model.eval()
        print(f"[VLM] Loaded {MODEL_NAME} + task_a and task_b adapters")
    return _model, _processor


def generate(prompt_text, image=None, max_new_tokens=150, free_text=False, adapter_name="task_a"):
    model, processor = get_model()
    # The model object has active-adapter state, so serialized generation is
    # required when image analysis and report generation arrive concurrently.
    with _model_lock:
        model.set_adapter(adapter_name)
        if image is not None:
            messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt_text}]}]
        else:
            messages = [{"role": "user", "content": prompt_text}]
        prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        if image is not None:
            inputs = processor(text=[prompt], images=[image], return_tensors="pt").to("cuda:0")
        else:
            inputs = processor(text=[prompt], return_tensors="pt").to("cuda:0")
        # repetition_penalty/no_repeat_ngram punish repeated tokens — fine for
        # prose, actively harmful for JSON (which MUST repeat punctuation).
        gen_kwargs = {"max_new_tokens": max_new_tokens, "do_sample": False}
        if free_text:
            gen_kwargs.update(repetition_penalty=1.15, no_repeat_ngram_size=3)
        with torch.no_grad():
            out = model.generate(**inputs, **gen_kwargs)
        generated = out[:, inputs["input_ids"].shape[1]:]
        return processor.batch_decode(generated, skip_special_tokens=True)[0]


def fmt(o):
    return f"- {o.get('kode', '?')}: grad {o.get('grad', '?')}/5, kl. {o.get('klokke', '?')}, ved {o.get('avstand', '?')}m. {o.get('merknad', '')}"


class ImageInput(BaseModel):
    base64Jpeg: str
    avstand: Optional[float] = None


class FrameInput(ImageInput):
    timeSeconds: float = 0.0
    distanceMeters: Optional[float] = None


class AnalyzeRequest(BaseModel):
    frames: List[FrameInput]
    dim: Optional[str] = None
    material: Optional[str] = None


class GenerateReportRequest(BaseModel):
    job: dict[str, Any]
    confirmedObs: List[dict[str, Any]]


class VlmReportRequest(BaseModel):
    images: List[ImageInput]
    adresse: Optional[str] = None
    rortype: Optional[str] = None


def _parse_observations(raw: str) -> list[dict[str, Any]]:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return []
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    observations = parsed.get("observasjoner")
    return observations if isinstance(observations, list) else []


def _findings_for_frames(frames: List[FrameInput]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for frame in frames:
        image_bytes = base64.b64decode(frame.base64Jpeg)
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        raw = generate(TASK_A_PROMPT, image=image, adapter_name="task_a")
        distance = frame.distanceMeters if frame.distanceMeters is not None else frame.avstand
        for index, observation in enumerate(_parse_observations(raw), start=1):
            code = str(observation.get("kode", "")).strip().upper()
            if not code:
                continue
            try:
                grade = min(5, max(1, int(observation.get("grad", 3))))
            except (TypeError, ValueError):
                grade = 3
            try:
                confidence = min(100, max(0, int(observation.get("confidence", 50))))
            except (TypeError, ValueError):
                confidence = 50
            findings.append({
                "id": f"VLM-{int(frame.timeSeconds * 1000)}-{index}",
                "kode": code,
                "type": code,
                "navn": code,
                "grad": grade,
                "klokke": str(observation.get("klokke", "12")),
                "merknad": str(observation.get("merknad", "")),
                "avstand": distance,
                "frameTime": frame.timeSeconds,
                "frameBase64": frame.base64Jpeg,
                "confidence": confidence,
                "status": "pending",
            })
    return findings


def _report_prompt(job: dict[str, Any], observations: List[dict[str, Any]]) -> str:
    defects = [observation for observation in observations if observation.get("kode") not in INFO_KODER]
    information = [observation for observation in observations if observation.get("kode") in INFO_KODER]
    defect_text = "\n".join(fmt(observation) for observation in defects) or "Ingen avvik registrert"
    info_text = "\n".join(fmt(observation) for observation in information) or "Ingen"
    return f"""Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Kunde: {job.get('kunde', 'Ukjent kunde')}
Adresse: {job.get('addr', job.get('adresse', 'Ukjent adresse'))}
Lednings-ID: {job.get('ledId', 'Ukjent')}
Fra kum: {job.get('fraKum', 'Ukjent')} → Til kum: {job.get('tilKum', 'Ukjent')}
Rørtype: {job.get('rortype', 'Ukjent')} Ø{job.get('dim', 'ukjent')}mm, lengde {job.get('lengde', 'ukjent')}m
Operatør: {job.get('operatør', 'Ukjent')}, Firma: {job.get('firma', 'Ukjent')}
Dato: {job.get('dato', 'Ukjent')}

Faktiske avvik/skader ({len(defects)} stk):
{defect_text}

Informasjonspunkter ({len(information)} stk) er posisjonsmarkører, ikke avvik:
{info_text}

{STIL_EKSEMPEL}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering — kun basert på de faktiske avvikene/skadene over
3. Anbefalt tiltak — bruk begrepet "utbedring", ikke "ombygging"

Faglig, flytende og kortfattet. Ingen punktlister med gjentakelser. Ingen intro som "Her er rapporten"."""


def _template_report(job: dict[str, Any], observations: List[dict[str, Any]]) -> str:
    """Write a traceable draft from reviewed facts, without invented details."""
    address = job.get("addr", job.get("adresse", "ukjent adresse"))
    line_id = job.get("ledId", "ukjent lednings-ID")
    pipe = f"{job.get('rortype', 'ukjent rørtype')} Ø{job.get('dim', 'ukjent')} mm"
    start = job.get("fraKum", "ukjent startpunkt")
    end = job.get("tilKum", "ukjent endepunkt")
    defects = [observation for observation in observations if observation.get("kode") not in INFO_KODER]
    information = [observation for observation in observations if observation.get("kode") in INFO_KODER]
    header = (
        f"Rørledning {line_id} ved {address} er registrert som {pipe}. "
        f"Inspeksjonen er gjennomgått fra {start} til {end}."
    )
    if defects:
        finding_lines = []
        for observation in defects:
            distance = observation.get("avstand")
            location = f" ved {distance} m" if distance is not None else ""
            note = str(observation.get("merknad", "")).strip()
            suffix = f". {note.rstrip('.')}" + "." if note else "."
            finding_lines.append(
                f"{observation.get('kode', 'UKJENT')}, grad {observation.get('grad', 'ukjent')}/5{location}{suffix}"
            )
        condition = "Følgende bekreftede avvik er registrert: " + " ".join(finding_lines)
        highest = max((int(observation.get("grad", 0) or 0) for observation in defects), default=0)
        assessment = (
            "Tilstandsvurdering: Minst ett avvik er registrert med høy alvorlighetsgrad og bør prioriteres for utbedring."
            if highest >= 4
            else "Tilstandsvurdering: De registrerte avvikene bør vurderes og planlegges utbedret ut fra alvorlighetsgrad og stedlig kontroll."
        )
    else:
        condition = "Ingen bekreftede avvik er registrert i denne gjennomgangen."
        assessment = "Tilstandsvurdering: Resultatet må godkjennes av ansvarlig inspektør før rapporten brukes eksternt."
    info_text = ""
    if information:
        info_text = " Informasjonspunkter registrert for oppmåling: " + ", ".join(
            str(observation.get("kode", "UKJENT")) for observation in information
        ) + "."
    return "\n\n".join((header, condition + info_text, assessment, "Anbefalt tiltak:\n" + tiltakstekst(observations)))


def _generate_report(job: dict[str, Any], observations: List[dict[str, Any]]) -> str:
    if REPORT_MODE != "ai":
        return _template_report(job, observations)
    return generate(_report_prompt(job, observations), image=None, max_new_tokens=400, free_text=True, adapter_name="task_b").strip()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model": MODEL_NAME,
        "task_a_adapter": TASK_A_ADAPTER_PATH,
        "task_b_adapter": TASK_B_ADAPTER_PATH,
        "report_mode": REPORT_MODE,
        "loaded": _model is not None,
    }


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    return {"findings": _findings_for_frames(req.frames)}


@app.post("/generate-report")
def generate_report(req: GenerateReportRequest):
    return {"report": _generate_report(req.job, req.confirmedObs)}


@app.post("/vlm-report")
def vlm_report(req: VlmReportRequest):
    frames = [FrameInput(base64Jpeg=image.base64Jpeg, avstand=image.avstand) for image in req.images]
    findings = _findings_for_frames(frames)
    return {
        "findings": findings,
        "reportText": _generate_report({"adresse": req.adresse, "rortype": req.rortype}, findings),
    }
