"""Local inference server for the fine-tuned Qwen2.5-VL Rørinspektør adapters.

Mirrors server/main.py's conventions (ALLOWED_ORIGINS, no auth, single-user
self-hosted posture) and the request/response contracts already used by
src/lib/yolo.js (POST /analyze) and src/lib/anthropic.js (generateReport,
here as POST /generate-report) — so this is a drop-in 4th AI provider.

One base model, two LoRA adapters loaded simultaneously (peft multi-adapter),
switched per request with model.set_adapter(...) — avoids loading the 3B
base model twice.

Run: C:\\rorinspektor-training\\venv\\Scripts\\python.exe main.py
"""
import base64
import io
import json
import os
import re
import time
from threading import RLock
from pathlib import Path
from typing import List, Optional

import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "training"))
from wrc_classes import CLASS_MAP

if __package__:
    from .live_overlay import read_overlay
else:
    from live_overlay import read_overlay

MODEL_NAME = os.environ.get("RI_MODEL_PATH", "Qwen/Qwen2.5-VL-3B-Instruct")
ADAPTER_TASK_A = r"C:\rorinspektor-training\output_fresh_phase2\final_lora_adapter"
ADAPTER_TASK_B = r"C:\rorinspektor-training\output_taskb_clean\final_lora_adapter"
MAX_PIXELS = 512 * 512
INFO_KODER = {"LCA", "BDB", "BCA"}
KODE_TIL_ID = {kode: id_ for id_, (kode, _navn) in CLASS_MAP.items()}

TASK_A_PROMPT = ("Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen "
                  "{\"observasjoner\": [{\"kode\", \"grad\" (1-5), \"klokke\" (12,1-11), \"merknad\", \"confidence\" (0-100)}]}. "
                  "Returner {\"observasjoner\": []} hvis ingen avvik.")

STIL_EKSEMPEL = """Eksempel på ekte rapportstil (kun til inspirasjon for tone og struktur — løpende
prosa, IKKE tabeller, IKKE plassholdere som [Dato]/[Lengde]):
"Bunnledningen er inspisert fra utvendig kum ved Brakkeriggen og frem til vavinkum, en
strekning på ca. 30 meter. Det er observert to lokale deformasjoner i rørledningen, ved
ca. 12 meter og 20 meter. Det anbefales å utføre punktreparasjon av begge de deformerte
områdene for å utbedre skadene og sikre videre funksjon på ledningen." """

app = FastAPI(title="Rørinspektør VLM Server")

_allowed_origins = os.environ.get("ALLOWED_ORIGINS", "*")
CORS_ORIGINS = ["*"] if _allowed_origins == "*" else [o.strip() for o in _allowed_origins.split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

_model = None
_processor = None
_model_lock = RLock()


def get_model():
    global _model, _processor
    if _model is None:
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True,
        )
        processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=MAX_PIXELS)
        base = AutoModelForImageTextToText.from_pretrained(
            MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
        )
        model = PeftModel.from_pretrained(base, ADAPTER_TASK_A, adapter_name="taska")
        model.load_adapter(ADAPTER_TASK_B, adapter_name="taskb")
        model.eval()
        _model, _processor = model, processor
        print("[vlm_server] Model + begge adaptere lastet.")
    return _model, _processor


def generate(model, processor, prompt_text, image=None, max_new_tokens=200, free_text=False):
    if image is not None:
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt_text}]}]
    else:
        messages = [{"role": "user", "content": prompt_text}]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    if image is not None:
        inputs = processor(text=[prompt], images=[image], return_tensors="pt").to("cuda:0")
    else:
        inputs = processor(text=[prompt], return_tensors="pt").to("cuda:0")
    gen_kwargs = {"max_new_tokens": max_new_tokens, "do_sample": False}
    if free_text:
        gen_kwargs.update(repetition_penalty=1.15, no_repeat_ngram_size=3)
    with torch.no_grad():
        out = model.generate(**inputs, **gen_kwargs)
    gen = out[:, inputs["input_ids"].shape[1]:]
    return processor.batch_decode(gen, skip_special_tokens=True)[0]


def confidence_to_grad(conf):
    if conf >= 80: return 5
    if conf >= 65: return 4
    if conf >= 50: return 3
    return 2


class Frame(BaseModel):
    base64Jpeg: str
    timeSeconds: float
    distanceMeters: float


