"""Fair Task B test: feed the REAL ground-truth findings for several real
jobs into the report-writing prompt, using the dedicated Task B adapter —
isolates report quality from Task A accuracy. Prints the address with each
report so it can be compared against the real PDF."""
import csv
import json
import sys
import torch
from pathlib import Path
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

from wrc_classes import CLASS_MAP

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
ADAPTER = r"C:\rorinspektor-training\output_taskb_clean\final_lora_adapter"
# Adressene er kundeopplysninger og ligger ikke i koden. Oppgi dem som
# argumenter, skrevet slik de står i findings_with_video.json.
ADDRESSES = sys.argv[1:]
if not ADDRESSES:
    sys.exit('Bruk: python test_taskb_only.py "<adresse 1>" ["<adresse 2>" ...]')
INFO_KODER = {"LCA", "BDB", "BCA"}
KODE_TIL_ID = {kode: id_ for id_, (kode, _navn) in CLASS_MAP.items()}

findings_root = Path(r"C:\rorinspektor-training\reports_parsed")
findings = json.loads((findings_root / "findings_with_video.json").read_text(encoding="utf-8"))
mapping_rows = {}
with open(r"D:\rorinspektor\training\mapping\zapit_to_wrc_mapping.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row.get("include_in_training", "").strip().lower() == "true":
            mapping_rows[row["source_code"]] = row["target_kode"]


def fmt_obs(o):
    navn = CLASS_MAP.get(KODE_TIL_ID.get(o["kode"], ""), (o["kode"], o["kode"]))[1]
    return f"- {o['kode']} ({navn}): grad {o['grad']}/5, kl. {o['klokke']}, {o['merknad']}"


STIL_EKSEMPEL = """Eksempel på ekte rapportstil (kun til inspirasjon for tone og struktur — løpende
prosa, IKKE tabeller, IKKE plassholdere som [Dato]/[Lengde]):
"Bunnledningen er inspisert fra utvendig kum ved Brakkeriggen og frem til vavinkum, en
strekning på ca. 30 meter. Det er observert to lokale deformasjoner i rørledningen, ved
ca. 12 meter og 20 meter. Det anbefales å utføre punktreparasjon av begge de deformerte
områdene for å utbedre skadene og sikre videre funksjon på ledningen." """


def build_prompt(address, job_findings):
    defekter = [o for o in job_findings if o["kode"] not in INFO_KODER]
    info = [o for o in job_findings if o["kode"] in INFO_KODER]
    defekt_text = "\n".join(fmt_obs(o) for o in defekter) or "Ingen"
    info_text = "\n".join(fmt_obs(o) for o in info) or "Ingen"
    return f"""Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Adresse: {address}
Rørtype: Plast Ø110mm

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


bnb_config = BitsAndBytesConfig(
    load_in_4bit=True, bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True,
)
processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=512 * 512)
model = AutoModelForImageTextToText.from_pretrained(
    MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
)
model = PeftModel.from_pretrained(model, ADAPTER)
model.eval()

for address in ADDRESSES:
    job_findings = []
    for f in findings:
        if f["address"] != address:
            continue
        target_kode = mapping_rows.get(f["kode"])
        if not target_kode:
            continue
        job_findings.append({"kode": target_kode, "grad": f.get("gradering") or 3,
                              "klokke": f.get("klokke_fra") or 12, "merknad": f.get("observasjon") or ""})
    if not job_findings:
        print(f"\n(hoppet over {address} — ingen mappede funn)")
        continue

    prompt_text = build_prompt(address, job_findings)
    messages = [{"role": "user", "content": prompt_text}]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[prompt], return_tensors="pt").to("cuda:0")
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=400, do_sample=False)
    gen = out[:, inputs["input_ids"].shape[1]:]
    text = processor.batch_decode(gen, skip_special_tokens=True)[0]

    print(f"\n{'=' * 70}")
    print(f"ADRESSE: {address}  ({len(job_findings)} ekte funn)")
    print('=' * 70)
    print(text)
