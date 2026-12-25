"""Lokal validering av ML-009.2 på ekte data: én kommando, én rapport.

Kjøres på PC-en der videoene, PDF-rapportene og tesseract finnes. Skriptet
kjører de eksisterende stegene i rekkefølge, hvert til en ny undermappe, og
samler tallene i valideringsrapport.json og valideringsrapport.md. Rapporten
har bare tall og pseudonyme ID-er, og kan limes inn i en samtale eller en PR.

Fase 1, `kjor` (automatisk):
  0  forhåndssjekk     Python-moduler, tesseract, git-commit, inndata, utmappe
  1  verifiser         video_identity.py verifiser (768 unike, kopier, disk, rehash)
  2  parse_reports     PDF-rapportene på nytt, med rettet bildekobling
  3  match_videos      rapport–video via koblingstabellen (VideoID, SHA-256)
  3b rapporter_uten_video  diagnose: hvorfor fant ikke adressen noen video?
  4  ko                build_report_tk_candidates.py: obligatorisk OCR,
                       datokontroll, kjente bilder, --krev-videoidentitet
  5  manifest          scripts/build_review_queue_manifest.py: alle PENDING?
  6  kildelekkasje     samme video/inspeksjon i flere splitter på tvers av kilder
  7  stikkprove_for    ny stikkprøve før OCR (sammenlignbar med 58,3 %), med OCR-utfall
  8  alle_godkjente    alle OCR-godkjente rader i køen, til full gjennomgang (kravet om 95 %)
  8b gjenbruk_ugyldige ingen av de 15 ugyldige kandidatene (--ugyldige-kandidater) i køen,
                       manuell OCR-kontroll eller gjennomgangen (SHA-256)
  8c sporbarhet        hver rad i køen: rapport, rørstrekk, video, meterstand og kandidat,
                       kontrollert mot findings_with_video.json og koblingstabellen
  8d uavhengig_stikkprove  ingen funn fra forrige stikkprøve i den nye, og alle gjenfunnet
  9  tester            pytest training/tests scripts server (valgfritt, --kjor-tester)
  10 etterkontroll     originaldata og arbeidstreet uendret, ingen kundedata i rapporten

Fase 2, `evaluer` (etter manuell vurdering av de to stikkprove.csv-filene):
  teller vurderingene, regner treffprosent før og etter OCR, og avgjør kravene
  «minst 24 nye vurderte funn» (stikkprøven før OCR) og «minst 95 % riktig
  blant godkjente» (alle OCR-godkjente rader, beslutning 17.12.2026). Porten
  for 95 % krever at gjennomgangen dekker hver rad i køen, og den
  konkluderer ikke når samme funn har fått ulikt svar i de to filene.

Kjøringer fra før 17.12.2026 har 06_stikkprove_etter_ocr (et utvalg). Lag
06_alle_ocr_godkjente for dem med `godkjente` uten å kjøre alt på nytt.

Sikkerhet:
  - Ingen steg trener en modell eller endrer originaldata. Alle steg skriver
    til nye mapper under --ut. Skriptet nekter en --ut som ikke er tom, eller
    som ligger i git-arbeidstreet (data skal aldri kunne committes).
  - Størrelse og endringstid for PDF-er, videoer, inventar, koblingstabell og
    kjente bilder registreres før og etter. Endret fil gir ikke bestått.
  - Rapporten skannes mot adressene i rapportene, originalnavn og
    inspeksjonskoder fra koblingstabellen, og hjemmemappen. Treff gjør at
    rapporten bare skrives som .local-fil.
  - Logger fra stegene kan inneholde adresser og heter *.local.log.

Bruk (Windows, fra repo-roten):
    python training\\ml009_2_lokal_validering.py kjor ^
        --koblingstabell C:\\rorinspektor-training\\video_mapping.local.csv ^
        --inventar C:\\rorinspektor-training\\video_inventory_sha256.csv ^
        --unikt-inventar C:\\rorinspektor-training\\video_inventory_unique.csv ^
        --rapporter "<mappen med PDF-rapportene>" ^
        --pseudonym-map C:\\rorinspektor-training\\report_pseudonyms.local.json ^
        --known-images "<mappen med eksisterende treningsbilder>" ^
        --forrige-stikkprove "<forrige stikkprove.csv>" ^
        --ugyldige-kandidater C:\\rorinspektor-training\\ml009_ugyldige_kandidater_20261217\\ugyldige_kandidater.json ^
        --kilde frosset=.codex_review\\tk_re_group_split_v3_20260819.csv ^
        --split-fro <serverens split-frø> ^
        --ut C:\\rorinspektor-training\\ml009_2_validering_20261218
    python training\\ml009_2_lokal_validering.py godkjente ^
        --ut C:\\rorinspektor-training\\ml009_2_validering_20261218 ^
        --forrige-stikkprove "<forrige stikkprove.csv>"
    python training\\ml009_2_lokal_validering.py evaluer ^
        --ut C:\\rorinspektor-training\\ml009_2_validering_20261218 --tidligere-treffprosent 58.3

Exit-koder: 0 alle automatiske porter bestått, 1 minst én port ikke bestått
eller ikke konkludert, 2 forhåndssjekken feilet eller feil i inndata.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
import traceback
from collections import Counter
from datetime import datetime
from pathlib import Path

HER = Path(__file__).resolve().parent
REPO = HER.parent
sys.path.insert(0, str(HER))
sys.path.insert(0, str(REPO / "scripts"))

from kildelekkasje import _kilde_arg, kontroller_kilder, skriv_resultat  # noqa: E402
from ml009_ugyldige_kandidater import (  # noqa: E402
    FORVENTET_ANTALL,
    UgyldigeKandidaterFeil,
    arkivfiler,
    finn_gjenbruk,
    les_register,
    sha256_fil,
)
from ml009_ugyldige_kandidater import kontroller as kontroller_arkiv  # noqa: E402
from video_identity import VideoIdentitetFeil, les_koblingstabell  # noqa: E402

BESTATT, IKKE_BESTATT, IKKE_KONKLUDERT, VENTER = "bestatt", "ikke_bestatt", "ikke_konkludert", "venter"
MODULER = ("cv2", "numpy", "fitz", "pytesseract", "PIL")
PIP_NAVN = {"cv2": "opencv-python", "fitz": "pymupdf", "PIL": "pillow"}
BILDEFILER = {".jpg", ".jpeg", ".png", ".bmp"}
STANDARD_FRO_STIKKPROVE = 20261218
MIN_VURDERT = 24
KRAV_ANDEL = 0.95
RAPPORT_JSON, RAPPORT_MD = "valideringsrapport.json", "valideringsrapport.md"
KODEFAMILIER = ("TK", "RE", "RB", "FS")

MAPPER = {
    "rapporter": "01_rapporter",
    "ko": "02_ko",
    "uten_video": "03_rapporter_uten_video",
    "kildelekkasje": "04_kildelekkasje",
    "stikkprove_for": "05_stikkprove_for_ocr",
    "alle_godkjente": "06_alle_ocr_godkjente",
    "sporbarhet": "07_sporbarhet",
    "logger": "logger",
}
TESTMAPPER = ("training/tests", "scripts", "server")
# Feltene som må være fylt ut for at en rad i køen er sporbar (rapport, rørstrekk, video, meterstand, kandidat).
SPORBARHET_KREVD = ("report_group", "report_finding_index", "report_code", "report_position_m", "report_segment",
                    "video_id", "video_sha256", "video_time_s", "ocr_video_position_m", "review_id", "source_image")
SPORBARHET_FELTER = ["review_id", "report_class", "inspection_group", "report_group", "report_finding_index",
                     "report_segment", "report_code", "report_position_m", "video_id", "video_sha256",
                     "video_link_status", "video_time_s", "ocr_video_position_m", "ocr_avvik_m", "ocr_date_check",
                     "source_image", "source_image_sha256", "reference_photo", "mangler", "avvik", "sporbar"]


class ValideringsFeil(ValueError):
    """Inndata eller utmappe kan ikke brukes."""


# --- Små hjelpere (byttes ut i testene) --------------------------------------------------

def finnes_modul(navn: str) -> bool:
    return importlib.util.find_spec(navn) is not None


def tesseract_versjon() -> str:
    """Versjonen til tesseract, eller en feilmelding som starter med 'FEIL'."""
    try:
        from overlegg import sjekk_tesseract
        return sjekk_tesseract()
    except SystemExit as exc:
        return f"FEIL: {str(exc).splitlines()[0] if str(exc) else 'tesseract mangler'}"
    except ImportError as exc:
        return f"FEIL: {exc.name} mangler"


def kjor_kommando(argv: list[str], logg: Path) -> tuple[int, str]:
    """Kjør et Python-skript i repoet. Stdout og stderr går til en lokal logg."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    res = subprocess.run([sys.executable, *argv], cwd=REPO, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=env)
    logg.write_text(f"$ python {' '.join(argv)}\n--- stdout ---\n{res.stdout}\n--- stderr ---\n{res.stderr}\n",
                    encoding="utf-8")
    return res.returncode, res.stdout


