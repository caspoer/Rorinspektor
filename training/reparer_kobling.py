"""Reparer koblingen mellom rapportfunn og bilder, ved hjelp av OCR.

BAKGRUNNEN, MÅLT 17.08.2026
---------------------------
`parse_reports.py` parer funn med bilder etter indeks: funn nr. 1 får
bilde 0001.jpg, funn nr. 2 får 0002.jpg. Den rekkefølgen stemmer ikke.

Verifisert ved å lese DVR-overlegget i bildene og sammenligne med
`posisjon_m` fra rapporten:

    Are_Frodes_vei_1/0001.jpg   rapport sier 1,9 m   overlegget viser 5,80 M
    Are_Frodes_vei_1/0002.jpg   rapport sier 5,8 m   overlegget viser 1,90 M

Nøyaktig ombyttet. Og for de uttrukne videobildene er det verre — kun 4
av 24 lesbare frames viste den meterstanden rapporten sa de skulle vise.

Konsekvensen: treningsdata merket "STERK — ekte kode/grad/klokke fra
godkjent PDF-rapport" har hatt feil bilde festet til riktig etikett. Det
er den verste typen feil, fordi den ser autoritativ ut.

LØSNINGEN
---------
Hvert bilde forteller selv hvilken meterstand det er fra. Vi trenger ikke
stole på rekkefølgen — vi kan lese fasiten ut av bildet og pare hvert funn
med det bildet som faktisk viser riktig posisjon.

Dette er en ren, verifiserbar operasjon: etterpå kan vi telle hvor mange
funn som fikk et bilde med matchende meterstand. Det tallet er kvaliteten
på det sterke datagrunnlaget, og det har vi aldri hatt før.

Bruk:
    python reparer_kobling.py ^
        --findings C:\\rorinspektor-training\\reports_parsed\\findings_with_video.json ^
        --ut       C:\\rorinspektor-training\\reports_parsed\\findings_reparert.json

Skriver en ny findings-fil der hvert funn har `bilde_verifisert` (stien
til bildet med matchende overlegg) og `ocr_posisjon_m`. Funn uten treff
beholdes, men merkes — de skal IKKE brukes som sterke labels.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from overlegg import les_overlegg, sjekk_tesseract  # noqa: E402

# Hvor nær OCR-verdien må ligge rapportens posisjon for å regnes som treff.
# 0,35 m er valgt fordi DVR-telleren oppdateres i steg på 0,1 m og
# operatøren markerer funnet mens kameraet er i bevegelse — et avvik på
# et par desimeter er normal registreringsunøyaktighet, ikke feil bilde.
#
# Godkjenningskrav ML-009 (Casper 17.12.2026): maksimalt avvik ±0,5 m. Satt
# likt med build_report_tk_candidates.py (var 0,35 m).
TOLERANSE_M = 0.5


def gruppenokkel(f: dict) -> tuple[str, str | None]:
    return f["address"], f.get("strekk_overskrift")


def les_alle_bilder(rot: Path, stier: set[str]) -> dict[str, float | None]:
    """OCR hvert bilde én gang. Tunge kall skal ikke gjentas per funn."""
    ut = {}
    for i, rel in enumerate(sorted(stier), 1):
        p = rot / rel
        ut[rel] = les_overlegg(p).posisjon_m if p.exists() else None
        if i % 25 == 0:
            print(f"  lest {i}/{len(stier)} bilder ...", flush=True)
    return ut


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True, type=Path)
    ap.add_argument("--ut", required=True, type=Path)
    ap.add_argument("--toleranse", type=float, default=TOLERANSE_M)
    args = ap.parse_args()
    if args.ut.exists():
        ap.error(f"{args.ut} finnes allerede. Velg et nytt filnavn; eksisterende filer skrives ikke over.")

    print(f"tesseract {sjekk_tesseract()} funnet.")
    rot = args.findings.parent
    funn = json.loads(args.findings.read_text(encoding="utf-8"))
    print(f"{len(funn)} funn fra {args.findings}")

    # Alle bildekandidater, uansett hvilket funn de er koblet til i dag.
    kandidater = {f[k] for f in funn for k in ("image", "video_frame") if f.get(k)}
    print(f"{len(kandidater)} unike bildefiler. Leser overlegg ...")
    ocr = les_alle_bilder(rot, kandidater)
    lesbare = sum(1 for v in ocr.values() if v is not None)
    print(f"  meterstand lest i {lesbare}/{len(kandidater)} bilder "
          f"({100 * lesbare / max(1, len(kandidater)):.0f} %)")

    # Grupper kandidater per adresse OG rørstrekk — et funn kan bare pares
    # med et bilde fra samme jobb og samme strekk. Uten den begrensningen
    # ville 1,90 m på én adresse kunne pares med 1,90 m på en helt annen, og
    # i en rapport med flere strekk starter meterstanden på 0 i hvert
    # (rettet 17.12.2026). Mangler strekk_overskrift (eldre parse), er
    # strekket None og grupperingen blir per adresse som før.
    per_adresse = defaultdict(set)
    for f in funn:
        for k in ("image", "video_frame"):
            if f.get(k):
                per_adresse[gruppenokkel(f)].add(f[k])

    # EN-TIL-EN. Forste versjon lot hvert funn velge sitt naermeste bilde
    # uavhengig av de andre. To funn 20 cm fra hverandre ville da faatt
    # SAMME bilde, og begge ville sett verifiserte ut. Nu bygges alle
    # mulige par, sorteres etter avvik, og baade funn og bilde brukes
    # hoeyst en gang - naermeste par vinner.
    par = []
    for i, f in enumerate(funn):
        mål = f.get("posisjon_m")
        if mål is None:
            continue
        for rel in per_adresse[gruppenokkel(f)]:
            v = ocr.get(rel)
            if v is None:
                continue
            avvik = abs(v - mål)
            if avvik <= args.toleranse:
                par.append((avvik, i, rel))
    par.sort()

    tildelt_funn, tildelt_bilde = {}, set()
    for avvik, i, rel in par:
        if i in tildelt_funn or rel in tildelt_bilde:
            continue
        tildelt_funn[i] = rel
        tildelt_bilde.add(rel)

    treff = uendret = uten = 0
    for i, f in enumerate(funn):
        rel = tildelt_funn.get(i)
        if rel is None:
            f["bilde_verifisert"] = None
            f["ocr_posisjon_m"] = ocr.get(f.get("video_frame") or f.get("image") or "")
            uten += 1
            continue
        f["bilde_verifisert"] = rel
        f["ocr_posisjon_m"] = ocr[rel]
        treff += 1
        if rel == (f.get("video_frame") or f.get("image")):
            uendret += 1

    args.ut.write_text(json.dumps(funn, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n{'=' * 62}\nRESULTAT\n{'=' * 62}")
    print(f"  funn med verifisert bilde : {treff}/{len(funn)}")
    print(f"    - av disse var koblingen allerede riktig : {uendret}")
    print(f"    - REPARERT (nytt bilde funnet)           : {treff - uendret}")
    print(f"  funn uten treff           : {uten}")
    print(f"\nSkrevet til {args.ut}")
    print("\nFunn uten verifisert bilde skal IKKE brukes som sterke labels.")
    print("De har riktig kode og grad, men vi vet ikke hvilket bilde de hører til.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
