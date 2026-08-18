"""Evaluering av Task A — observasjonsgjenkjenning.

Forrige versjon rapporterte ett tall: "treffsikkerhet". To problemer med det.

For det første kjørte den mot vlm_val.jsonl og kalte det "ekte holdout".
Målingen viste at 92 % av valideringsradene delte visuelt opphav med
treningssettet og 207 bildefiler lå identisk i begge. Tallene målte
memorering. Denne versjonen kjører mot vlm_test.jsonl, som er hele
adresser holdt utenfor.

For det andre er treffsikkerhet per klasse det samme som GJENKALL. Uten
PRESISJON ser man ikke det motsatte feilmønsteret: en modell som roper
"DEB" på alt får 100 % gjenkall på DEB og ser utmerket ut, selv om den er
ubrukelig. Denne versjonen regner presisjon, gjenkall og F1 per klasse,
makro-F1 over klassene, og en forvekslingsmatrise.

Måler i tillegg det modellen faktisk skal levere:
  - avvik vs. normalt rør (den binære beslutningen som avgjør om et funn
    i det hele tatt havner i rapporten)
  - avvik vs. informasjonspunkt (LCA/BDB/BCA er ikke skader, men skal
    registreres for planlegging av strømpeforing)
  - alvorlighetsgrad: treff og gjennomsnittlig avvik, kun på eksempler
    der fasiten har en ekte grad
  - andel svar som er gyldig JSON i riktig skjema

Bruk:
    C:\\rorinspektor-training\\venv\\Scripts\\python.exe eval_taskA.py ^
        --adapter C:\\rorinspektor-training\\output_v3\\best_lora_adapter ^
        --test C:\\rorinspektor-training\\data_v3\\vlm_test.jsonl ^
        --data-root C:\\rorinspektor-training\\data_v3 ^
        --json-ut C:\\rorinspektor-training\\eval_v3.json

Sammenlign to adaptere (f.eks. før/etter maskeringsfiksen) ved å kjøre to
ganger med ulik --adapter og ulik --json-ut.
"""
from __future__ import annotations

import argparse
import json
import random
import time
import re
from collections import Counter, defaultdict
from pathlib import Path

import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
INFO_KODER = {"LCA", "BDB", "BCA"}
NORMAL = "(normalt rør)"


class _Tee:
    """Skriv alt til både konsoll og loggfil.

    Loggingen ligger i Python og ikke som et rør i .bat-filen med vilje:
    et rør i cmd overskriver %ERRORLEVEL% med exit-koden til det siste
    leddet i røret, og da slutter revisjonsporten i kjor_trening.bat å
    virke — den ville sluppet en trening gjennom på et datasett med
    lekkasje.
    """

    def __init__(self, strøm, sti):
        self.strøm = strøm
        self.fil = open(sti, "a", encoding="utf-8", buffering=1)

    def write(self, s):
        self.strøm.write(s)
        self.fil.write(s)
        return len(s)

    def flush(self):
        self.strøm.flush()
        self.fil.flush()


def start_logg(sti):
    if not sti:
        return
    import sys as _sys
    _sys.stdout = _Tee(_sys.stdout, sti)
    _sys.stderr = _Tee(_sys.stderr, sti)
    print(f"--- logg startet {time.strftime('%Y-%m-%d %H:%M:%S')} -> {sti} ---", flush=True)


def hent_prompt(rader, overstyr=None):
    """Bruk prompten fra datasettet, ikke en kopi i dette skriptet.

    En prompt som har glidd fra hverandre mellom trening og evaluering er
    en stille feilkilde: modellen svarer på et litt annet spørsmål enn den
    ble trent på, og tallene blir for lave uten at noe ser galt ut.
    """
    if overstyr:
        return overstyr
    prompter = {r["messages"][0]["content"].replace("<image>", "") for r in rader if r.get("images")}
    if len(prompter) != 1:
        raise SystemExit(f"FEIL: forventet én prompt i testsettet, fant {len(prompter)}. "
                         f"Oppgi --prompt eksplisitt.")
    return prompter.pop()


def last_test(sti, data_root, n, seed):
    rader = [json.loads(l) for l in open(sti, encoding="utf-8")]
    task_a = [r for r in rader if r.get("images")]
    prompt = hent_prompt(task_a)

    random.Random(seed).shuffle(task_a)
    if n:
        task_a = task_a[:n]

    ut = []
    for r in task_a:
        obs = json.loads(r["messages"][1]["content"])["observasjoner"]
        maskert = set(r.get("masker_felt") or [])
        navn = r["images"][0].split("/")[-1]
        kilde = next((k for k in ("vidnormal", "zapit", "report", "normal", "app")
                      if navn.startswith(k + "_")), "ukjent")
        ut.append({
            "kilde": kilde,
            "bilde": Path(data_root) / r["images"][0],
            "kode": obs[0]["kode"] if obs else None,
            "type": obs[0].get("type") if obs else None,
            # Grad telles kun når fasiten faktisk har en ekte verdi.
            "grad": obs[0].get("grad") if obs and "grad" not in maskert else None,
        })
    return ut, prompt