def git(*args: str) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def _stat(sti: Path) -> tuple[int, int] | None:
    try:
        st = sti.stat()
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns


def originaldata(args: argparse.Namespace) -> dict[str, tuple[int, int]]:
    """Størrelse og endringstid for alle originalfiler som finnes nå."""
    filer: list[Path] = [args.koblingstabell, args.inventar, args.unikt_inventar]
    filer += sorted(args.rapporter.glob("*.pdf"))
    filer += [sti for _, sti in args.kilde]
    filer += list(args.forrige_stikkprove)
    if getattr(args, "ugyldige_kandidater", None):
        try:
            filer += arkivfiler(les_register(args.ugyldige_kandidater))
        except UgyldigeKandidaterFeil:
            filer.append(args.ugyldige_kandidater)
    for mappe in args.known_images:
        filer += [p for p in mappe.rglob("*") if p.suffix.lower() in BILDEFILER]
    try:
        tabell = les_koblingstabell(args.koblingstabell)
        filer += [v.sti for v in tabell.videoer.values()]
    except VideoIdentitetFeil:
        pass  # verifiser-steget rapporterer feilen
    ut: dict[str, tuple[int, int]] = {}
    for sti in filer:
        if sti and (s := _stat(Path(sti))) is not None:
            ut[str(Path(sti).resolve())] = s
    return ut


def sammenlign_originaldata(for_: dict, etter: dict) -> dict:
    endret = sum(1 for k, v in for_.items() if k in etter and etter[k] != v)
    borte = sum(1 for k in for_ if k not in etter)
    return {"filer": len(for_), "endret": endret, "forsvunnet": borte, "ok": endret == 0 and borte == 0,
            "metode": "størrelse og endringstid (st_size, st_mtime_ns) før og etter kjøringen"}


def _les_json(sti: Path) -> dict:
    return json.loads(sti.read_text(encoding="utf-8")) if sti.is_file() else {}


def _les_csv(sti: Path) -> list[dict]:
    if not sti.is_file():
        return []
    with sti.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


def _kodefamilie(kode: str) -> str | None:
    """TK, RE, RB eller FS, med samme mønster som TK/RE i build_report_tk_candidates.py."""
    for fam in KODEFAMILIER:
        if re.match(rf"^{fam}\d?(?:-|$)", (kode or "").strip().upper()):
            return fam
    return None


# --- Forhåndssjekk ---------------------------------------------------------------------

def forhandssjekk(args: argparse.Namespace) -> dict:
    feil: list[str] = []
    moduler = {m: finnes_modul(m) for m in MODULER}
    feil += [f"Python-modulen {m} mangler (pip install {PIP_NAVN.get(m, m)})" for m, ok in moduler.items() if not ok]
    tess = tesseract_versjon() if moduler.get("pytesseract") else "FEIL: pytesseract mangler"
    if tess.startswith("FEIL"):
        feil.append("tesseract finnes ikke (OCR er obligatorisk)")

    for navn, sti in (("--koblingstabell", args.koblingstabell), ("--inventar", args.inventar),
                      ("--unikt-inventar", args.unikt_inventar)):
        if not sti.is_file():
            feil.append(f"{navn} finnes ikke")
    if ".local." not in args.koblingstabell.name:
        feil.append("--koblingstabell må ha .local. i filnavnet (gitignorert)")
    if not args.rapporter.is_dir() or not any(args.rapporter.glob("*.pdf")):
        feil.append("--rapporter er ikke en mappe med PDF-filer")
    if not args.pseudonym_map.name.endswith(".local.json"):
        feil.append("--pseudonym-map må slutte på .local.json")
    for mappe in args.known_images:
        if not mappe.is_dir():
            feil.append("en --known-images-mappe finnes ikke")
    for sti in args.forrige_stikkprove:
        if not sti.is_file():
            feil.append("en --forrige-stikkprove finnes ikke")
    register = None
    if args.ugyldige_kandidater is not None:
        try:
            register = les_register(args.ugyldige_kandidater, kontroller_arkiv=True)
        except UgyldigeKandidaterFeil as exc:
            feil.append(f"--ugyldige-kandidater: {exc}")
    for navn, sti in args.kilde:
        if not sti.is_file():
            feil.append(f"--kilde {navn} finnes ikke")
        if navn in {"rapportko", "manuell_ocr"}:
            feil.append(f"--kilde-navnet {navn} er reservert for køen fra denne kjøringen")
    gitte_kilder = {"rapportko", "manuell_ocr"} | {navn for navn, _ in args.kilde}
    for navn in args.krev_kilde:
        if navn not in gitte_kilder:
            feil.append(f"--krev-kilde {navn} er ikke gitt som --kilde")

    ut = args.ut.resolve()
    if ut.exists() and any(ut.iterdir()):
        feil.append("--ut er ikke tom; velg en ny mappe")
    if ut == REPO or REPO in ut.parents:
        feil.append("--ut ligger i git-arbeidstreet; data kan da havne i en commit")
    if args.pseudonym_map.resolve().is_relative_to(ut):
        feil.append("--pseudonym-map kan ikke ligge i --ut")

    commit = git("rev-parse", "HEAD")
    return {
        "python": platform.python_version(),
        "plattform": sys.platform,
        "moduler": moduler,
        "tesseract": tess if not tess.startswith("FEIL") else "mangler",
        "git_commit": commit,
        "git_gren": git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_endrede_sporede_filer": len([linje for linje in (git("status", "--porcelain", "--untracked-files=no")
                                                              or "").splitlines() if linje.strip()]),
        "ugyldige_kandidater": ({"antall": register.antall, "register_sha256": register.register_sha256}
                                if register else None),
        "feil": feil,
        "ok": not feil,
    }


# --- Fase 1 ----------------------------------------------------------------------------

class Kjoring:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.ut = args.ut.resolve()
        self.steg: list[dict] = []
        self.data: dict = {}

    def mappe(self, nokkel: str) -> Path:
        return self.ut / MAPPER[nokkel]

    def steg_kommando(self, navn: str, argv: list[str], krever: tuple[str, ...] = ()) -> int | None:
        if any(self.status(k) != "ok" for k in krever):
            self.steg.append({"steg": navn, "status": "hoppet_over", "sekunder": 0.0,
                              "merk": f"krever {', '.join(krever)}"})
            return None
        start = time.monotonic()
        kode, stdout = kjor_kommando(argv, self.mappe("logger") / f"{len(self.steg):02d}_{navn}.local.log")
        self.data[f"stdout_{navn}"] = stdout
        self.steg.append({"steg": navn, "status": "ok" if kode == 0 else "feil", "exit": kode,
                          "sekunder": round(time.monotonic() - start, 1)})
        return kode

    def steg_funksjon(self, navn: str, funksjon, krever: tuple[str, ...] = ()) -> None:
        if any(self.status(k) != "ok" for k in krever):
            self.steg.append({"steg": navn, "status": "hoppet_over", "sekunder": 0.0,
                              "merk": f"krever {', '.join(krever)}"})
            return
        start = time.monotonic()
        try:
            funksjon()
            status, merk = "ok", ""
        except Exception as exc:  # noqa: BLE001 - steget skal rapporteres, ikke stoppe kjøringen
            status, merk = "feil", type(exc).__name__
            (self.mappe("logger") / f"{len(self.steg):02d}_{navn}.local.log").write_text(
                traceback.format_exc(), encoding="utf-8")
        rad = {"steg": navn, "status": status, "sekunder": round(time.monotonic() - start, 1)}
        if merk:
            rad["merk"] = f"{merk}; se logger/"
        self.steg.append(rad)

    def status(self, navn: str) -> str:
        return next((s["status"] for s in self.steg if s["steg"] == navn), "mangler")


def _manifestsjekk(kjoring: Kjoring) -> None:
    from build_review_queue_manifest import build_manifest
    ko = kjoring.mappe("ko")
    manifest = build_manifest(ko / "report_tk_review_queue.csv", ko / "images", "ml009-2-lokal-validering")
    items = manifest["items"]
    kjoring.data["manifest"] = {
        "poster": len(items),
        "beslutninger": dict(sorted(Counter(i["decision"] for i in items).items())),
        "med_foreslatt_beslutning": sum(1 for i in items if i["suggestedDecision"]),
        "med_bokser": sum(1 for i in items if i["annotations"]),
    }