class AnalyzeRequest(BaseModel):
    frames: List[Frame]
    dim: Optional[str] = "150"
    material: Optional[str] = "Plast"


class Observation(BaseModel):
    kode: str
    grad: Optional[int] = 3
    klokke: Optional[str] = "12"
    merknad: Optional[str] = ""
    avstand: Optional[float] = None


class GenerateReportRequest(BaseModel):
    job: dict
    confirmedObs: List[Observation]


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_NAME, "adapters": ["taska", "taskb"]}


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    findings = []
    for frame in req.frames:
        img_bytes = base64.b64decode(frame.base64Jpeg)
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

        with _model_lock:
            model, processor = get_model()
            model.set_adapter("taska")
            raw = generate(model, processor, TASK_A_PROMPT, image=img, max_new_tokens=150)
        print(f"[analyze] t={frame.timeSeconds:.1f}s raw={raw!r}")
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            print(f"[analyze]   -> SKIPPED (no JSON braces found)")
            raise HTTPException(502, "VLM-svar mangler gyldig JSON; bildet er ikke vurdert.")
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            print(f"[analyze]   -> SKIPPED (json decode error: {e})")
            raise HTTPException(502, "VLM-svar kunne ikke tolkes; bildet er ikke vurdert.") from e
        if not isinstance(parsed, dict) or not isinstance(parsed.get("observasjoner"), list) or not all(isinstance(o, dict) for o in parsed["observasjoner"]):
            raise HTTPException(502, "VLM-svar har ugyldig observasjonsliste; bildet er ikke vurdert.")
        if not parsed.get("observasjoner"):
            print(f"[analyze]   -> parsed OK, 0 observasjoner")

        # OCR only candidate frames: no extra OCR cost on frames with no proposal.
        observations = parsed.get("observasjoner", [])
        overlay = read_overlay(img) if observations else {}
        for obs in observations:
            kode = obs.get("kode", "")
            id_ = KODE_TIL_ID.get(kode)
            navn = CLASS_MAP.get(id_, (kode, kode))[1] if id_ else kode
            conf = obs.get("confidence", 50)
            findings.append({
                "id": f"OBS-{int(frame.timeSeconds * 1000)}-{kode}",
                "kode": kode, "type": id_ or kode, "navn": navn,
                "grad": obs.get("grad") or confidence_to_grad(conf),
                "klokke": str(obs.get("klokke", "12")),
                "merknad": obs.get("merknad", ""),
                **overlay, "frameTime": frame.timeSeconds,
                "frameBase64": frame.base64Jpeg,
                "confidence": conf, "status": "pending",
            })

    return {"findings": findings}


@app.post("/generate-report")
def generate_report(req: GenerateReportRequest):
    defekter = [o for o in req.confirmedObs if o.kode not in INFO_KODER]
    info = [o for o in req.confirmedObs if o.kode in INFO_KODER]

    def fmt(o):
        id_ = KODE_TIL_ID.get(o.kode)
        navn = CLASS_MAP.get(id_, (o.kode, o.kode))[1] if id_ else o.kode
        avstand = f"{o.avstand}m" if o.avstand is not None else "?"
        return f"- {o.kode} ({navn}): grad {o.grad}/5, kl. {o.klokke}, ved {avstand}. {o.merknad}"

    defekt_text = "\n".join(fmt(o) for o in defekter) or "Ingen"
    info_text = "\n".join(fmt(o) for o in info) or "Ingen"
    job = req.job

    prompt = f"""Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Adresse: {job.get('addr', '')}
Rørtype: {job.get('rortype', 'Plast')} Ø{job.get('dim', '150')}mm

Faktiske avvik/skader ({len(defekter)} stk) — dette er det som faktisk er galt med røret:
{defekt_text}

Informasjonspunkter ({len(info)} stk) — IKKE avvik, kun posisjonsmarkører brukt til
planlegging (f.eks. beregne meter strømpeforing ved rørfornying):
{info_text}

{STIL_EKSEMPEL}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering — kun basert på de faktiske avvikene/skadene over
3. Anbefalt tiltak — bruk begrepet "utbedring", ikke "ombygging"

Skriv som løpende, flytende prosa. Faglig og kortfattet. Ingen intro som "Her er rapporten"."""

    with _model_lock:
        model, processor = get_model()
        model.set_adapter("taskb")
        text = generate(model, processor, prompt, image=None, max_new_tokens=500, free_text=True)
    return {"report": text.strip()}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
