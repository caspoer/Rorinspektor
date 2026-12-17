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

OCR-filteret (ML-009.2): gi `lag` køen fra build_report_tk_candidates.py med
--ocr-ko. Hver rad får da ocr_utfall (godkjent / manuell_ocr / avvist:<årsak> /
ikke_tk_re) og ocr_kandidat_rang, slik at `evaluer` viser treffprosenten før og
etter OCR-filteret for de samme funnene. `lag-godkjent` trekker i tillegg et
utvalg fra selve køen (bare OCR-godkjente rader, med videoframen køen faktisk
valgte).

Kravet i ML-009 om minst 95 % riktig kobling blant godkjente funn
(beslutning 17.12.2026): `lag-godkjent --alle` tar med alle OCR-godkjente
rader i køen, ikke et utvalg. Kravet er da oppfylt når hver rad er vurdert og
høyst 5 % har et annet svar enn ja (med 12 rader: ingen). «uklart» teller som
ikke riktig. Oppsummeringen viser også Wilsons nedre 95 %-grense; den når
0,95 først ved 73 rader uten feil, så med færre rader viser vurderingen at
ingen feil ble funnet, ikke at feilraten er dokumentert under 5 %.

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
    python training\\ml009_stikkprove.py lag-godkjent --alle ^
        --ko-dir <kø fra build_report_tk_candidates.py> --out <ny mappe> --fro 20261219 ^
        --ekskluder <forrige stikkprove.csv>
    (Med --alle markerer --ekskluder bare radene i kolonnen
    var_i_tidligere_stikkprove; ingen rad utelates.)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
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
    "report_finding_index", "tidsestimat_metode", "if_markorer", "video_valg", "match_score", "video_time_s",
    "reference_photo", "video_frame", "video_id", "video_kobling_status", "ocr_utfall", "ocr_kandidat_rang",
    "riktig_sted", "meterstand_i_bildet", "kommentar",
]
# Utvalg fra OCR-godkjente køer. report_group er rapportens RPT, som
# inspection_group i FELTER (køens inspection_group er splittgruppen).
FELTER_GODKJENT = [
    "sample_id", "review_id", "report_group", "report_segment", "report_class", "report_code",
    "report_position_m", "report_finding_index", "ocr_video_position_m", "ocr_utfall", "ocr_kandidat_rang",
    "video_id", "video_kobling_status", "reference_photo", "video_frame",
    "utvalg", "rader_i_koen", "var_i_tidligere_stikkprove",
    "riktig_sted", "meterstand_i_bildet", "kommentar",
]
UTVALG_ALLE, UTVALG_STIKKPROVE = "alle_godkjente", "stikkprove"
KO_FILER = {
    "godkjent": "report_tk_review_queue.csv",
    "avvist": "skipped_tk_findings.csv",
    "manuell_ocr": "manual_ocr_check.csv",
}
KRAV_ANDEL_RIKTIG_GODKJENT = 0.95
KRAV_PROSENT_RIKTIG_GODKJENT = 95  # samme krav i hele prosent, for heltallsregning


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