def _rapporter_uten_video(kjoring: Kjoring) -> None:
    from rapporter_uten_video import lag_diagnose, skriv
    tabell = les_koblingstabell(kjoring.args.koblingstabell)
    oppsummering, detaljer = lag_diagnose(kjoring.mappe("rapporter"), tabell)
    skriv(kjoring.mappe("uten_video"), oppsummering, detaljer)
    mv = _les_json(kjoring.mappe("rapporter") / "match_videos_oppsummering.json")
    # Diagnosen bruker samme adressesøk som match_videos.py; tallene skal stemme.
    oppsummering["samsvar_med_match_videos"] = mv.get("rapporter_uten_video") == oppsummering["rapporter_uten_video"]
    kjoring.data["uten_video"] = oppsummering


def _kildelekkasje(kjoring: Kjoring) -> None:
    a = kjoring.args
    ko = kjoring.mappe("ko")
    kilder = [("rapportko", ko / "report_tk_review_queue.csv"), ("manuell_ocr", ko / "manual_ocr_check.csv")]
    kilder += list(a.kilde)
    tabell = les_koblingstabell(a.koblingstabell)
    oppsummering, detaljer = kontroller_kilder(kilder, tabell, a.split_fro, a.krev_kilde)
    skriv_resultat(kjoring.mappe("kildelekkasje"), oppsummering, detaljer)
    kjoring.data["kildelekkasje"] = oppsummering


def _gjenbruk(kjoring: Kjoring) -> None:
    """Ingen av de ugyldige ML-009-kandidatene i køen, manuell OCR-kontroll eller gjennomgangen.

    Stikkprøven før OCR telles for seg. Den måler koblingen for tilfeldige funn
    og er ikke treningsdata; å fjerne kjente feil derfra ville gjort
    treffprosenten for høy.
    """
    register = les_register(kjoring.args.ugyldige_kandidater)
    ko = kjoring.mappe("ko")
    mapper = {"ko": ko / "images", "manuell_ocr": ko / "manual_ocr_check",
              "alle_godkjente": kjoring.mappe("alle_godkjente") / "bilder",
              "stikkprove_for_ocr": kjoring.mappe("stikkprove_for") / "bilder"}
    kjoring.data["gjenbruk"] = {"kandidater_i_register": register.antall,
                                "register_sha256": register.register_sha256,
                                "arkiv": kontroller_arkiv(register),
                                "mapper": finn_gjenbruk(register, mapper)}


def _tall(verdi) -> float | None:
    try:
        return float(str(verdi).replace(",", "."))
    except (TypeError, ValueError):
        return None


def sporbarhet_for_rad(rad: dict, funn: list[dict], video_sha: dict[str, str], bildemappe: Path,
                       toleranse_m: float) -> dict:
    """Kontroller én rad i køen mot rapportfunnet og koblingstabellen.

    `video_sha` er VideoID -> SHA-256 (store bokstaver) fra koblingstabellen.
    Returnerer raden for sporbarhet.csv med `mangler` (tomme felt) og `avvik`
    (felt som ikke stemmer med kilden).
    """
    mangler = [f for f in SPORBARHET_KREVD if not str(rad.get(f) or "").strip()]
    avvik: list[str] = []
    bilde = bildemappe / str(rad.get("source_image") or "")
    bilde_sha = ""
    if rad.get("source_image") and bilde.is_file():
        bilde_sha = sha256_fil(bilde)
    else:
        mangler.append("bildefil")

    posisjon = _tall(rad.get("report_position_m"))
    indeks = str(rad.get("report_finding_index") or "").strip()
    f = funn[int(indeks)] if indeks.isdigit() and int(indeks) < len(funn) else None
    if indeks and f is None:
        avvik.append("funnindeks_finnes_ikke")
    if f is not None:
        if str(f.get("kode", "")).strip() != str(rad.get("report_code") or "").strip():
            avvik.append("kode_avviker_fra_rapportfunnet")
        if posisjon is None or abs(float(f.get("posisjon_m") or 0) - posisjon) > 0.005:
            avvik.append("posisjon_avviker_fra_rapportfunnet")
        if bool(f.get("strekk_overskrift")) != bool(str(rad.get("report_segment") or "").strip()):
            avvik.append("strekk_avviker_fra_rapportfunnet")
        kandidat_ider = {str(c.get("video_id")) for c in (f.get("video_frame_kandidater") or []) if c.get("video_id")}
        if f.get("video_id"):
            kandidat_ider.add(str(f["video_id"]))
        if rad.get("video_id") and rad["video_id"] not in kandidat_ider:
            avvik.append("video_ikke_blant_funnets_kandidater")
    vid = str(rad.get("video_id") or "").strip()
    if vid:
        if vid not in video_sha:
            avvik.append("video_id_ukjent_i_koblingstabellen")
        elif rad.get("video_sha256") and video_sha[vid] != str(rad["video_sha256"]).upper():
            avvik.append("video_sha256_avviker_fra_koblingstabellen")
    ocr = _tall(rad.get("ocr_video_position_m"))
    ocr_avvik = abs(ocr - posisjon) if ocr is not None and posisjon is not None else None
    if ocr_avvik is not None and ocr_avvik > toleranse_m + 1e-9:
        avvik.append("meterstand_utenfor_toleranse")
    ut = {k: str(rad.get(k) or "") for k in SPORBARHET_FELTER if k in rad}
    ut.update({"ocr_avvik_m": "" if ocr_avvik is None else f"{ocr_avvik:.2f}", "source_image_sha256": bilde_sha,
               "mangler": ";".join(mangler), "avvik": ";".join(avvik), "sporbar": "nei" if mangler or avvik else "ja"})
    return ut


def _sporbarhet(kjoring: Kjoring) -> None:
    ko = kjoring.mappe("ko")
    rader = _les_csv(ko / "report_tk_review_queue.csv")
    funn = json.loads((kjoring.mappe("rapporter") / "findings_with_video.json").read_text(encoding="utf-8"))
    tabell = les_koblingstabell(kjoring.args.koblingstabell)
    video_sha = {v.video_id: v.sha256.upper() for v in tabell.videoer.values()}
    toleranse = float((_les_json(ko / "summary.json").get("ocr_gate") or {}).get("tolerance_m") or 0.5)
    ut_rader = [sporbarhet_for_rad(r, funn, video_sha, ko / "images", toleranse) for r in rader]
    mappe = kjoring.mappe("sporbarhet")
    mappe.mkdir(parents=True, exist_ok=True)
    with (mappe / "sporbarhet.csv").open("w", encoding="utf-8-sig", newline="") as h:
        skriver = csv.DictWriter(h, fieldnames=SPORBARHET_FELTER, extrasaction="ignore")
        skriver.writeheader()
        skriver.writerows(ut_rader)
    mangler = Counter(m for r in ut_rader for m in r["mangler"].split(";") if m)
    avvik = Counter(a for r in ut_rader for a in r["avvik"].split(";") if a)
    kjoring.data["sporbarhet"] = {
        "rader_i_koen": len(ut_rader),
        "fullt_sporbare": sum(1 for r in ut_rader if r["sporbar"] == "ja"),
        "mangler_per_felt": dict(sorted(mangler.items())),
        "avvik_per_type": dict(sorted(avvik.items())),
        "toleranse_m": toleranse,
        "manuell_ocr_rader_utenfor_kontrollen": len(_les_csv(ko / "manual_ocr_check.csv")),
        "kjede": "rapport (RPT, funnindeks, kode, posisjon) -> rørstrekk (S-etikett) -> video (VideoID, SHA-256, tid) "
                 "-> meterstand (OCR mot posisjon) -> kandidat (review_id, bilde, SHA-256)",
    }


def _uavhengighet(kjoring: Kjoring) -> None:
    """Ny stikkprøve uten funn fra forrige, og alle tidligere funn gjenfunnet (ellers virker ikke utelatelsen)."""
    from build_report_tk_candidates import load_pseudonyms
    from match_videos import normalize
    from ml009_stikkprove import _tidligere_nokler
    forrige = list(kjoring.args.forrige_stikkprove)
    ny = _tidligere_nokler([kjoring.mappe("stikkprove_for") / "stikkprove.csv"])
    tidligere = _tidligere_nokler(forrige) if forrige else set()
    mapping = load_pseudonyms(kjoring.args.pseudonym_map)
    funn = json.loads((kjoring.mappe("rapporter") / "findings_with_video.json").read_text(encoding="utf-8"))
    aktuelle = {(mapping.get(normalize(str(f.get("address", "")))) or "", str(f.get("kode", "")).strip(),
                 f"{float(f.get('posisjon_m') or 0):.2f}") for f in funn}
    kjoring.data["uavhengighet"] = {
        "tidligere_stikkprover": len(forrige),
        "tidligere_funn": len(tidligere),
        "tidligere_funn_gjenfunnet": len(tidligere & aktuelle),
        "ny_stikkprove_funn": len(ny),
        "overlapp_med_ny_stikkprove": len(tidligere & ny),
        "fro": kjoring.args.fro_stikkprove,
    }