def parse_svar(rå):
    """Returner (observasjoner, gyldig_json). Modellen kan ramle ut av
    skjemaet; det skal telles, ikke skjules."""
    m = re.search(r"\{.*\}", rå, re.DOTALL)
    if not m:
        return [], False
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return [], False
    obs = d.get("observasjoner")
    if not isinstance(obs, list):
        return [], False
    return [o for o in obs if isinstance(o, dict)], True


def pr_f1(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def skriv_matrise(matrise, etiketter):
    print("\nForvekslingsmatrise (rad = fasit, kolonne = predikert):")
    bredde = max(len(e) for e in etiketter) + 1
    print(" " * bredde + "".join(f"{e[:6]:>7}" for e in etiketter))
    for fasit in etiketter:
        rad = "".join(f"{matrise[fasit].get(pred, 0):>7}" for pred in etiketter)
        print(f"{fasit:<{bredde}}{rad}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--test", required=True, help="vlm_test.jsonl — hele adresser holdt ut")
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--n", type=int, default=0, help="0 = hele testsettet")
    ap.add_argument("--seed", type=int, default=123)
    ap.add_argument("--prompt", default=None, help="overstyr prompten fra datasettet")
    ap.add_argument("--max-new-tokens", type=int, default=120)
    ap.add_argument("--json-ut", default=None, help="skriv alle tall til en JSON-fil")
    ap.add_argument("--stille", action="store_true", help="ikke skriv linje per eksempel")
    ap.add_argument("--log", default=None, help="skriv all utskrift til denne filen i tillegg til konsollet")
    args = ap.parse_args()
    start_logg(args.log)

    prøver, prompt = last_test(args.test, args.data_root, args.n, args.seed)
    print(f"Evaluerer {len(prøver)} Task A-eksempler fra {args.test}")
    print(f"Prompt hentet fra datasettet: {prompt[:90]}...")

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                            bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=512 * 512)
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL_NAME, quantization_config=bnb, device_map="cuda:0", dtype=torch.bfloat16)
    model = PeftModel.from_pretrained(model, args.adapter)
    model.eval()

    resultater = []
    manglende_bilder = 0

    for i, p in enumerate(prøver):
        if not p["bilde"].exists():
            manglende_bilder += 1
            continue
        img = Image.open(p["bilde"]).convert("RGB")
        meldinger = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt}]}]
        tekst = processor.apply_chat_template(meldinger, tokenize=False, add_generation_prompt=True)
        inputs = processor(text=[tekst], images=[img], return_tensors="pt").to("cuda:0")
        with torch.no_grad():
            ut = model.generate(**inputs, max_new_tokens=args.max_new_tokens, do_sample=False)
        rå = processor.batch_decode(ut[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]

        obs, gyldig = parse_svar(rå)
        pred_koder = [o.get("kode") for o in obs if o.get("kode")]
        fasit = p["kode"]
        treff = next((o for o in obs if o.get("kode") == fasit), None) if fasit else None

        resultater.append({
            "kilde": p["kilde"], "fasit": fasit, "pred": set(pred_koder),
            "pred_liste": pred_koder, "gyldig": gyldig,
            "type_fasit": p["type"], "type_pred": treff.get("type") if treff else None,
            "grad_fasit": p["grad"], "grad_pred": treff.get("grad") if treff else None,
        })

        if not args.stille:
            ok = (fasit and fasit in pred_koder) or (not fasit and not pred_koder)
            print(f"[{i+1}/{len(prøver)}] {p['kilde']:<9} fasit={fasit or 'normal'} "
                  f"pred={pred_koder or 'ingen'} {'OK' if ok else 'FEIL'}")

    # --- rapportering -------------------------------------------------
    def blokk(navn, rader, forklaring=""):
        if not rader:
            print(f"\n--- {navn}: ingen eksempler ---")
            return None
        tp = Counter(); fp = Counter(); fn = Counter()
        matrise = defaultdict(Counter)
        b_tp = b_fp = b_fn = b_tn = 0
        n_gyldig = sum(r["gyldig"] for r in rader)
        grad_treff = grad_n = grad_sum = 0
        type_treff = type_n = 0

        for r in rader:
            fasit_sett = {r["fasit"]} if r["fasit"] else set()
            for k in fasit_sett & r["pred"]:
                tp[k] += 1
            for k in r["pred"] - fasit_sett:
                fp[k] += 1
            for k in fasit_sett - r["pred"]:
                fn[k] += 1
            matrise[r["fasit"] or NORMAL][(r["pred_liste"] or [NORMAL])[0]] += 1

            if r["fasit"] and r["pred"]:
                b_tp += 1
            elif r["fasit"]:
                b_fn += 1
            elif r["pred"]:
                b_fp += 1
            else:
                b_tn += 1

            if r["type_fasit"] and r["type_pred"]:
                type_n += 1
                type_treff += int(r["type_pred"] == r["type_fasit"])
            if r["grad_fasit"] is not None and isinstance(r["grad_pred"], (int, float)):
                grad_n += 1
                grad_treff += int(int(r["grad_pred"]) == int(r["grad_fasit"]))
                grad_sum += abs(int(r["grad_pred"]) - int(r["grad_fasit"]))

        klasser = sorted(set(tp) | set(fp) | set(fn))
        print("\n" + "=" * 74)
        print(f"{navn}  (n={len(rader)})")
        if forklaring:
            print(f"  {forklaring}")
        print("=" * 74)
        print(f"  gyldig JSON: {n_gyldig}/{len(rader)} = {100*n_gyldig/len(rader):.1f} %")

        bp, br, bf = pr_f1(b_tp, b_fp, b_fn)
        print(f"\n  Binært — er det noe å rapportere?")
        print(f"    presisjon {bp:.3f}   gjenkall {br:.3f}   F1 {bf:.3f}")
        print(f"    funnet {b_tp}, oversett {b_fn}, falsk alarm {b_fp}, riktig blank {b_tn}")

        f1_sum = 0.0
        if klasser:
            print(f"\n  {'kode':<8}{'type':<6}{'n':>5}{'presisjon':>11}{'gjenkall':>10}{'F1':>8}")
            for k in klasser:
                p_, r_, f_ = pr_f1(tp[k], fp[k], fn[k])
                f1_sum += f_
                print(f"  {k:<8}{'info' if k in INFO_KODER else 'avvik':<6}"
                      f"{tp[k]+fn[k]:>5}{p_:>11.3f}{r_:>10.3f}{f_:>8.3f}")
        makro = f1_sum / len(klasser) if klasser else 0.0
        _, _, mikro = pr_f1(sum(tp.values()), sum(fp.values()), sum(fn.values()))
        print(f"\n  makro-F1 {makro:.3f}   mikro-F1 {mikro:.3f}")

        if type_n:
            print(f"  avvik vs. info: {type_treff}/{type_n} = {100*type_treff/type_n:.1f} % riktig")
        if grad_n:
            print(f"  alvorlighetsgrad: {grad_treff}/{grad_n} = {100*grad_treff/grad_n:.1f} % eksakt, "
                  f"snittavvik {grad_sum/grad_n:.2f} trinn")
            if grad_n < 30:
                print(f"    MERK: kun {grad_n} eksempler med ekte grad — tallet er svært usikkert.")
        else:
            print("  alvorlighetsgrad: ingen eksempler med ekte grad i denne delmengden.")

        etiketter = sorted(set(matrise) | {k for r in matrise.values() for k in r})
        if 1 < len(etiketter) <= 16:
            skriv_matrise(matrise, etiketter)

        return {"n": len(rader), "json_gyldig": n_gyldig / len(rader),
                "binaert": {"presisjon": bp, "gjenkall": br, "f1": bf,
                            "tp": b_tp, "fn": b_fn, "fp": b_fp, "tn": b_tn},
                "makro_f1": makro, "mikro_f1": mikro,
                "per_kode": {k: dict(zip(("presisjon", "gjenkall", "f1"), pr_f1(tp[k], fp[k], fn[k])),
                                     n=tp[k] + fn[k]) for k in klasser},
                "type_riktig": (type_treff / type_n) if type_n else None,
                "grad_n": grad_n,
                "grad_eksakt": (grad_treff / grad_n) if grad_n else None,
                "grad_snittavvik": (grad_sum / grad_n) if grad_n else None}

    print("\n" + "#" * 74)
    print(f"# RESULTAT — adapter: {args.adapter}")
    if manglende_bilder:
        print(f"# ADVARSEL: {manglende_bilder} testbilder manglet på disk.")
    print("#" * 74)

    ut_json = {"adapter": args.adapter, "test": args.test}

    # Tallet som betyr mest står først: de ekte rapportfunnene er den
    # eneste delmengden med fasit satt av et menneske på en godkjent
    # rapport. Zapit-radene har kun en mappe-label, og vidnormal-radene
    # er antatt avviksfrie uten at noen har sjekket.
    ut_json["sterke_labels"] = blokk(
        "STERKE LABELS — ekte rapportfunn (report + app)",
        [r for r in resultater if r["kilde"] in ("report", "app")],
        "Fasit fra godkjent PDF-rapport. Dette er tallet du kan vise en kunde.")

    ut_json["svake_labels"] = blokk(
        "SVAKE LABELS — zapit (mappenivå)",
        [r for r in resultater if r["kilde"] == "zapit"],
        "Fasit er mappen bildet lå i. Grad og klokke finnes ikke her.")

    ut_json["normal"] = blokk(
        "ANTATT NORMALE — vidnormal + normal",
        [r for r in resultater if r["kilde"] in ("vidnormal", "normal")],
        "Aldri verifisert. Falske alarmer her kan like gjerne være ekte funn.")

    ut_json["alle"] = blokk("ALLE KILDER SAMLET", resultater,
                            "Domineres av svake labels — les de tre blokkene over først.")

    if args.json_ut:
        Path(args.json_ut).write_text(json.dumps(ut_json, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
        print(f"\nTall skrevet til {args.json_ut}")


if __name__ == "__main__":
    main()
