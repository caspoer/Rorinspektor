"""Manuell stikkprøve av rapport–video-koblingen (godkjenningskrav ML-009).

Krav fra Casper 17.12.2026: minst 20 rapportfunn skal kontrolleres manuelt
før koblingen brukes til trening. Dette skriptet har to steg:

1. `lag`: trekker et deterministisk utvalg av funn som har fått en videoframe
   fra training/match_videos.py, og skriver
     - stikkprove.csv          én rad per funn, med tomme kolonner for vurdering
     - bilder/                 rapportfoto og valgt videoframe per funn
     - kontaktark/             rapportfoto til venstre, videoframe til høyre
   Utvalget fordeles på tidsestimeringsmetode (én IF-markør / flere / ingen)
   og spres på flest mulig rapporter, slik at flerstrekksrapportene er med.

2. `evaluer`: leser den utfylte stikkprove.csv og teller resultatet. Kravet
   regnes som oppfylt bare når minst 20 rader er vurdert. Skriptet setter
   ingen terskel for hvor mange som må være riktige; den andelen rapporteres
   og vurderes av Casper.

Vurderingskolonner (fylles ut for hånd):
    riktig_sted          ja | nei | uklart
    meterstand_i_bildet  meterstanden du leser i overlegget, eller tom
    kommentar            fritekst, uten adresser

Ny, uavhengig stikkprøve (ML-009.2): bruk et nytt --fro og gi tidligere
stikkprove.csv med --ekskluder. Funn som var med før (samme RPT-gruppe, kode
og posisjon) trekkes da ikke på nytt. Hver rad har video_id og
video_kobling_status fra match_videos.py, og `evaluer` teller resultatet per
koblingsstatus, slik at tvetydige koblinger kan vurderes for seg.

Ingen adresser skrives i CSV, filnavn eller kontaktark. Gruppene får samme
RPT-pseudonymer som i build_report_tk_candidates.py (samme --pseudonym-map).
Skriptet endrer aldri kildedata og nekter å skrive til en ikke-tom målmappe.

Bruk (Windows):
    python training\\ml009_stikkprove.py lag ^
        --parsed-dir C:\\rorinspektor-training\\reports_parsed_ocr_20261217 ^
        --pseudonym-map C:\\rorinspektor-training\\report_pseudonyms.local.json ^
        --out C:\\rorinspektor-training\\ml009_stikkprove_20261217
    python training\\ml009_stikkprove.py lag ... --fro 20261218 ^
        --ekskluder C:\\rorinspektor-training\\ml009_stikkprove_20261217\\stikkprove.csv
    python training\\ml009_stikkprove.py evaluer ^
        --csv C:\\rorinspektor-training\\ml009_stikkprove_20261217\\stikkprove.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_report_tk_candidates import (  # noqa: E402
    CandidateBuildError, assign_pseudonym, load_pseudonyms, save_pseudonyms,
)
from match_videos import normalize  # noqa: E402
from frame_align import imread_unicode, imwrite_unicode  # noqa: E402

MIN_KONTROLLERT = 20
# ML-009 Final Validation (17.12.2026): minst 24 nye manuelt vurderte funn.
MIN_KONTROLLERT_ML009_FINAL = 24
STANDARD_UTVALG = 24
STANDARD_FRO = 20261217
GYLDIGE_SVAR = {"ja", "nei", "uklart"}

FELTER = [
    "sample_id", "inspection_group", "report_segment", "report_code", "report_position_m",
    "tidsestimat_metode", "if_markorer", "video_valg", "match_score", "video_time_s",
    "reference_photo", "video_frame", "video_id", "video_kobling_status",
    "riktig_sted", "meterstand_i_bildet", "kommentar",
]


class StikkproveError(ValueError):
    """Inndata kan ikke brukes uten å gjette."""


def trekk_utvalg(findings: list[dict], antall: int, fro: int, utelat: frozenset[int] = frozenset()) -> list[int]:
    """Indekser i `findings` for utvalget.

    Bare funn med videoframe er med. Først fordeles plassene likt på
    tidsestimeringsmetode, deretter round-robin over rapporter innen hver
    metode, slik at ingen enkeltrapport dominerer. Deterministisk for samme
    frø og samme inndata. Indekser i `utelat` (tidligere stikkprøver) trekkes ikke.
    """
    kandidater = [i for i, f in enumerate(findings) if f.get("video_frame") and i not in utelat]
    if len(kandidater) < antall:
        raise StikkproveError(
            f"Bare {len(kandidater)} funn har videoframe; trenger minst {antall} for stikkprøven")
    rng = random.Random(fro)
    per_metode: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for i in kandidater:
        f = findings[i]
        per_metode[str(f.get("tidsestimat_metode") or "ukjent")][str(f.get("address", ""))].append(i)

    # Én kø per metode: rapportene i tilfeldig rekkefølge, funnene stokket.
    koer: dict[str, list[int]] = {}
    for metode in sorted(per_metode):
        rapporter = per_metode[metode]
        navn = sorted(rapporter)
        rng.shuffle(navn)
        lister = []
        for n in navn:
            idx = sorted(rapporter[n])
            rng.shuffle(idx)
            lister.append(idx)
        ko = []
        while any(lister):
            for liste in lister:
                if liste:
                    ko.append(liste.pop())
        koer[metode] = ko

    valgt: list[int] = []
    while len(valgt) < antall:
        for metode in sorted(koer):
            if koer[metode] and len(valgt) < antall:
                valgt.append(koer[metode].pop(0))
    return valgt


def _flis(bilde, bredde=360, hoyde=270):
    if bilde is None:
        return np.zeros((hoyde, bredde, 3), dtype=np.uint8)
    return cv2.resize(bilde, (bredde, hoyde), interpolation=cv2.INTER_AREA)


def _tidligere_nokler(stier: list[Path]) -> set[tuple[str, str, str]]:
    """(RPT-gruppe, kode, posisjon) for funn i tidligere stikkprøver."""
    nokler = set()
    for sti in stier:
        if not sti.is_file():
            raise StikkproveError(f"Finner ikke tidligere stikkprøve: {sti}")
        for r in _les_vurdering(sti):
            try:
                posisjon = f"{float(str(r.get('report_position_m', '')).replace(',', '.')):.2f}"
            except ValueError as exc:
                raise StikkproveError(f"{sti.name}: {r.get('sample_id', '?')} har ugyldig posisjon") from exc
            nokler.add((str(r.get("inspection_group", "")).strip(), str(r.get("report_code", "")).strip(),
                        posisjon))
    return nokler


def lag(parsed_dir: Path, out_dir: Path, pseudonym_map: Path, antall: int, fro: int,
        ekskluder: list[Path] | None = None) -> dict:
    if antall < MIN_KONTROLLERT:
        raise StikkproveError(f"Utvalget må være minst {MIN_KONTROLLERT} funn (kravet i ML-009)")
    if not pseudonym_map.name.endswith(".local.json"):
        raise StikkproveError("--pseudonym-map må slutte på .local.json slik at den er gitignorert")
    findings_path = parsed_dir / "findings_with_video.json"
    if not findings_path.is_file():
        raise StikkproveError(f"Finner ikke {findings_path}. Kjør training/match_videos.py først.")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise StikkproveError(f"Nekter å overskrive ikke-tom målmappe: {out_dir}")
    if pseudonym_map.resolve().is_relative_to(out_dir.resolve()):
        raise StikkproveError("Pseudonymfilen kan ikke ligge i målmappen; målmappen kan bli delt")

    findings = json.loads(findings_path.read_text(encoding="utf-8"))
    try:
        mapping = load_pseudonyms(pseudonym_map)
    except CandidateBuildError as exc:
        raise StikkproveError(str(exc)) from exc
    tidligere = _tidligere_nokler(list(ekskluder or []))
    # Slå opp uten å tildele: en adresse som ikke har pseudonym ennå kan ikke ha
    # vært med i en tidligere stikkprøve.
    utelat = frozenset(
        i for i, f in enumerate(findings)
        if (mapping.get(normalize(str(f.get("address", "")))), str(f.get("kode", "")),
            f"{float(f.get('posisjon_m') or 0):.2f}") in tidligere)
    utvalg = trekk_utvalg(findings, antall, fro, utelat)

    (out_dir / "bilder").mkdir(parents=True)
    (out_dir / "kontaktark").mkdir()
    strekk_ids: dict[tuple[str, str], str] = {}
    rader = []
    fliser = []
    for nr, i in enumerate(utvalg, 1):
        f = findings[i]
        gruppe = assign_pseudonym(mapping, str(f.get("address", "")))
        sid = f"ML009-{nr:03d}"
        strekk = ""
        if f.get("strekk_overskrift"):
            key = (gruppe, str(f["strekk_overskrift"]))
            if key not in strekk_ids:
                strekk_ids[key] = f"S{sum(1 for g, _ in strekk_ids if g == gruppe) + 1}"
            strekk = strekk_ids[key]

        video_src = parsed_dir / str(f["video_frame"])
        video_navn = f"{gruppe}__{sid}_videoframe{video_src.suffix.lower() or '.jpg'}"
        if not video_src.is_file():
            raise StikkproveError(f"{sid}: videoframen mangler på disk ({f['video_frame']})")
        shutil.copy2(video_src, out_dir / "bilder" / video_navn)
        ref_navn = ""
        if f.get("image") and (parsed_dir / f["image"]).is_file():
            ref_src = parsed_dir / f["image"]
            ref_navn = f"{gruppe}__{sid}_rapportfoto{ref_src.suffix.lower() or '.jpg'}"
            shutil.copy2(ref_src, out_dir / "bilder" / ref_navn)

        rader.append({
            "sample_id": sid,
            "inspection_group": gruppe,
            "report_segment": strekk,
            "report_code": str(f.get("kode", "")),
            "report_position_m": f"{float(f.get('posisjon_m') or 0):.2f}",
            "tidsestimat_metode": str(f.get("tidsestimat_metode") or ""),
            "if_markorer": str(f.get("if_markorer", "")),
            "video_valg": str(f.get("video_valg") or ""),
            "match_score": "" if f.get("match_score") is None else f"{float(f['match_score']):.4f}",
            "video_time_s": "" if f.get("video_frame_time_s") is None else str(f["video_frame_time_s"]),
            "reference_photo": f"bilder/{ref_navn}" if ref_navn else "",
            "video_frame": f"bilder/{video_navn}",
            "video_id": str(f.get("video_id") or ""),
            "video_kobling_status": str(f.get("video_kobling_status") or "ukjent"),
            "riktig_sted": "",
            "meterstand_i_bildet": "",
            "kommentar": "",
        })

        par = [_flis(imread_unicode(out_dir / "bilder" / ref_navn) if ref_navn else None),
               _flis(imread_unicode(out_dir / "bilder" / video_navn))]
        etikett = np.full((30, 720, 3), 255, dtype=np.uint8)
        tekst = f"{sid}  {gruppe} {strekk}  {f.get('kode', '')}  {float(f.get('posisjon_m') or 0):.2f} m"
        cv2.putText(etikett, tekst.encode("ascii", "replace").decode(), (6, 21),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
        fliser.append(np.vstack([etikett, np.hstack(par)]))

    for start in range(0, len(fliser), 6):
        ark = np.vstack(fliser[start:start + 6])
        if not imwrite_unicode(out_dir / "kontaktark" / f"ark_{start // 6 + 1:02d}.jpg", ark, quality=88):
            raise StikkproveError("Klarte ikke skrive kontaktark")

    with (out_dir / "stikkprove.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FELTER)
        writer.writeheader()
        writer.writerows(rader)
    save_pseudonyms(pseudonym_map, mapping)

    oppsummering = {
        "utvalg": len(rader),
        "fro": fro,
        "funn_med_videoframe": sum(1 for f in findings if f.get("video_frame")),
        "per_metode": dict(Counter(r["tidsestimat_metode"] for r in rader)),
        "rapporter": len({r["inspection_group"] for r in rader}),
        "utelatt_fra_tidligere_stikkprover": len(utelat),
        "per_videokobling": dict(Counter(r["video_kobling_status"] for r in rader)),
        "krav": f"Minst {MIN_KONTROLLERT} rader må ha riktig_sted = ja, nei eller uklart",
    }
    (out_dir / "oppsummering.json").write_text(
        json.dumps(oppsummering, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return oppsummering


def _les_vurdering(csv_path: Path) -> list[dict]:
    """Les stikkprove.csv med komma eller semikolon som skilletegn.

    Excel med norske regionsinnstillinger lagrer CSV med semikolon. Uten
    denne sjekken ville hele raden havne i én kolonne, alle rader telle som
    «ikke vurdert», og en fullført vurdering se ut som en tom en.
    """
    tekst = csv_path.read_text(encoding="utf-8-sig")
    forste = tekst.splitlines()[0] if tekst else ""
    skilletegn = ";" if forste.count(";") > forste.count(",") else ","
    rader = list(csv.DictReader(tekst.splitlines(), delimiter=skilletegn))
    if rader and "riktig_sted" not in rader[0]:
        raise StikkproveError(
            f"{csv_path}: finner ikke kolonnen riktig_sted. Er filen lagret i et annet format?")
    return rader


def evaluer(csv_path: Path) -> dict:
    rader = _les_vurdering(csv_path)
    svar = Counter()
    ugyldige = []
    for r in rader:
        verdi = (r.get("riktig_sted") or "").strip().lower()
        if not verdi:
            svar["ikke_vurdert"] += 1
        elif verdi in GYLDIGE_SVAR:
            svar[verdi] += 1
        else:
            ugyldige.append(r.get("sample_id", "?"))
    vurdert = svar["ja"] + svar["nei"] + svar["uklart"]
    feil_per_metode = Counter(r["tidsestimat_metode"] for r in rader
                              if (r.get("riktig_sted") or "").strip().lower() == "nei")
    per_kobling: dict[str, Counter] = defaultdict(Counter)
    for r in rader:
        verdi = (r.get("riktig_sted") or "").strip().lower() or "ikke_vurdert"
        per_kobling[(r.get("video_kobling_status") or "ukjent").strip()][verdi] += 1
    return {
        "rader": len(rader),
        "vurdert": vurdert,
        "riktig_sted": svar["ja"],
        "feil_sted": svar["nei"],
        "uklart": svar["uklart"],
        "ikke_vurdert": svar["ikke_vurdert"],
        "ugyldige_svar": ugyldige,
        "andel_riktig_av_vurdert": round(svar["ja"] / vurdert, 3) if vurdert else None,
        "feil_per_metode": dict(feil_per_metode),
        "krav_minst_20_vurdert": vurdert >= MIN_KONTROLLERT and not ugyldige,
        "krav_ml009_final_minst_24_vurdert": vurdert >= MIN_KONTROLLERT_ML009_FINAL and not ugyldige,
        "per_videokobling": {k: dict(sorted(v.items())) for k, v in sorted(per_kobling.items())},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kommando", required=True)
    p_lag = sub.add_parser("lag", help="Trekk utvalg og lag vurderingsfiler")
    p_lag.add_argument("--parsed-dir", type=Path, required=True)
    p_lag.add_argument("--pseudonym-map", type=Path, required=True)
    p_lag.add_argument("--out", type=Path, required=True)
    p_lag.add_argument("--antall", type=int, default=STANDARD_UTVALG)
    p_lag.add_argument("--fro", type=int, default=STANDARD_FRO)
    p_lag.add_argument("--ekskluder", type=Path, action="append", default=[],
                       help="Tidligere stikkprove.csv. Funnene der trekkes ikke på nytt. Kan gjentas.")
    p_eval = sub.add_parser("evaluer", help="Tell resultatet av en utfylt stikkprove.csv")
    p_eval.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.kommando == "lag":
            resultat = lag(args.parsed_dir, args.out, args.pseudonym_map, args.antall, args.fro, args.ekskluder)
        else:
            resultat = evaluer(args.csv)
    except StikkproveError as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    if args.kommando == "evaluer" and not resultat["krav_minst_20_vurdert"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