def _per_klasse_og_gruppe(korader: list[dict], manuell: list[dict]) -> dict:
    """Kandidater per inspeksjonsgruppe (splittgruppe, pseudonym) og klasse."""
    ut: dict[str, dict[str, int]] = {}
    for r in korader:
        g = ut.setdefault(r.get("inspection_group") or "?", {"TK": 0, "RE": 0, "manuell_ocr": 0})
        g[r.get("report_class") or "?"] = g.get(r.get("report_class") or "?", 0) + 1
    for r in manuell:
        g = ut.setdefault(r.get("inspection_group") or "?", {"TK": 0, "RE": 0, "manuell_ocr": 0})
        g["manuell_ocr"] += 1
    return dict(sorted(ut.items()))


def _sensitive_strenger(kjoring: Kjoring) -> set[str]:
    """Strenger som aldri skal stå i den delbare rapporten."""
    ord_: set[str] = set()
    for f in json.loads((kjoring.mappe("rapporter") / "findings.json").read_text(encoding="utf-8")) \
            if (kjoring.mappe("rapporter") / "findings.json").is_file() else []:
        if len(str(f.get("address") or "").strip()) >= 6:
            ord_.add(str(f["address"]).strip().lower())
    try:
        tabell = les_koblingstabell(kjoring.args.koblingstabell)
        for v in tabell.videoer.values():
            ord_.update(k.lower() for k in v.inspeksjoner)
            ord_.update(Path(n).stem.lower() for n in v.originalnavn if len(Path(n).stem) >= 6)
    except VideoIdentitetFeil:
        pass
    hjem = str(Path.home())
    if len(hjem) >= 6:
        ord_.update({hjem.lower(), hjem.lower().replace("\\", "/")})
    return ord_


def _gruppefordeling(rader: list[dict]) -> dict:
    per = Counter(r.get("inspection_group", "") for r in rader if r.get("inspection_group"))
    if not per:
        return {"grupper": 0}
    verdier = sorted(per.values())
    return {"grupper": len(per), "rader_min": verdier[0], "rader_median": statistics.median(verdier),
            "rader_maks": verdier[-1]}


def _resultater(kjoring: Kjoring) -> dict:
    mv = _les_json(kjoring.mappe("rapporter") / "match_videos_oppsummering.json")
    ko = _les_json(kjoring.mappe("ko") / "summary.json")
    c = ko.get("counts", {})
    korader = _les_csv(kjoring.mappe("ko") / "report_tk_review_queue.csv")
    manuell = _les_csv(kjoring.mappe("ko") / "manual_ocr_check.csv")
    koder = ko.get("report_code_counts", {})
    familier = Counter()
    for kode, n in koder.items():
        if fam := _kodefamilie(kode):
            familier[fam] += n
    return {
        "rapportfunn": mv.get("funn"),
        "rapporter": mv.get("rapporter"),
        "rapporter_uten_video": mv.get("rapporter_uten_video"),
        "tilgjengelige_videoer": mv.get("unike_videoer_i_koblingstabell"),
        "videoer_koblet_til_rapport": mv.get("unike_videoer_koblet_til_rapport"),
        "videoer_utilgjengelige": mv.get("videoer_utilgjengelige"),
        "funn_med_videoframe": mv.get("funn_med_videoframe"),
        "videokobling": mv.get("videokobling"),
        "tvetydighetsarsaker": mv.get("tvetydighetsarsaker"),
        "tk_re_funn": ko.get("reconciliation", {}).get("candidate_findings"),
        "ocr_godkjente_kandidater": c.get("i_koen", 0),
        "avviste_meterstander": c.get("hoppet_over_ocr_meterstand_avviker", 0)
        + c.get("hoppet_over_rapportfoto_viser_annen_meterstand", 0),
        "datoavvik": c.get("hoppet_over_annen_inspeksjonsdato", 0),
        "uleselige_meterstander_til_manuell_kontroll": c.get("til_manuell_ocr_kontroll", 0),
        "duplikater": {
            "eksakt_mot_kjente_bilder": c.get("hoppet_over_eksakt_duplikat_kjent", 0),
            "eksakt_i_koen": c.get("hoppet_over_eksakt_duplikat_i_koen", 0),
            "naer_duplikat_flagget": c.get("flagget_naer_duplikat", 0),
        },
        "alle_utelatte_per_arsak": {k: v for k, v in sorted(c.items()) if k.startswith("hoppet_over_")},
        "per_klasse": ko.get("reconciliation", {}).get("per_class"),
        "per_inspeksjonsgruppe_i_koen": _gruppefordeling(korader),
        "per_klasse_og_inspeksjonsgruppe": _per_klasse_og_gruppe(korader, manuell),
        "ugyldige_ml009_kandidater": ko.get("ml009_invalid_candidates"),
        "rapportkoder_per_familie": {f: familier.get(f, 0) for f in KODEFAMILIER},
        "kandidater": {
            "TK": sum(1 for r in korader if r.get("report_class") == "TK"),
            "RE": sum(1 for r in korader if r.get("report_class") == "RE"),
            "RB": 0, "FS": 0,
            "negative": 0,
            "ekskludert": 0,
            "uavklart_pending": len(korader) + len(manuell),
            "merk": ("Køen foreslår bare TK/RE og er PENDING til en person har vurdert den. RB og FS er ikke "
                     "med i fp-tk-re-v1. Ingen rad blir negativ eller ekskludert automatisk."),
        },
        "video_identitet": ko.get("video_identity"),
        "splittsikkerhet_i_koen": ko.get("split_safety"),
        "ocr_port": ko.get("ocr_gate"),
        "behandlingstid_match_videos_s": mv.get("behandlingstid_s"),
    }


def _datoport(ocr: dict) -> tuple[str, str]:
    """Bestått bare når datoen faktisk ble sammenlignet for hver rad i køen.

    Datokontrollen kan bare sammenligne når datoen er lesbar i både rapportfotoet
    og videoframen. Rader der den ikke kunne leses, har ikke bestått kontrollen;
    de har ikke vært gjennom den. Da konkluderer ikke porten.
    """
    if not ocr.get("date_check"):
        return IKKE_BESTATT, f"ocr_gate.date_check={ocr.get('date_check')}"
    tall = ocr.get("date_compared_in_queue")
    if not isinstance(tall, dict):
        return IKKE_KONKLUDERT, "køen er laget uten telling av datosammenligning; lag køen på nytt"
    rader = sum(tall.values())
    sammenlignet = tall.get("sammenlignet", 0)
    grunnlag = (f"dato sammenlignet for {sammenlignet} av {rader} rader i køen; uten lesbar dato i "
                f"rapportfoto {tall.get('mangler_rapportfoto', 0)}, i videoframe {tall.get('mangler_videoframe', 0)}")
    return (BESTATT if sammenlignet == rader else IKKE_KONKLUDERT), grunnlag