def _parflis(venstre: Path | None, hoyre: Path, tekst: str):
    """Rapportfoto til venstre, videoframe til høyre, etikett over."""
    par = [_flis(imread_unicode(venstre) if venstre else None), _flis(imread_unicode(hoyre))]
    etikett = np.full((30, 720, 3), 255, dtype=np.uint8)
    cv2.putText(etikett, tekst.encode("ascii", "replace").decode(), (6, 21),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    return np.vstack([etikett, np.hstack(par)])


def _skriv_kontaktark(out_dir: Path, fliser: list) -> None:
    for start in range(0, len(fliser), 6):
        ark = np.vstack(fliser[start:start + 6])
        if not imwrite_unicode(out_dir / "kontaktark" / f"ark_{start // 6 + 1:02d}.jpg", ark, quality=88):
            raise StikkproveError("Klarte ikke skrive kontaktark")


def _les_tabell(sti: Path) -> list[dict]:
    """CSV med komma eller semikolon (Excel), med eller uten BOM."""
    tekst = sti.read_text(encoding="utf-8-sig")
    forste = tekst.splitlines()[0] if tekst else ""
    skilletegn = ";" if forste.count(";") > forste.count(",") else ","
    return list(csv.DictReader(io.StringIO(tekst, newline=""), delimiter=skilletegn))


def _posisjon(verdi) -> str:
    return f"{float(str(verdi or 0).replace(',', '.')):.2f}"


def ocr_utfall(ko_dir: Path, findings: list[dict]) -> dict[int, tuple[str, str]]:
    """Indeks i findings_with_video.json -> (ocr_utfall, kandidatrang).

    Leser køen fra build_report_tk_candidates.py. Nekter hvis køen er laget fra
    en annen findings_with_video.json (kode eller posisjon stemmer ikke), eller
    hvis samme funn står i mer enn én av køfilene.
    """
    utfall: dict[int, tuple[str, str]] = {}
    for status, filnavn in KO_FILER.items():
        sti = ko_dir / filnavn
        if not sti.is_file():
            raise StikkproveError(f"Finner ikke {filnavn} i --ocr-ko/--ko-dir")
        for nr, r in enumerate(_les_tabell(sti), start=2):
            try:
                i = int(str(r.get("report_finding_index", "")).strip())
            except ValueError as exc:
                raise StikkproveError(
                    f"{filnavn} rad {nr}: mangler report_finding_index. Lag køen på nytt med ML-009.2-koden."
                ) from exc
            if not 0 <= i < len(findings):
                raise StikkproveError(
                    f"{filnavn} rad {nr}: report_finding_index finnes ikke i findings_with_video.json")
            f = findings[i]
            if (str(r.get("report_code", "")).strip() != str(f.get("kode", ""))
                    or _posisjon(r.get("report_position_m")) != _posisjon(f.get("posisjon_m"))):
                raise StikkproveError(
                    f"{filnavn} rad {nr}: kode/posisjon stemmer ikke med findings_with_video.json. "
                    "Køen er laget fra en annen kjøring.")
            if i in utfall:
                raise StikkproveError(f"{filnavn} rad {nr}: funnet står i flere køfiler")
            if status == "avvist":
                utfall[i] = (f"avvist:{str(r.get('reason', '')).strip() or 'ukjent'}", "")
            else:
                utfall[i] = (status, str(r.get("video_candidate_rank", "")).strip())
    return utfall


def wilson_nedre(riktige: int, antall: int, z: float = 1.96) -> float | None:
    """Nedre grense i Wilsons 95 %-intervall for en andel."""
    if antall <= 0:
        return None
    p = riktige / antall
    nevner = 1 + z * z / antall
    senter = p + z * z / (2 * antall)
    margin = z * math.sqrt(p * (1 - p) / antall + z * z / (4 * antall * antall))
    return round((senter - margin) / nevner, 3)


def tillatte_feil(rader: int) -> int:
    """Flest rader som kan være noe annet enn ja når minst 95 % skal være ja."""
    minst_riktige = -(-KRAV_PROSENT_RIKTIG_GODKJENT * rader // 100)  # heltalls-ceil
    return rader - minst_riktige


def min_rader_statistisk_dokumentert(andel: float = KRAV_ANDEL_RIKTIG_GODKJENT) -> int:
    """Færrest rader uten feil der Wilsons nedre 95 %-grense når `andel`."""
    n = 1
    while (wilson_nedre(n, n) or 0.0) < andel:
        n += 1
    return n


def _tidligere_nokler(stier: list[Path]) -> set[tuple[str, str, str]]:
    """(RPT-gruppe, kode, posisjon) for funn i tidligere stikkprøver.

    RPT-gruppen står i report_group (lag-godkjent) eller inspection_group (lag).
    """
    nokler = set()
    for sti in stier:
        if not sti.is_file():
            raise StikkproveError(f"Finner ikke tidligere stikkprøve: {sti}")
        for r in _les_vurdering(sti):
            try:
                posisjon = f"{float(str(r.get('report_position_m', '')).replace(',', '.')):.2f}"
            except ValueError as exc:
                raise StikkproveError(f"{sti.name}: {r.get('sample_id', '?')} har ugyldig posisjon") from exc
            gruppe = str(r.get("report_group") or r.get("inspection_group") or "").strip()
            nokler.add((gruppe, str(r.get("report_code", "")).strip(), posisjon))
    return nokler


def lag(parsed_dir: Path, out_dir: Path, pseudonym_map: Path, antall: int, fro: int,
        ekskluder: list[Path] | None = None, ocr_ko: Path | None = None) -> dict:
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
    utfall = ocr_utfall(ocr_ko, findings) if ocr_ko else {}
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
            "report_finding_index": str(i),
            "tidsestimat_metode": str(f.get("tidsestimat_metode") or ""),
            "if_markorer": str(f.get("if_markorer", "")),
            "video_valg": str(f.get("video_valg") or ""),
            "match_score": "" if f.get("match_score") is None else f"{float(f['match_score']):.4f}",
            "video_time_s": "" if f.get("video_frame_time_s") is None else str(f["video_frame_time_s"]),
            "reference_photo": f"bilder/{ref_navn}" if ref_navn else "",
            "video_frame": f"bilder/{video_navn}",
            "video_id": str(f.get("video_id") or ""),
            "video_kobling_status": str(f.get("video_kobling_status") or "ukjent"),
            # Uten --ocr-ko er utfallet ukjent; med køen er et funn som ikke står
            # der, ikke et TK/RE-funn (køen avstemmer alle TK/RE-funn).
            "ocr_utfall": (utfall.get(i, ("ikke_tk_re", ""))[0] if ocr_ko else ""),
            "ocr_kandidat_rang": utfall.get(i, ("", ""))[1],
            "riktig_sted": "",
            "meterstand_i_bildet": "",
            "kommentar": "",
        })

        tekst = f"{sid}  {gruppe} {strekk}  {f.get('kode', '')}  {float(f.get('posisjon_m') or 0):.2f} m"
        fliser.append(_parflis(out_dir / "bilder" / ref_navn if ref_navn else None,
                               out_dir / "bilder" / video_navn, tekst))

    _skriv_kontaktark(out_dir, fliser)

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
        "per_ocr_utfall": dict(sorted(
            Counter(r["ocr_utfall"].split(":")[0] for r in rader if r["ocr_utfall"]).items())),
        "krav": f"Minst {MIN_KONTROLLERT} rader må ha riktig_sted = ja, nei eller uklart",
    }
    (out_dir / "oppsummering.json").write_text(
        json.dumps(oppsummering, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return oppsummering


def lag_godkjent(ko_dir: Path, out_dir: Path, antall: int, fro: int,
                 ekskluder: list[Path] | None = None, alle: bool = False) -> dict:
    """Trekk et utvalg av OCR-godkjente rader direkte fra køen.

    Bildet som vurderes er videoframen køen valgte (etter OCR), ikke beste
    score fra match_videos. Utvalget spres round-robin over rapportene.
    Finnes færre rader enn `antall`, tas alle med, og oppsummeringen sier det.

    Med `alle=True` tas hver rad i køen med (full gjennomgang for kravet om
    95 %). `antall` brukes ikke, og `ekskluder` utelater ingenting; filene
    markerer bare rader som var med i en tidligere stikkprøve.
    """
    if not alle and antall < MIN_KONTROLLERT:
        raise StikkproveError(f"Utvalget må være minst {MIN_KONTROLLERT} funn (kravet i ML-009)")
    ko_csv = ko_dir / KO_FILER["godkjent"]
    if not ko_csv.is_file():
        raise StikkproveError(f"Finner ikke {ko_csv}. Kjør training/build_report_tk_candidates.py først.")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise StikkproveError(f"Nekter å overskrive ikke-tom målmappe: {out_dir}")
    rader_ko = _les_tabell(ko_csv)
    for nr, r in enumerate(rader_ko, start=2):
        if not (r.get("report_group") and r.get("report_finding_index") and r.get("review_id")):
            raise StikkproveError(f"{ko_csv.name} rad {nr}: mangler report_group/report_finding_index/review_id. "
                                  "Lag køen på nytt med ML-009.2-koden.")
    tidligere = _tidligere_nokler(list(ekskluder or []))

    def var_med_for(r: dict) -> bool:
        return (r["report_group"].strip(), str(r.get("report_code", "")).strip(),
                _posisjon(r.get("report_position_m"))) in tidligere

    kandidater = list(rader_ko) if alle else [r for r in rader_ko if not var_med_for(r)]
    if not kandidater:
        raise StikkproveError("Køen har ingen OCR-godkjente rader" if alle
                              else "Køen har ingen OCR-godkjente rader som ikke er vurdert før")

    rng = random.Random(fro)
    per_rapport: dict[str, list[dict]] = defaultdict(list)
    for r in kandidater:
        per_rapport[r["report_group"].strip()].append(r)
    navn = sorted(per_rapport)
    rng.shuffle(navn)
    lister = []
    for n in navn:
        liste = sorted(per_rapport[n], key=lambda r: r["review_id"])
        rng.shuffle(liste)
        lister.append(liste)
    ko: list[dict] = []
    while any(lister):
        for liste in lister:
            if liste:
                ko.append(liste.pop())
    utvalg = ko if alle else ko[:antall]
    prefiks = "ML009A" if alle else "ML009G"

    (out_dir / "bilder").mkdir(parents=True)
    (out_dir / "kontaktark").mkdir()
    rader, fliser = [], []
    for nr, r in enumerate(utvalg, 1):
        sid = f"{prefiks}-{nr:03d}"
        gruppe = r["report_group"].strip()
        kilde = ko_dir / "images" / str(r.get("source_image") or "")
        if not kilde.is_file():
            kilde = Path(str(r.get("source_path") or ""))
        if not r.get("source_image") or not kilde.is_file():
            raise StikkproveError(f"{sid}: købildet for {r['review_id']} mangler på disk")
        video_navn = f"{gruppe}__{sid}_videoframe{kilde.suffix.lower() or '.jpg'}"
        shutil.copy2(kilde, out_dir / "bilder" / video_navn)
        ref_navn = ""
        if r.get("reference_photo") and (ko_dir / r["reference_photo"]).is_file():
            ref_src = ko_dir / r["reference_photo"]
            ref_navn = f"{gruppe}__{sid}_rapportfoto{ref_src.suffix.lower() or '.jpg'}"
            shutil.copy2(ref_src, out_dir / "bilder" / ref_navn)
        rader.append({
            "sample_id": sid,
            "review_id": r["review_id"],
            "report_group": gruppe,
            "report_segment": str(r.get("report_segment") or ""),
            "report_class": str(r.get("report_class") or ""),
            "report_code": str(r.get("report_code") or ""),
            "report_position_m": _posisjon(r.get("report_position_m")),
            "report_finding_index": str(r["report_finding_index"]).strip(),
            "ocr_video_position_m": str(r.get("ocr_video_position_m") or ""),
            "ocr_utfall": "godkjent",
            "ocr_kandidat_rang": str(r.get("video_candidate_rank") or ""),
            "video_id": str(r.get("video_id") or ""),
            "video_kobling_status": str(r.get("video_link_status") or "ukjent"),
            "reference_photo": f"bilder/{ref_navn}" if ref_navn else "",
            "video_frame": f"bilder/{video_navn}",
            "utvalg": UTVALG_ALLE if alle else UTVALG_STIKKPROVE,
            "rader_i_koen": str(len(rader_ko)),
            "var_i_tidligere_stikkprove": ("ja" if var_med_for(r) else "nei") if ekskluder else "",
            "riktig_sted": "",
            "meterstand_i_bildet": "",
            "kommentar": "",
        })
        tekst = (f"{sid}  {gruppe} {r.get('report_segment') or ''}  {r.get('report_code', '')}  "
                 f"{_posisjon(r.get('report_position_m'))} m  OCR {r.get('ocr_video_position_m') or '-'}")
        fliser.append(_parflis(out_dir / "bilder" / ref_navn if ref_navn else None,
                               out_dir / "bilder" / video_navn, tekst))
    _skriv_kontaktark(out_dir, fliser)

    with (out_dir / "stikkprove.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FELTER_GODKJENT)
        writer.writeheader()
        writer.writerows(rader)
    felles = {
        "rapporter": len({r["report_group"] for r in rader}),
        "per_klasse": dict(sorted(Counter(r["report_class"] for r in rader).items())),
        "per_videokobling": dict(sorted(Counter(r["video_kobling_status"] for r in rader).items())),
    }
    if alle:
        oppsummering = {
            "utvalgstype": "alle_ocr_godkjente",
            "utvalg": len(rader),
            "rader_i_koen": len(rader_ko),
            "fro_rekkefolge": fro,
            "tidligere_stikkprover_gitt": len(ekskluder or []),
            "var_i_tidligere_stikkprove": sum(1 for r in rader if r["var_i_tidligere_stikkprove"] == "ja"),
            **felles,
            "tillatte_feil": tillatte_feil(len(rader)),
            "min_rader_for_statistisk_dokumentasjon": min_rader_statistisk_dokumentert(),
            "krav": (f"Alle {len(rader)} rader vurdert og minst {KRAV_ANDEL_RIKTIG_GODKJENT:.0%} riktig_sted = ja, "
                     f"dvs. høyst {tillatte_feil(len(rader))} rader med nei eller uklart"),
        }
    else:
        oppsummering = {
            "utvalgstype": "etter_ocr",
            "utvalg": len(rader),
            "onsket_antall": antall,
            "under_onsket_antall": len(rader) < antall,
            "fro": fro,
            "rader_i_koen": len(rader_ko),
            "utelatt_fra_tidligere_stikkprover": len(rader_ko) - len(kandidater),
            **felles,
            "krav": (f"Minst {MIN_KONTROLLERT_ML009_FINAL} vurderte rader og minst "
                     f"{KRAV_ANDEL_RIKTIG_GODKJENT:.0%} riktig_sted = ja blant dem"),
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
    feil_per_metode = Counter(r.get("tidsestimat_metode") or "ukjent" for r in rader
                              if (r.get("riktig_sted") or "").strip().lower() == "nei")
    per_kobling: dict[str, Counter] = defaultdict(Counter)
    for r in rader:
        verdi = (r.get("riktig_sted") or "").strip().lower() or "ikke_vurdert"
        per_kobling[(r.get("video_kobling_status") or "ukjent").strip()][verdi] += 1
    etter_ocr = bool(rader) and all((r.get("ocr_utfall") or "") == "godkjent" for r in rader) \
        and "review_id" in rader[0]
    alle = etter_ocr and all((r.get("utvalg") or "").strip() == UTVALG_ALLE for r in rader)
    andel = svar["ja"] / vurdert if vurdert else None
    resultat = {
        "utvalgstype": "alle_ocr_godkjente" if alle else ("etter_ocr" if etter_ocr else "for_ocr"),
        "rader": len(rader),
        "vurdert": vurdert,
        "riktig_sted": svar["ja"],
        "feil_sted": svar["nei"],
        "uklart": svar["uklart"],
        "ikke_vurdert": svar["ikke_vurdert"],
        "ugyldige_svar": ugyldige,
        "andel_riktig_av_vurdert": round(andel, 3) if andel is not None else None,
        "andel_riktig_nedre_95": wilson_nedre(svar["ja"], vurdert),
        "feil_per_metode": dict(feil_per_metode),
        "krav_minst_20_vurdert": vurdert >= MIN_KONTROLLERT and not ugyldige,
        "krav_ml009_final_minst_24_vurdert": vurdert >= MIN_KONTROLLERT_ML009_FINAL and not ugyldige,
        "per_videokobling": {k: dict(sorted(v.items())) for k, v in sorted(per_kobling.items())},
        # Kravet om 95 % gjelder godkjente funn; det vurderes bare på rader fra køen.
        "krav_ml009_minst_95_prosent_riktig_blant_godkjente": (
            vurdert >= MIN_KONTROLLERT_ML009_FINAL and not ugyldige and andel is not None
            and andel >= KRAV_ANDEL_RIKTIG_GODKJENT) if etter_ocr else None,
    }
    if alle:
        resultat.update(_alle_godkjente(rader, svar, vurdert, ugyldige))
    if not etter_ocr and any(r.get("ocr_utfall") for r in rader):
        resultat["ocr_filter"] = _ocr_filter(rader)
    return resultat


def _alle_godkjente(rader: list[dict], svar: Counter, vurdert: int, ugyldige: list) -> dict:
    """Kravet om 95 % ved full gjennomgang av køen (beslutning 17.12.2026).

    Bestått krever at hver rad i køen er med og vurdert, og at høyst
    `tillatte_feil` rader har nei eller uklart. Antallet i køen står i hver
    rad (rader_i_koen), slik at slettede rader i regnearket oppdages.
    """
    oppgitt = {(r.get("rader_i_koen") or "").strip() for r in rader}
    i_koen = int(next(iter(oppgitt))) if len(oppgitt) == 1 and next(iter(oppgitt)).isdigit() else None
    hele_koen = i_koen is not None and i_koen == len(rader) \
        and len({r.get("review_id") for r in rader}) == len(rader)
    feil = len(rader) - svar["ja"]  # nei, uklart, ikke vurdert og ugyldige svar
    nedre = wilson_nedre(svar["ja"], vurdert)
    return {
        "rader_i_koen": i_koen,
        "dekker_hele_koen": hele_koen,
        "alle_vurdert": vurdert == len(rader) and not ugyldige,
        "var_i_tidligere_stikkprove": sum(1 for r in rader if (r.get("var_i_tidligere_stikkprove") or "") == "ja"),
        "tillatte_feil": tillatte_feil(len(rader)),
        "rader_uten_ja": feil,
        "statistisk_dokumentert_95_prosent": nedre is not None and nedre >= KRAV_ANDEL_RIKTIG_GODKJENT,
        "min_rader_for_statistisk_dokumentasjon": min_rader_statistisk_dokumentert(),
        "krav_ml009_minst_95_prosent_riktig_blant_godkjente": (
            hele_koen and vurdert == len(rader) and not ugyldige
            and svar["ja"] * 100 >= KRAV_PROSENT_RIKTIG_GODKJENT * len(rader)),
    }


def _ocr_filter(rader: list[dict]) -> dict:
    """Treffprosent før og etter OCR-filteret for de samme TK/RE-funnene.

    Før: alle vurderte TK/RE-funn i utvalget (videoframen med beste score).
    Etter: de som OCR-filteret godkjente med samme videoframe (kandidatrang 1).
    Når OCR valgte en annen kandidat, gjelder vurderingen ikke køens bilde;
    de radene telles for seg.
    """
    per_utfall: dict[str, Counter] = defaultdict(Counter)
    avvist_per_aarsak: dict[str, Counter] = defaultdict(Counter)
    for r in rader:
        utfall = (r.get("ocr_utfall") or "").strip() or "ukjent"
        svar = (r.get("riktig_sted") or "").strip().lower() or "ikke_vurdert"
        if svar not in GYLDIGE_SVAR | {"ikke_vurdert"}:
            continue
        kategori = utfall.split(":")[0]
        if kategori == "godkjent" and (r.get("ocr_kandidat_rang") or "").strip() not in {"", "1"}:
            kategori = "godkjent_annen_kandidat"
        per_utfall[kategori][svar] += 1
        if kategori == "avvist":
            avvist_per_aarsak[utfall.split(":", 1)[1] if ":" in utfall else "ukjent"][svar] += 1

    def andel(tellinger: list[Counter]) -> tuple[int, int, float | None]:
        ja = sum(c["ja"] for c in tellinger)
        n = sum(c["ja"] + c["nei"] + c["uklart"] for c in tellinger)
        return ja, n, (round(ja / n, 3) if n else None)

    tk_re = [c for k, c in per_utfall.items() if k not in {"ikke_tk_re", "ukjent"}]
    for_ja, for_n, for_andel = andel(tk_re)
    etter_ja, etter_n, etter_andel = andel([per_utfall["godkjent"]])
    return {
        "per_utfall": {k: dict(sorted(v.items())) for k, v in sorted(per_utfall.items())},
        "avvist_per_aarsak": {k: dict(sorted(v.items())) for k, v in sorted(avvist_per_aarsak.items())},
        "for_ocr_tk_re": {"riktig": for_ja, "vurdert": for_n, "andel": for_andel},
        "etter_ocr_samme_videoframe": {"riktig": etter_ja, "vurdert": etter_n, "andel": etter_andel,
                                        "nedre_95": wilson_nedre(etter_ja, etter_n)},
        "riktige_fjernet_av_ocr": per_utfall["avvist"]["ja"],
        "feil_fjernet_av_ocr": per_utfall["avvist"]["nei"] + per_utfall["avvist"]["uklart"],
        "merk": ("Grunnlaget etter OCR er lite i et utvalg som trekkes før filteret. Kravet om 95 % "
                 "vurderes på utvalget fra lag-godkjent."),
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
    p_lag.add_argument("--ocr-ko", type=Path, default=None,
                       help="Kømappen fra build_report_tk_candidates.py. Gir ocr_utfall per rad.")
    p_god = sub.add_parser("lag-godkjent", help="Trekk utvalg av OCR-godkjente rader fra køen")
    p_god.add_argument("--ko-dir", type=Path, required=True)
    p_god.add_argument("--out", type=Path, required=True)
    p_god.add_argument("--antall", type=int, default=STANDARD_UTVALG)
    p_god.add_argument("--fro", type=int, default=STANDARD_FRO)
    p_god.add_argument("--ekskluder", type=Path, action="append", default=[],
                       help="Tidligere stikkprove.csv. Funnene der trekkes ikke på nytt (med --alle: "
                            "markeres bare). Kan gjentas.")
    p_god.add_argument("--alle", action="store_true",
                       help="Ta med alle OCR-godkjente rader i køen (full gjennomgang for kravet om 95 %%)")
    p_eval = sub.add_parser("evaluer", help="Tell resultatet av en utfylt stikkprove.csv")
    p_eval.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.kommando == "lag":
            resultat = lag(args.parsed_dir, args.out, args.pseudonym_map, args.antall, args.fro, args.ekskluder,
                           args.ocr_ko)
        elif args.kommando == "lag-godkjent":
            resultat = lag_godkjent(args.ko_dir, args.out, args.antall, args.fro, args.ekskluder, args.alle)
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
