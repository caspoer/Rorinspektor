"""One-time distillation of Task B (report-writing) training examples via the
Anthropic API — same prompt shape as src/lib/anthropic.js generateReport().

Two sources:
1. Real jobs: the 10 real report addresses we already parsed (parse_reports.py),
   grouped into their actual observation sets — highest quality, matches real
   report style closely.
2. Synthetic jobs: random combinations of WRc codes/grad/klokke sampled from
   the taxonomy, for broader coverage than just 10 real jobs.

Costs real API credits (text-only completions, no images — cheap, but not
free). Requires ANTHROPIC_API_KEY in the environment.

Usage:
    python distill_reports.py --out C:\\rorinspektor-training\\data\\report_examples.jsonl --synthetic 50
"""
import argparse
import csv
import json
import os
import random
import time
from pathlib import Path

import anthropic

from wrc_classes import CLASS_MAP

PROMPT_TEMPLATE = """Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Adresse: {address}
Rørtype: {material} Ø{dim}mm

Faktiske avvik/skader ({n_defekter} stk) — dette er det som faktisk er galt med røret:
{defekt_text}

Informasjonspunkter ({n_info} stk) — IKKE avvik, kun posisjonsmarkører brukt til
planlegging (f.eks. beregne meter strømpeforing ved rørfornying):
{info_text}

Eksempel på ekte rapportstil (kun til inspirasjon for tone og struktur — løpende
prosa, IKKE tabeller, IKKE plassholdere som [Dato]/[Lengde], ikke kopier innholdet):
"Bunnledningen er inspisert fra utvendig kum ved Brakkeriggen og frem til vavinkum, en
strekning på ca. 30 meter. Det er observert to lokale deformasjoner i rørledningen, ved
ca. 12 meter og 20 meter. Det anbefales å utføre punktreparasjon av begge de deformerte
områdene for å utbedre skadene og sikre videre funksjon på ledningen."

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering — kun basert på de faktiske avvikene/skadene
3. Anbefalt tiltak — bruk begrepet "utbedring", ikke "ombygging"

Skriv som løpende, flytende prosa i tråd med eksempelet over — IKKE som en formell
mal med overskrifter, tabeller eller plassholdere i klammer. Faglig og kortfattet.
Ingen intro som "Her er rapporten"."""

INFO_KODER = {"LCA", "BDB", "BCA"}
KODE_TIL_ID = {kode: id_ for id_, (kode, _navn) in CLASS_MAP.items()}
ALL_KODER = list(KODE_TIL_ID.keys())
MATERIALER = ["Plast", "Betong", "Leire", "Støpejern", "GRP (glassfiber)"]
DIMENSJONER = ["110", "125", "150", "160", "200", "225", "300"]


def fmt_obs(kode, grad, klokke, merknad):
    navn = CLASS_MAP.get(KODE_TIL_ID.get(kode, ""), (kode, kode))[1]
    return f"- {kode} ({navn}): grad {grad}/5, kl. {klokke}, {merknad}"


def load_kode_mapping(mapping_path):
    """source_code (zapit, f.eks. 'RE') -> target_kode (WRc, f.eks. 'BDB') —
    samme fil som prepare_dataset.py bruker. Task B skal læres på de samme
    WRc-kodene Task A faktisk produserer, ikke de rå zapit-kodene."""
    mapping = {}
    with open(mapping_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if str(row.get("include_in_training", "")).strip().lower() == "true":
                target_kode = (row.get("target_kode") or "").strip()
                if target_kode:
                    mapping[row["source_code"]] = target_kode
    return mapping


def build_real_jobs(findings_path, mapping_path):
    findings = json.loads(Path(findings_path).read_text(encoding="utf-8"))
    kode_mapping = load_kode_mapping(mapping_path)

    by_address = {}
    for f in findings:
        target_kode = kode_mapping.get(f["kode"])
        if not target_kode:
            continue  # markør (IA/SI/IF) eller ekskludert kode — hopp over
        by_address.setdefault(f["address"], []).append({
            "kode": target_kode, "grad": f.get("gradering") or 3,
            "klokke": f.get("klokke_fra") or 12, "merknad": f.get("observasjon") or "",
        })

    jobs = []
    for address, observations in by_address.items():
        jobs.append({"address": address, "material": "Plast", "dim": "110", "observations": observations})
    return jobs


def build_synthetic_job(rng, i):
    n = rng.randint(1, 5)
    obs = []
    for _ in range(n):
        kode = rng.choice(ALL_KODER)
        obs.append({
            "kode": kode, "grad": rng.randint(1, 5), "klokke": rng.randint(1, 12),
            "merknad": "",
        })
    return {
        "address": f"Syntetisk vei {i}",
        "material": rng.choice(MATERIALER), "dim": rng.choice(DIMENSJONER),
        "observations": obs,
    }


def make_prompt(job):
    defekter = [o for o in job["observations"] if o["kode"] not in INFO_KODER]
    info = [o for o in job["observations"] if o["kode"] in INFO_KODER]
    defekt_text = "\n".join(fmt_obs(o["kode"], o["grad"], o["klokke"], o["merknad"]) for o in defekter) or "Ingen"
    info_text = "\n".join(fmt_obs(o["kode"], o["grad"], o["klokke"], o["merknad"]) for o in info) or "Ingen"
    return PROMPT_TEMPLATE.format(
        address=job["address"], material=job["material"], dim=job["dim"],
        n_defekter=len(defekter), defekt_text=defekt_text,
        n_info=len(info), info_text=info_text,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", default=r"C:\rorinspektor-training\reports_parsed\findings_with_video.json")
    ap.add_argument("--mapping", default=r"D:\rorinspektor\training\mapping\zapit_to_wrc_mapping.csv")
    ap.add_argument("--synthetic", type=int, default=50)
    ap.add_argument("--out", default=r"C:\rorinspektor-training\data\report_examples.jsonl")
    ap.add_argument("--model", default="claude-sonnet-4-5")
    args = ap.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit("FEIL: ANTHROPIC_API_KEY er ikke satt i miljøet.")

    client = anthropic.Anthropic(api_key=api_key)

    real_jobs = build_real_jobs(args.findings, args.mapping)
    rng = random.Random(0)
    synthetic_jobs = [build_synthetic_job(rng, i) for i in range(args.synthetic)]
    all_jobs = real_jobs + synthetic_jobs
    print(f"{len(real_jobs)} ekte jobber + {len(synthetic_jobs)} syntetiske = {len(all_jobs)} totalt")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for i, job in enumerate(all_jobs):
            prompt = make_prompt(job)
            try:
                resp = client.messages.create(
                    model=args.model, max_tokens=500,
                    messages=[{"role": "user", "content": prompt}],
                )
                report_text = next((b.text for b in resp.content if b.type == "text"), "")
            except Exception as e:
                print(f"  [{i}] FEIL: {e}")
                continue

            record = {
                "messages": [
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": report_text.strip()},
                ],
                "images": [],
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1
            print(f"  [{i+1}/{len(all_jobs)}] {job['address']} -> {len(report_text)} tegn")
            time.sleep(0.3)  # lett rate-limit-hensyn

    print(f"\nSkrev {written} Task B-eksempler til {out_path}")


if __name__ == "__main__":
    main()