def _porter(kjoring: Kjoring, verifisering: dict, res: dict, original: dict, arbeidstre_ok: bool | None,
            forvent: int) -> dict:
    porter: dict[str, dict] = {}

    def port(navn: str, status: str, grunnlag: str) -> None:
        porter[navn] = {"status": status, "grunnlag": grunnlag}

    inv = verifisering.get("inventar") or {}
    port("inventar_unike_videoer",
         BESTATT if verifisering.get("ok") and inv.get("unike_videoer") == forvent else IKKE_BESTATT,
         f"verifiser ok={verifisering.get('ok')}, unike_videoer={inv.get('unike_videoer')}, forventet {forvent}")
    ocr = res.get("ocr_port") or {}
    port("ocr_obligatorisk", BESTATT if ocr.get("required") and kjoring.status("ko") == "ok" else IKKE_BESTATT,
         f"ocr_gate.required={ocr.get('required')}, toleranse {ocr.get('tolerance_m')} m")
    port("datokontroll", *_datoport(ocr))
    vid = res.get("video_identitet") or {}
    port("videoidentitet_i_koen",
         BESTATT if vid.get("required") and vid.get("rows_without_video_id") == 0 else IKKE_BESTATT,
         f"required={vid.get('required')}, rader uten video_id={vid.get('rows_without_video_id')}")
    avst = (_les_json(kjoring.mappe("ko") / "summary.json").get("reconciliation") or {}).get("ok")
    port("avstemming_ko", BESTATT if avst else IKKE_BESTATT, "kø + utelatt + manuell = alle TK/RE-funn")
    man = kjoring.data.get("manifest")
    if man is None:
        port("ingen_automatisk_godkjenning", IKKE_KONKLUDERT, "manifestet ble ikke bygget")
    else:
        alle_pending = man["beslutninger"] == {"PENDING": man["poster"]} and man["med_bokser"] == 0
        port("ingen_automatisk_godkjenning", BESTATT if alle_pending else IKKE_BESTATT,
             f"{man['poster']} poster, beslutninger {man['beslutninger']}, med bokser {man['med_bokser']}")
    lek = kjoring.data.get("kildelekkasje")
    if lek is None:
        port("ingen_lekkasje_mellom_splitter", IKKE_KONKLUDERT, "kontrollen ble ikke kjørt")
    elif lek["lekkasje"]["komponenter"]:
        port("ingen_lekkasje_mellom_splitter", IKKE_BESTATT,
             f"{lek['lekkasje']['komponenter']} komponenter står i flere splitter")
    elif (lek.get("krevde_kilder") or {}).get("mangler") or (lek.get("krevde_kilder") or {}).get("uten_grupper"):
        krav = lek["krevde_kilder"]
        port("ingen_lekkasje_mellom_splitter", IKKE_BESTATT,
             f"krevde kilder mangler {krav['mangler']} eller er uten grupper {krav['uten_grupper']}")
    elif lek.get("videoid_ukjent_i_koblingstabell") or lek.get("blandet_videonokkel"):
        ukjente = lek.get("videoid_ukjent_i_koblingstabell", 0) or lek.get("videoid_uten_kobling_til_sha256", 0)
        port("ingen_lekkasje_mellom_splitter", IKKE_BESTATT,
             f"{ukjente} VideoID-forekomster kan ikke kobles til SHA-256 i koblingstabellen; samme video eller "
             "inspeksjon i andre kilder kan da ikke oppdages")
    elif lek["grupper_uten_split"] or lek["rader_uten_gruppe"]:
        port("ingen_lekkasje_mellom_splitter", IKKE_KONKLUDERT,
             f"{lek['grupper_uten_split']} grupper uten split; gi --split-fro eller en kilde med split-kolonne")
    else:
        port("ingen_lekkasje_mellom_splitter", BESTATT,
             f"{lek['komponenter']} komponenter, {len(lek['kilder'])} kilder "
             f"({', '.join(sorted(lek['kilder']))}), ingen i flere splitter")
    port("originaldata_uendret", BESTATT if original.get("ok") else IKKE_BESTATT,
         f"{original.get('filer')} filer, {original.get('endret')} endret, {original.get('forsvunnet')} borte")
    port("arbeidstre_uendret",
         IKKE_KONKLUDERT if arbeidstre_ok is None else (BESTATT if arbeidstre_ok else IKKE_BESTATT),
         "git status --porcelain før og etter")
    test = next((s for s in kjoring.steg if s["steg"] == "tester"), None)
    if test is None:
        port("regresjonstester", IKKE_KONKLUDERT, "ikke kjørt (bruk --kjor-tester)")
    else:
        port("regresjonstester", BESTATT if test["status"] == "ok" else IKKE_BESTATT,
             kjoring.data.get("testsammendrag", test["status"]))
    _ml009_porter(kjoring, port)
    port("stikkprove_minst_24_vurdert", VENTER, "fylles inn av `evaluer` etter manuell vurdering")
    port("minst_95_prosent_riktig_blant_godkjente", VENTER, "fylles inn av `evaluer` etter manuell vurdering")
    port("ingen_modelltrening", BESTATT, "skriptet har ingen treningssteg")
    return porter


def _ml009_porter(kjoring: Kjoring, port) -> None:
    """Portene for ML-009 Final Validation: ugyldige kandidater, treningsbilder, stikkprøve og sporbarhet."""
    a = kjoring.args
    ko_ok = kjoring.status("ko") == "ok"
    ko_sum = _les_json(kjoring.mappe("ko") / "summary.json") if ko_ok else {}
    ugyldig = ko_sum.get("ml009_invalid_candidates") or {}
    gjenbruk = kjoring.data.get("gjenbruk")

    if a.ugyldige_kandidater is None:
        port("ugyldige_kandidater_registrert", IKKE_KONKLUDERT,
             "--ugyldige-kandidater er ikke gitt; lag registeret med ml009_ugyldige_kandidater.py registrer")
    elif gjenbruk is None or not ko_ok:
        port("ugyldige_kandidater_registrert", IKKE_KONKLUDERT, "køen eller gjenbrukskontrollen ble ikke kjørt")
    else:
        brukt = ugyldig.get("register_given") and ugyldig.get("register_sha256") == gjenbruk["register_sha256"]
        ok = gjenbruk["kandidater_i_register"] == FORVENTET_ANTALL and gjenbruk["arkiv"]["ok"] and brukt
        port("ugyldige_kandidater_registrert", BESTATT if ok else IKKE_BESTATT,
             f"{gjenbruk['kandidater_i_register']} kandidater i registeret (forventet {FORVENTET_ANTALL}); arkiv "
             f"{gjenbruk['arkiv']['filer']} filer, {gjenbruk['arkiv']['mangler']} mangler, "
             f"{gjenbruk['arkiv']['endret']} endret; købyggingen brukte samme register: {bool(brukt)}")

    if gjenbruk is None:
        port("ingen_gjenbruk_av_ugyldige_kandidater", IKKE_KONKLUDERT,
             "ikke kontrollert (krever --ugyldige-kandidater og en bygget kø)")
    else:
        m = gjenbruk["mapper"]
        sjekket = ("ko", "manuell_ocr", "alle_godkjente")
        treff = sum(m[n]["treff"] for n in sjekket)
        bilder = sum(m[n]["bilder"] for n in sjekket)
        mangler = [n for n in ("ko", "alle_godkjente") if not m[n]["mappe_finnes"]]
        grunnlag = (f"{treff} av {bilder} bildefiler i køen, manuell OCR-kontroll og gjennomgangen er byte-like "
                    f"en ugyldig kandidat; købyggingen blokkerte {ugyldig.get('candidate_frames_blocked', 0)} "
                    f"kandidatbilder ({ugyldig.get('findings_skipped', 0)} funn utelatt) og flagget "
                    f"{ugyldig.get('near_duplicates_flagged', 0)} nærduplikater; stikkprøven før OCR har "
                    f"{m['stikkprove_for_ocr']['treff']} (måler koblingen, er ikke treningsdata)")
        if treff:
            port("ingen_gjenbruk_av_ugyldige_kandidater", IKKE_BESTATT, grunnlag)
        elif mangler:
            port("ingen_gjenbruk_av_ugyldige_kandidater", IKKE_KONKLUDERT,
                 f"mappene {', '.join(mangler)} finnes ikke; {grunnlag}")
        else:
            port("ingen_gjenbruk_av_ugyldige_kandidater", BESTATT, grunnlag)

    if not ko_ok:
        port("kontroll_mot_treningsbilder", IKKE_KONKLUDERT, "køen ble ikke bygget")
    elif not a.known_images or not ko_sum.get("known_images_indexed"):
        port("kontroll_mot_treningsbilder", IKKE_KONKLUDERT,
             "ingen eksisterende treningsbilder indeksert; gi mappen(e) med --known-images")
    else:
        c = ko_sum.get("counts") or {}
        port("kontroll_mot_treningsbilder", BESTATT,
             f"{ko_sum['known_images_indexed']} kjente bilder indeksert; "
             f"{c.get('hoppet_over_eksakt_duplikat_kjent', 0)} eksakte duplikater utelatt, "
             f"{c.get('flagget_naer_duplikat', 0)} nærduplikater flagget for manuell kontroll")

    u = kjoring.data.get("uavhengighet")
    if u is None:
        port("ny_uavhengig_stikkprove", IKKE_KONKLUDERT, "stikkprøven før OCR ble ikke laget")
    elif not u["tidligere_stikkprover"]:
        port("ny_uavhengig_stikkprove", IKKE_KONKLUDERT,
             "ingen --forrige-stikkprove; uavhengighet fra forrige stikkprøve kan ikke kontrolleres")
    elif u["overlapp_med_ny_stikkprove"]:
        port("ny_uavhengig_stikkprove", IKKE_BESTATT,
             f"{u['overlapp_med_ny_stikkprove']} funn fra forrige stikkprøve er trukket på nytt")
    elif u["tidligere_funn_gjenfunnet"] < u["tidligere_funn"]:
        port("ny_uavhengig_stikkprove", IKKE_KONKLUDERT,
             f"{u['tidligere_funn'] - u['tidligere_funn_gjenfunnet']} av {u['tidligere_funn']} funn fra forrige "
             "stikkprøve finnes ikke i rapportdataene (annen --pseudonym-map?); utelatelsen kan ikke bekreftes")
    else:
        port("ny_uavhengig_stikkprove", BESTATT,
             f"{u['ny_stikkprove_funn']} nye funn, 0 overlapp; alle {u['tidligere_funn']} tidligere funn gjenfunnet "
             f"og utelatt (frø {u['fro']})")

    sp = kjoring.data.get("sporbarhet")
    if sp is None:
        port("full_sporbarhet", IKKE_KONKLUDERT, "sporbarhetskontrollen ble ikke kjørt")
    elif not sp["rader_i_koen"]:
        port("full_sporbarhet", IKKE_KONKLUDERT, "køen er tom; ingenting å spore")
    else:
        ok = sp["fullt_sporbare"] == sp["rader_i_koen"]
        port("full_sporbarhet", BESTATT if ok else IKKE_BESTATT,
             f"{sp['fullt_sporbare']} av {sp['rader_i_koen']} rader fullt sporbare; mangler "
             f"{sp['mangler_per_felt'] or 0}, avvik {sp['avvik_per_type'] or 0}; detaljer i "
             f"{MAPPER['sporbarhet']}/sporbarhet.csv")


