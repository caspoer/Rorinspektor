"""End-to-end demo: run the fine-tuned model's Task A (per-frame defect
recognition) across all frames from one real job, then prompt the SAME
model (zero-shot, not fine-tuned for this) to write a full Norwegian report
from those findings — same report style as src/lib/anthropic.js.
"""
import json
import re
import sys
import torch
from pathlib import Path
from PIL import Image
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
ADAPTER = r"C:\rorinspektor-training\output_fresh_phase2\final_lora_adapter"
TASK_A_PROMPT = "Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen {\"observasjoner\": [{\"kode\", \"grad\" (1-5), \"klokke\" (12,1-11), \"merknad\", \"confidence\" (0-100)}]}. Returner {\"observasjoner\": []} hvis ingen avvik."
# Adressen er en kundeopplysning og ligger ikke i koden. Oppgi den som
# argument, skrevet slik den står i findings_with_video.json.
if len(sys.argv) != 2:
    sys.exit('Bruk: python demo_full_report.py "<adresse>"')
ADDRESS = sys.argv[1]

findings_root = Path(r"C:\rorinspektor-training\reports_parsed")
findings = json.loads((findings_root / "findings_with_video.json").read_text(encoding="utf-8"))
job_findings = [f for f in findings if f["address"] == ADDRESS and f["kode"] != "IA"]
print(f"{len(job_findings)} funn for {ADDRESS}")
if not job_findings:
    # Ingen funn betyr manglende datagrunnlag, ikke et rør uten skader.
    sys.exit("Ingen funn for denne adressen i findings_with_video.json. Sjekk at adressen er "
             "skrevet nøyaktig slik den står i filen. Rapport lages ikke.")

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


def generate(prompt_text, image=None, max_new_tokens=150, free_text=False):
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
    # Only apply it to the free-text report prompt, never to Task A JSON.
    gen_kwargs = {"max_new_tokens": max_new_tokens, "do_sample": False}
    if free_text:
        gen_kwargs.update(repetition_penalty=1.15, no_repeat_ngram_size=3)
    with torch.no_grad():
        out = model.generate(**inputs, **gen_kwargs)
    gen = out[:, inputs["input_ids"].shape[1]:]
    return processor.batch_decode(gen, skip_special_tokens=True)[0]


print("\n=== TASK A: modellens egne funn per bilde ===")
model_findings = []
undersokt = 0  # bilder som finnes og er sendt til modellen
tolket = 0     # modellsvar med en gyldig observasjoner-liste
for f in job_findings:
    src_rel = f.get("video_frame") or f.get("image")
    img_path = findings_root / src_rel
    if not img_path.exists():
        print(f"Mangler bilde: {img_path}")
        continue
    undersokt += 1
    img = Image.open(img_path).convert("RGB")
    raw = generate(TASK_A_PROMPT, image=img)
    print(f"\n[{f['posisjon_m']}m, fasit={f['kode']}] -> {raw.strip()}")
    m = re.search(r'\{.*\}', raw, re.DOTALL)
    if m:
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        observasjoner = parsed.get("observasjoner")
        if not isinstance(observasjoner, list) or not all(isinstance(o, dict) for o in observasjoner):
            # {} eller feil form er ingen vurdering. En tom liste er modellens «ingen avvik».
            print("Svaret mangler en gyldig observasjoner-liste og telles ikke som tolket.")
            continue
        tolket += 1
        for obs in observasjoner:
            obs["avstand"] = f["posisjon_m"]
            model_findings.append(obs)

print(f"\n{undersokt} av {len(job_findings)} bilder vurdert, {tolket} svar tolket, "
      f"{len(model_findings)} funn hentet ut fra modellens egne svar")
if tolket == 0:
    sys.exit("Ingen bilder ble vurdert med et tolkbart svar fra modellen. Rapport lages ikke, "
             "fordi «Ingen avvik registrert» da ville vært uten grunnlag.")
if tolket < len(job_findings):
    print(f"ADVARSEL: bare {tolket} av {len(job_findings)} funn har et tolket modellsvar.")

# Samme skille som src/constants/observations.js sin isInfoType(): disse kodene
# er IKKE avvik/skader — de er posisjonsmarkører brukt til planlegging (f.eks.
# ME markerer et materialskifte-punkt som brukes til å beregne meter
# strømpeforing ved rørfornying), og skal ikke omtales som "kritisk" eller
# noe som må "utbedres".
INFO_KODER = {"LCA", "BDB", "BCA"}

defekter = [o for o in model_findings if o.get("kode") not in INFO_KODER]
info_punkter = [o for o in model_findings if o.get("kode") in INFO_KODER]

def fmt(o):
    return f"- {o.get('kode','?')}: grad {o.get('grad','?')}/5, kl. {o.get('klokke','?')}, ved {o.get('avstand','?')}m. {o.get('merknad','')}"

defekt_text = "\n".join(fmt(o) for o in defekter) or "Ingen avvik registrert"
info_text = "\n".join(fmt(o) for o in info_punkter) or "Ingen"

# To korte, ekte utdrag fra to av rapportene
# som stil-/struktur-referanse — ikke noe modellen skal kopiere direkte.
STIL_EKSEMPEL = """Eksempel på ekte rapportstil (kun til inspirasjon for tone og struktur, ikke kopier innholdet):
"Bunnledningen er inspisert fra utvendig kum ved Brakkeriggen og frem til vavinkum, en strekning på ca. 30 meter.
Det er observert to lokale deformasjoner i rørledningen, ved ca. 12 meter og 20 meter. Det anbefales å utføre
punktreparasjon av begge de deformerte områdene for å utbedre skadene og sikre videre funksjon på ledningen." """

report_prompt = f"""Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Adresse: {ADDRESS}
Rørtype: Plast Ø110mm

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

print("\n=== TASK B: rapporttekst (zero-shot, IKKE finjustert for dette) ===")
report_text = generate(report_prompt, image=None, max_new_tokens=400, free_text=True)
print(report_text)
