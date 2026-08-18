"""Finn ut hvilke bilder i et NYTT valideringssett den GAMLE modellen allerede
har sett under trening — og skriv eventuelt et rent delsett.

Hvorfor dette trengs:
Når prepare_dataset.py bytter fra tilfeldig bildesplitt til gruppebasert splitt,
havner andre bilder i val enn før. Den eksisterende adapteren ble trent på det
gamle treningssettet, og noen av bildene som nå er "validering" var den gang
treningsdata. Måler man den gamle adapteren rett på det nye valideringssettet,
får den kunstig høye tall, og sammenligningen mot en nytrent modell blir
verdiløs — man kan ende opp med å konkludere at fiksene gjorde det verre.

Bruk:
    python check_val_contamination.py \
        --old-train C:\\rorinspektor-training\\data_v2\\vlm_sft.jsonl \
        --new-val   C:\\rorinspektor-training\\data_v3\\vlm_val.jsonl \
        --out-clean C:\\rorinspektor-training\\data_v3\\vlm_val_clean.jsonl

Forutsetter at prepare_dataset.py lager deterministiske filnavn for samme
kildedata (det gjør den: zapit_<kode>_<stem>.jpg, report_<idx>.jpg osv.). Hvis
kildedataene har endret seg mellom de to kjøringene er navnene ikke lenger
sammenlignbare, og da er hele sammenligningen uansett ugyldig.
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def image_names(jsonl_path):
    names = []
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            imgs = rec.get("images") or []
            if imgs:
                names.append(imgs[0].split("/")[-1])
    return names


def source_of(name):
    return name.split("_")[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-train", required=True, help="vlm_sft.jsonl den gamle adapteren ble trent på")
    ap.add_argument("--new-val", required=True, help="vlm_val.jsonl fra den nye, gruppebaserte splitten")
    ap.add_argument("--out-clean", default=None,
                    help="Skriv et valideringssett uten de kontaminerte eksemplene hit.")
    args = ap.parse_args()

    old = set(image_names(args.old_train))
    val_lines = Path(args.new_val).read_text(encoding="utf-8").splitlines()
    val_recs = [json.loads(l) for l in val_lines if l.strip()]

    clean, dirty = [], []
    for rec in val_recs:
        imgs = rec.get("images") or []
        name = imgs[0].split("/")[-1] if imgs else None
        (dirty if name in old else clean).append(rec)

    n = len(val_recs)
    print(f"Gammelt treningssett: {len(old)} unike bilder ({args.old_train})")
    print(f"Nytt valideringssett: {n} eksempler ({args.new_val})")
    print(f"\nKontaminert (sett under trening av den gamle modellen): {len(dirty)}/{n} "
          f"= {100 * len(dirty) / n:.1f}%")
    print(f"Rent (aldri sett):                                      {len(clean)}/{n} "
          f"= {100 * len(clean) / n:.1f}%")

    if dirty:
        print("\nKontaminerte per kilde:")
        for src, c in Counter(source_of(r["images"][0].split("/")[-1]) for r in dirty).most_common():
            print(f"  {src:12s} {c}")

    def kode(rec):
        obs = json.loads(rec["messages"][1]["content"])["observasjoner"]
        return obs[0]["kode"] if obs else "(normal)"

    if clean:
        print("\nKlassefordeling i det rene delsettet:")
        for k, c in Counter(kode(r) for r in clean).most_common():
            print(f"  {k:12s} {c}")
    else:
        print("\nADVARSEL: ingen rene eksempler igjen. Da finnes det ikke noe ærlig "
              "sammenligningsgrunnlag mot den gamle adapteren — mål heller den nye "
              "modellen mot basismodellen (eval_taskA.py uten --adapter).")

    if args.out_clean:
        if not clean:
            raise SystemExit("Skriver ikke en tom fil. Se advarselen over.")
        with open(args.out_clean, "w", encoding="utf-8") as f:
            for rec in clean:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"\nSkrev {len(clean)} rene eksempler til {args.out_clean}")
        print("Bruk denne fila som --val når du sammenligner gammel og ny adapter.")


if __name__ == "__main__":
    main()