def _markdown(rapport: dict) -> str:
    linjer = [f"# ML-009.2 lokal validering ({rapport['tidspunkt']})", "",
              f"Commit `{rapport['miljo'].get('git_commit')}` på `{rapport['miljo'].get('git_gren')}`, "
              f"Python {rapport['miljo'].get('python')}, tesseract {rapport['miljo'].get('tesseract')}.", "",
              "## Porter", "", "| Port | Status | Grunnlag |", "|---|---|---|"]
    linjer += [f"| {n} | {p['status']} | {p['grunnlag']} |" for n, p in rapport["porter"].items()]
    linjer += ["", "## Steg", "", "| Steg | Status | Sekunder |", "|---|---|---|"]
    linjer += [f"| {s['steg']} | {s['status']} | {s['sekunder']} |" for s in rapport["steg"]]
    linjer += ["", "## Resultater", "", "```json", json.dumps(rapport["resultater"], ensure_ascii=False, indent=2),
               "```", ""]
    if rapport.get("rapporter_uten_video"):
        linjer += ["## Rapporter uten video", "", "```json",
                   json.dumps(rapport["rapporter_uten_video"], ensure_ascii=False, indent=2), "```", ""]
    for tittel, nokkel in (("Ugyldige ML-009-kandidater (gjenbruk)", "gjenbruk"), ("Sporbarhet", "sporbarhet"),
                           ("Uavhengig stikkprøve", "uavhengighet")):
        if rapport.get(nokkel):
            linjer += [f"## {tittel}", "", "```json", json.dumps(rapport[nokkel], ensure_ascii=False, indent=2),
                       "```", ""]
    if rapport.get("kildelekkasje"):
        linjer += ["## Kildelekkasje", "", "```json",
                   json.dumps(rapport["kildelekkasje"], ensure_ascii=False, indent=2), "```", ""]
    if rapport.get("evaluering"):
        linjer += ["## Evaluering av stikkprøvene", "", "```json",
                   json.dumps(rapport["evaluering"], ensure_ascii=False, indent=2), "```", ""]
    linjer += ["Rapporten har bare tall og pseudonyme ID-er. Detaljer med adresser står i *.local.*-filene.", ""]
    return "\n".join(linjer)


def skriv_rapport(ut: Path, rapport: dict, sensitive: set[str], navn_json: str = RAPPORT_JSON,
                  navn_md: str = RAPPORT_MD) -> bool:
    """Skriv rapporten. Treff mot sensitive strenger gjør den lokal. Returnerer om den er delbar."""
    tekst_json = json.dumps(rapport, ensure_ascii=False, indent=2) + "\n"
    tekst_md = _markdown(rapport)
    lavt = (tekst_json + tekst_md).lower()
    treff = sum(1 for s in sensitive if s and s in lavt)
    rapport["porter"]["ingen_kundeopplysninger_i_rapporten"] = {
        "status": BESTATT if not treff else IKKE_BESTATT,
        "grunnlag": f"skannet mot {len(sensitive)} adresser, originalnavn, inspeksjonskoder og hjemmemappen; "
                    f"{treff} treff"}
    tekst_json = json.dumps(rapport, ensure_ascii=False, indent=2) + "\n"
    tekst_md = _markdown(rapport)
    if treff:
        navn_json = navn_json.replace(".json", ".local.json")
        navn_md = navn_md.replace(".md", ".local.md")
    (ut / navn_json).write_text(tekst_json, encoding="utf-8")
    (ut / navn_md).write_text(tekst_md, encoding="utf-8")
    return not treff


def kjor(args: argparse.Namespace) -> int:
    start = time.monotonic()
    sjekk = forhandssjekk(args)
    if not sjekk["ok"]:
        print(json.dumps({"forhandssjekk": sjekk}, ensure_ascii=False, indent=2))
        print("FEIL: forhåndssjekken feilet. Ingenting er kjørt.", file=sys.stderr)
        return 2
    kj = Kjoring(args)
    kj.mappe("logger").mkdir(parents=True, exist_ok=True)
    arbeidstre_for = git("status", "--porcelain")
    original_for = originaldata(args)
    a, py = args, (lambda s: str(HER / s))

    kode = kj.steg_kommando("verifiser", [py("video_identity.py"), "verifiser", "--koblingstabell",
                                          str(a.koblingstabell), "--inventar", str(a.inventar), "--unikt-inventar",
                                          str(a.unikt_inventar), "--forvent-unike", str(a.forvent_unike),
                                          "--sjekk-disk", "--rehash-antall", str(a.rehash_antall)])
    try:
        verifisering = json.loads(kj.data.get("stdout_verifiser") or "{}")
    except json.JSONDecodeError:
        verifisering = {}
    if kode == 1:  # 1 = kontrollen fant avvik; stegene kan likevel kjøres og telles
        kj.steg[-1]["status"] = "ok"
        kj.steg[-1]["merk"] = "verifiseringen fant avvik; se porten"
    kj.steg_kommando("parse_reports", [py("parse_reports.py"), "--reports-dir", str(a.rapporter),
                                       "--out", str(kj.mappe("rapporter"))])
    kj.steg_kommando("match_videos", [py("match_videos.py"), "--video-mapping", str(a.koblingstabell),
                                      "--parsed-dir", str(kj.mappe("rapporter")),
                                      "--out", str(kj.mappe("rapporter"))], krever=("parse_reports",))
    kj.steg_funksjon("rapporter_uten_video", lambda: _rapporter_uten_video(kj), krever=("match_videos",))
    ko_argv = [py("build_report_tk_candidates.py"), "--parsed-dir", str(kj.mappe("rapporter")),
               "--pseudonym-map", str(a.pseudonym_map), "--out", str(kj.mappe("ko")), "--krev-videoidentitet"]
    for mappe in a.known_images:
        ko_argv += ["--known-images", str(mappe)]
    if a.ugyldige_kandidater is not None:
        ko_argv += ["--ugyldige-kandidater", str(a.ugyldige_kandidater)]
    kj.steg_kommando("ko", ko_argv, krever=("match_videos",))
    kj.steg_funksjon("manifest", lambda: _manifestsjekk(kj), krever=("ko",))
    kj.steg_funksjon("kildelekkasje", lambda: _kildelekkasje(kj), krever=("ko",))
    ekskl = [x for sti in a.forrige_stikkprove for x in ("--ekskluder", str(sti))]
    kj.steg_kommando("stikkprove_for", [py("ml009_stikkprove.py"), "lag", "--parsed-dir", str(kj.mappe("rapporter")),
                                        "--pseudonym-map", str(a.pseudonym_map), "--out",
                                        str(kj.mappe("stikkprove_for")), "--antall", str(a.antall), "--fro",
                                        str(a.fro_stikkprove), "--ocr-ko", str(kj.mappe("ko")), *ekskl],
                     krever=("ko",))
    # Alle OCR-godkjente rader; forrige stikkprøve markeres bare (var_i_tidligere_stikkprove).
    kj.steg_kommando("alle_godkjente", [py("ml009_stikkprove.py"), "lag-godkjent", "--alle", "--ko-dir",
                                        str(kj.mappe("ko")), "--out", str(kj.mappe("alle_godkjente")),
                                        "--fro", str(a.fro_stikkprove + 1), *ekskl], krever=("ko",))
    if a.ugyldige_kandidater is not None:
        kj.steg_funksjon("gjenbruk_ugyldige", lambda: _gjenbruk(kj), krever=("ko",))
    kj.steg_funksjon("sporbarhet", lambda: _sporbarhet(kj), krever=("ko",))
    kj.steg_funksjon("uavhengig_stikkprove", lambda: _uavhengighet(kj), krever=("stikkprove_for",))
    if a.kjor_tester:
        if finnes_modul("pytest"):
            kj.steg_kommando("tester", ["-m", "pytest", *(str(REPO / m) for m in TESTMAPPER), "-q", "-p",
                                        "no:cacheprovider"])
            siste = [linje for linje in (kj.data.get("stdout_tester") or "").splitlines() if linje.strip()]
            kj.data["testsammendrag"] = siste[-1] if siste else "ingen utdata"
        else:
            kj.steg.append({"steg": "tester", "status": "hoppet_over", "sekunder": 0.0, "merk": "pytest mangler"})

    original = sammenlign_originaldata(original_for, originaldata(args))
    arbeidstre_etter = git("status", "--porcelain")
    arbeidstre_ok = None if arbeidstre_for is None or arbeidstre_etter is None else arbeidstre_for == arbeidstre_etter
    res = _resultater(kj)
    rapport = {
        "ml": "ML-009.2",
        "fase": "kjor",
        "tidspunkt": datetime.now().isoformat(timespec="seconds"),
        "miljo": {k: v for k, v in sjekk.items() if k not in {"feil", "ok"}},
        "parametre": {"forvent_unike": a.forvent_unike, "antall_per_stikkprove": a.antall,
                      "fro_stikkprove_for_ocr": a.fro_stikkprove, "fro_rekkefolge_alle_godkjente": a.fro_stikkprove + 1,
                      "split_fro_gitt": a.split_fro is not None, "kjente_bildemapper": len(a.known_images),
                      "tidligere_stikkprover_utelatt": len(a.forrige_stikkprove),
                      "ugyldige_kandidater_gitt": a.ugyldige_kandidater is not None,
                      "testmapper": list(TESTMAPPER) if a.kjor_tester else [],
                      "ekstra_kilder": [n for n, _ in a.kilde], "krevde_kilder": sorted(a.krev_kilde)},
        "steg": kj.steg,
        "verifisering": verifisering,
        "resultater": res,
        "rapporter_uten_video": kj.data.get("uten_video"),
        "kildelekkasje": kj.data.get("kildelekkasje"),
        "gjenbruk": kj.data.get("gjenbruk"),
        "sporbarhet": kj.data.get("sporbarhet"),
        "uavhengighet": kj.data.get("uavhengighet"),
        "manifest": kj.data.get("manifest"),
        "stikkprover": {
            "for_ocr": _les_json(kj.mappe("stikkprove_for") / "oppsummering.json"),
            "alle_ocr_godkjente": _les_json(kj.mappe("alle_godkjente") / "oppsummering.json"),
        },
        "originaldata": original,
        "behandlingstid_s": round(time.monotonic() - start, 1),
    }
    rapport["porter"] = _porter(kj, verifisering, res, original, arbeidstre_ok, a.forvent_unike)
    delbar = skriv_rapport(kj.ut, rapport, _sensitive_strenger(kj))
    print(json.dumps({"porter": {k: v["status"] for k, v in rapport["porter"].items()},
                      "rapport": RAPPORT_MD if delbar else RAPPORT_MD.replace(".md", ".local.md")},
                     ensure_ascii=False, indent=2))
    print(f"\nNeste steg: vurder stikkprove.csv i {MAPPER['stikkprove_for']} og {MAPPER['alle_godkjente']} "
          "(riktig_sted = ja/nei/uklart), og kjør `evaluer`.")
    automatiske = [p["status"] for p in rapport["porter"].values() if p["status"] != VENTER]
    return 0 if all(s == BESTATT for s in automatiske) else 1


