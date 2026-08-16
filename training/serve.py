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
from typing import List, Optional

import torch
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
ADAPTER_PATH = os.environ.get("VLM_ADAPTER_PATH", r"C:\rorinspektor-training\output_taskb\final_lora_adapter")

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


def get_model():
    global _model, _processor
    if _model is None:
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True,
        )
        _processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=512 * 512)
        base = AutoModelForImageTextToText.from_pretrained(
            MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
        )
        _model = PeftModel.from_pretrained(base, ADAPTER_PATH)
        _model.eval()
        print(f"[VLM] Loaded {MODEL_NAME} + adapter {ADAPTER_PATH}")
    return _model, _processor


def generate(prompt_text, image=None, max_new_tokens=150, free_text=False):
    model, processor = get_model()
    if image is not None:
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt_text}]}]
    else:
        messages = [{"role": "user", "content": prompt_text}]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    if image is not None:
        inputs = processor(text=[prompt], images=[image], return_tensors="pt").to("cuda:0")
    else:
        inputs = processor(text=[prompt], return_tensors="pt").to("cuda:0")
    # repetition_penalty/no_repeat_ngram punish repeated tokens — fine for free
    # prose, actively harmful for JSON (which MUST repeat quotes/colons/commas).
    gen_kwargs = {"max_new_tokens": max_new_tokens, "do_sample": False}
    if free_text:
        gen_kwargs.update(repetition_penalty=1.15, no_repeat_ngram_size=3)
    with torch.no_grad():
        out = model.generate(**inputs, **gen_kwargs)
    gen = out[:, inputs["input_ids"].shape[1]:]
    return processor.batch_decode(gen, skip_special_tokens=True)[0]


def fmt(o):
    return f"- {o.get('kode', '?')}: grad {o.get('grad', '?')}/5, kl. {o.get('klokke', '?')}, ved {o.get('avstand', '?')}m. {o.get('merknad', '')}"


class ImageInput(BaseModel):
    base64Jpeg: str
    avstand: Optional[float] = None


class VlmReportRequest(BaseModel):
    images: List[ImageInput]
    adresse: Optional[str] = None
    rortype: Optional[str] = None


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_NAME, "adapter": ADAPTER_PATH, "loaded": _model is not None}


@app.post("/vlm-report")
def vlm_report(req: VlmReportRequest):
    findings = []
    for img_in in req.images:
        img_bytes = base64.b64decode(img_in.base64Jpeg)
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        raw = generate(TASK_A_PROMPT, image=img)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            continue
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        for obs in parsed.get("observasjoner", []):
            if img_in.avstand is not None:
                obs["avstand"] = img_in.avstand
            findings.append(obs)

    defekter = [o for o in findings if o.get("kode") not in INFO_KODER]
    info_punkter = [o for o in findings if o.get("kode") in INFO_KODER]

    defekt_text = "\n".join(fmt(o) for o in defekter) or "Ingen avvik registrert"
    info_text = "\n".join(fmt(o) for o in info_punkter) or "Ingen"

    report_prompt = f"""Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Adresse: {req.adresse or 'Ukjent adresse'}
Rørtype: {req.rortype or 'Ukjent'}

Faktiske avvik/skader ({len(defekter)} stk) — dette er det som faktisk er galt med røret:
{defekt_text}

Informasjonspunkter ({len(info_punkter)} stk) — IKKE avvik. Dette er posisjonsmarkører
(f.eks. materialskifte, retningsendring, tilkobling) som brukes til planlegging —
for eksempel til å beregne hvor mange meter strømpeforing som må bestilles ved
rørfornying, eller til å vite hva et utbedringslag må ha med seg. Ikke omtal disse
som "kritisk", "avvik" eller noe som må "utbedres" i seg selv:
{info_text}

{STIL_EKSEMPEL}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering — kun basert på de faktiske avvikene/skadene over
3. Anbefalt tiltak — bruk begrepet "utbedring", ikke "ombygging"

Faglig, flytende og kortfattet, i tråd med stilen i eksempelet. Ingen punktlister med
gjentakelser. Ingen intro som "Her er rapporten"."""

    report_text = generate(report_prompt, image=None, max_new_tokens=400, free_text=True)

    return {"findings": findings, "reportText": report_text.strip()}