# --- Fase 2 ----------------------------------------------------------------------------

def _nokkel(rad: dict, gruppefelt: str) -> tuple[str, str]:
    """(RPT-gruppe, funnindeks): samme funn i stikkprøven før OCR og i køen."""
    return str(rad.get(gruppefelt) or "").strip(), str(rad.get("report_finding_index") or "").strip()


def samsvar_mellom_utvalg(for_rader: list[dict], alle_rader: list[dict]) -> dict:
    """Samme funn med samme videoframe i begge filene skal ha samme svar.

    Gjelder rader i stikkprøven før OCR som OCR godkjente med kandidat 1, altså
    samme bilde som køen valgte. Et ulikt svar må avklares før porten for 95 %
    kan konkludere.
    """
    alle = {_nokkel(r, "report_group"): r for r in alle_rader}
    sammenlignet, ulike = 0, []
    for r in for_rader:
        if (r.get("ocr_utfall") or "").strip() != "godkjent" \
                or (r.get("ocr_kandidat_rang") or "").strip() not in {"", "1"}:
            continue
        motpart = alle.get(_nokkel(r, "inspection_group"))
        svar_for = (r.get("riktig_sted") or "").strip().lower()
        svar_alle = (motpart.get("riktig_sted") or "").strip().lower() if motpart else ""
        if not svar_for or not svar_alle:
            continue
        sammenlignet += 1
        if svar_for != svar_alle:
            ulike.append(f"{r.get('sample_id', '?')}/{motpart.get('sample_id', '?')}")
    return {"sammenlignet": sammenlignet, "ulike_svar": len(ulike), "ulike_sample_id": ulike}


def _dekning(ut: Path, alle_rader: list[dict]) -> dict:
    """Har gjennomgangen nøyaktig de samme review_id-ene som køen?"""
    ko_ider = {r.get("review_id") for r in _les_csv(ut / MAPPER["ko"] / "report_tk_review_queue.csv")}
    ider = [r.get("review_id") for r in alle_rader]
    return {"rader_i_koen": len(ko_ider), "rader_i_gjennomgangen": len(ider),
            "mangler_i_gjennomgangen": len(ko_ider - set(ider)), "ukjente_review_id": len(set(ider) - ko_ider),
            "dupliserte_review_id": len(ider) - len(set(ider)),
            "ok": bool(ko_ider) and set(ider) == ko_ider and len(ider) == len(ko_ider)}


def _port_95(alle: dict, dekning: dict, samsvar: dict) -> dict:
    if alle["utvalgstype"] != "alle_ocr_godkjente":
        return {"status": IKKE_BESTATT,
                "grunnlag": f"{MAPPER['alle_godkjente']} er ikke en full gjennomgang (kolonnen utvalg er endret)"}
    if not dekning["ok"]:
        return {"status": IKKE_BESTATT,
                "grunnlag": f"gjennomgangen dekker ikke køen: {dekning['mangler_i_gjennomgangen']} rader mangler, "
                            f"{dekning['ukjente_review_id']} ukjente, {dekning['dupliserte_review_id']} doble"}
    if samsvar["ulike_svar"]:
        return {"status": IKKE_KONKLUDERT,
                "grunnlag": f"{samsvar['ulike_svar']} funn har ulikt svar i {MAPPER['stikkprove_for']} og "
                            f"{MAPPER['alle_godkjente']} ({', '.join(samsvar['ulike_sample_id'])}); avklar først"}
    return {"status": BESTATT if alle["krav_ml009_minst_95_prosent_riktig_blant_godkjente"] else IKKE_BESTATT,
            "grunnlag": f"{alle['riktig_sted']} av {alle['rader']} OCR-godkjente rader riktige "
                        f"({alle['andel_riktig_av_vurdert']}, {alle['vurdert']} vurdert); krever alle vurdert og "
                        f"høyst {alle['tillatte_feil']} med nei/uklart. Nedre 95 %-grense "
                        f"{alle['andel_riktig_nedre_95']}; statistisk dokumentasjon av 95 % krever minst "
                        f"{alle['min_rader_for_statistisk_dokumentasjon']} rader uten feil"}


def _sammenligning(tp: dict) -> dict | None:
    """Endring i prosentpoeng mot treffprosenten fra forrige stikkprøve (f.eks. 58,3 %)."""
    tidligere = tp.get("tidligere_oppgitt")
    if tidligere is None:
        return None

    def pp(verdi):
        return None if verdi is None else round((verdi - tidligere) * 100, 1)

    return {"tidligere_prosent": round(tidligere * 100, 1),
            "for_ocr_prosent": None if tp.get("for_ocr_alle") is None else round(tp["for_ocr_alle"] * 100, 1),
            "etter_ocr_prosent": None if tp.get("etter_ocr") is None else round(tp["etter_ocr"] * 100, 1),
            "endring_for_ocr_prosentpoeng": pp(tp.get("for_ocr_alle")),
            "endring_etter_ocr_prosentpoeng": pp(tp.get("etter_ocr")),
            "merk": ("Før OCR er sammenlignbar med forrige stikkprøve (samme type utvalg). Etter OCR gjelder bare "
                     "OCR-godkjente rader og er ikke et tilfeldig utvalg av alle funn.")}


def godkjente(args: argparse.Namespace) -> int:
    """Lag 06_alle_ocr_godkjente for en kjøring som allerede finnes."""
    from ml009_stikkprove import StikkproveError, lag_godkjent
    ut = args.ut.resolve()
    if not ((ut / RAPPORT_JSON).is_file() or (ut / RAPPORT_JSON.replace(".json", ".local.json")).is_file()):
        print("FEIL: finner ikke valideringsrapporten fra `kjor` i --ut", file=sys.stderr)
        return 2
    if any(not sti.is_file() for sti in args.forrige_stikkprove):
        print("FEIL: en --forrige-stikkprove finnes ikke", file=sys.stderr)
        return 2
    try:
        res = lag_godkjent(ut / MAPPER["ko"], ut / MAPPER["alle_godkjente"], MIN_VURDERT, args.fro,
                           list(args.forrige_stikkprove), alle=True)
    except (StikkproveError, OSError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print(f"\nNeste steg: vurder stikkprove.csv i {MAPPER['alle_godkjente']} (riktig_sted = ja/nei/uklart), "
          "og kjør `evaluer`.")
    return 0


def evaluer_kjoring(args: argparse.Namespace) -> int:
    from ml009_stikkprove import GYLDIGE_SVAR, StikkproveError, _les_vurdering, evaluer
    ut = args.ut.resolve()
    rapport = _les_json(ut / RAPPORT_JSON) or _les_json(ut / RAPPORT_JSON.replace(".json", ".local.json"))
    if not rapport:
        print("FEIL: finner ikke valideringsrapporten fra `kjor` i --ut", file=sys.stderr)
        return 2
    for_csv = ut / MAPPER["stikkprove_for"] / "stikkprove.csv"
    alle_csv = ut / MAPPER["alle_godkjente"] / "stikkprove.csv"
    if not alle_csv.is_file():
        print(f"FEIL: finner ikke {MAPPER['alle_godkjente']}/stikkprove.csv. Lag den med "
              "`godkjente --ut <samme mappe>` og vurder den først.", file=sys.stderr)
        return 2
    try:
        for_ = evaluer(for_csv)
        alle = evaluer(alle_csv)
        for_rader, alle_rader = _les_vurdering(for_csv), _les_vurdering(alle_csv)
    except (StikkproveError, OSError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    gyldig = not for_["ugyldige_svar"] and not alle["ugyldige_svar"]
    samsvar = samsvar_mellom_utvalg(for_rader, alle_rader)
    dekning = _dekning(ut, alle_rader)
    for_nokler = {_nokkel(r, "inspection_group") for r in for_rader}
    bare_i_alle = sum(1 for r in alle_rader
                      if (r.get("riktig_sted") or "").strip().lower() in GYLDIGE_SVAR
                      and (r.get("var_i_tidligere_stikkprove") or "").strip() != "ja"
                      and _nokkel(r, "report_group") not in for_nokler)
    evaluering = {
        "stikkprove_for_ocr": for_,
        "alle_ocr_godkjente": alle,
        "dekning_av_koen": dekning,
        "samsvar_mellom_utvalgene": samsvar,
        "nye_vurderte_funn": {"for_ocr": for_["vurdert"], "bare_i_alle_ocr_godkjente": bare_i_alle,
                              "totalt": for_["vurdert"] + bare_i_alle},
        "treffprosent": {
            "for_ocr_alle": for_["andel_riktig_av_vurdert"],
            "for_ocr_tk_re": (for_.get("ocr_filter") or {}).get("for_ocr_tk_re", {}).get("andel"),
            "etter_ocr": alle["andel_riktig_av_vurdert"],
            "etter_ocr_nedre_95": alle["andel_riktig_nedre_95"],
            "tidligere_oppgitt": args.tidligere_treffprosent / 100 if args.tidligere_treffprosent else None,
        },
    }
    evaluering["sammenligning_med_tidligere"] = _sammenligning(evaluering["treffprosent"])
    porter = rapport["porter"]
    # Kravet gjelder stikkprøven før OCR alene, slik at den kan sammenlignes med den forrige.
    porter["stikkprove_minst_24_vurdert"] = {
        "status": BESTATT if for_["krav_ml009_final_minst_24_vurdert"] and gyldig else IKKE_BESTATT,
        "grunnlag": f"{for_['vurdert']} vurdert før OCR, {alle['vurdert']} av {alle['rader']} OCR-godkjente; "
                    f"ugyldige svar: {len(for_['ugyldige_svar']) + len(alle['ugyldige_svar'])}"}
    porter["minst_95_prosent_riktig_blant_godkjente"] = _port_95(alle, dekning, samsvar)
    rapport["fase"] = "evaluer"
    rapport["evaluering"] = evaluering
    rapport["tidspunkt_evaluering"] = datetime.now().isoformat(timespec="seconds")
    sensitive: set[str] = set()
    hjem = str(Path.home())
    if len(hjem) >= 6:
        sensitive = {hjem.lower(), hjem.lower().replace("\\", "/")}
    rapporter = ut / MAPPER["rapporter"] / "findings.json"
    if rapporter.is_file():
        sensitive |= {str(f.get("address") or "").strip().lower()
                      for f in json.loads(rapporter.read_text(encoding="utf-8"))
                      if len(str(f.get("address") or "").strip()) >= 6}
    delbar = skriv_rapport(ut, rapport, sensitive, "valideringsrapport_endelig.json", "valideringsrapport_endelig.md")
    print(json.dumps({"treffprosent": evaluering["treffprosent"],
                      "porter": {k: v["status"] for k, v in porter.items()},
                      "rapport": "valideringsrapport_endelig.md" if delbar else "valideringsrapport_endelig.local.md"},
                     ensure_ascii=False, indent=2))
    return 0 if all(p["status"] == BESTATT for p in porter.values()) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kommando", required=True)
    k = sub.add_parser("kjor", help="Kjør alle automatiske steg og skriv valideringsrapporten")
    k.add_argument("--koblingstabell", type=Path, required=True)
    k.add_argument("--inventar", type=Path, required=True)
    k.add_argument("--unikt-inventar", type=Path, required=True)
    k.add_argument("--rapporter", type=Path, required=True, help="Mappen med PDF-rapportene")
    k.add_argument("--pseudonym-map", type=Path, required=True)
    k.add_argument("--known-images", type=Path, action="append", default=[],
                   help="Eksisterende treningsbilder (kontroll mot duplikater). Kan gjentas.")
    k.add_argument("--forrige-stikkprove", type=Path, action="append", default=[],
                   help="Tidligere stikkprove.csv; funnene der trekkes ikke på nytt. Kan gjentas.")
    k.add_argument("--kilde", type=_kilde_arg, action="append", default=[],
                   help="NAVN=STI til en annen datakilde for lekkasjekontrollen. Kan gjentas.")
    k.add_argument("--krev-kilde", action="append", default=[], metavar="NAVN",
                   help="Kilde som må være med i lekkasjekontrollen og ha grupper. Kan gjentas.")
    k.add_argument("--ugyldige-kandidater", type=Path, default=None,
                   help="Registeret fra ml009_ugyldige_kandidater.py (de 15 gamle kandidatene)")
    k.add_argument("--split-fro", type=int, default=None, help="Serverens split-frø (forventet split)")
    k.add_argument("--forvent-unike", type=int, default=768)
    k.add_argument("--rehash-antall", type=int, default=5)
    k.add_argument("--antall", type=int, default=MIN_VURDERT, help="Funn per stikkprøve")
    k.add_argument("--fro-stikkprove", type=int, default=STANDARD_FRO_STIKKPROVE)
    k.add_argument("--kjor-tester", action="store_true",
                   help="Kjør pytest training/tests, scripts og server til slutt")
    k.add_argument("--ut", type=Path, required=True, help="Ny, tom mappe utenfor git-arbeidstreet")
    g = sub.add_parser("godkjente", help="Lag 06_alle_ocr_godkjente for en kjøring som allerede finnes")
    g.add_argument("--ut", type=Path, required=True, help="Mappen fra `kjor`")
    g.add_argument("--forrige-stikkprove", type=Path, action="append", default=[],
                   help="Forrige stikkprove.csv; radene der markeres i var_i_tidligere_stikkprove. Kan gjentas.")
    g.add_argument("--fro", type=int, default=STANDARD_FRO_STIKKPROVE + 1, help="Frø for rekkefølgen")
    e = sub.add_parser("evaluer", help="Tell de manuelle vurderingene og avgjør stikkprøvekravene")
    e.add_argument("--ut", type=Path, required=True)
    e.add_argument("--tidligere-treffprosent", type=float, default=None,
                   help="Treffprosenten fra forrige ML-009-stikkprøve, til sammenligning (f.eks. 58.3)")
    args = parser.parse_args(argv)
    if args.kommando == "kjor" and args.antall < MIN_VURDERT:
        parser.error(f"--antall må være minst {MIN_VURDERT}")
    return {"kjor": kjor, "godkjente": godkjente, "evaluer": evaluer_kjoring}[args.kommando](args)


if __name__ == "__main__":
    raise SystemExit(main())
