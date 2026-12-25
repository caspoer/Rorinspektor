"""Match each parsed report's findings to its source video (by address) and
extract the actual video frame for each finding, as a higher-res alternative to
the PDF's embedded (downscaled) photo.

HVORDAN TIDSPUNKTET FINNES (endret — les dette):
Tidligere ble tidspunktet regnet ut som `posisjon_m / hastighet`, med farten
estimert fra IF-markørens posisjon delt på videolengden. Det forutsetter jevn
kamerafart gjennom hele inspeksjonen, og det stemmer ikke: operatøren stopper
opp og filmer der det er noe å se — altså nøyaktig ved funnene. Et tidsavvik på
10 % svarer til flere meter rør, og bildet kunne dermed vise noe helt annet enn
koden sa.

Nå brukes den lineære utregningen kun som SENTRUM i et søkevindu. Rapportens
innebygde foto er fasit for hvilken frame funnet gjelder, så vi finner den
videoframen som likner mest på det (se frame_align.py) og lagrer likhetsscoren.
Funn som ikke får et godt nok treff får `video_frame = null` og faller tilbake
til rapportfotoet i prepare_dataset.py, i stedet for å bli med videre som feil
merket data.

FLERE RØRSTREKK PER ADRESSE (rettet 17.12.2026):
Én rapport kan dekke flere rørstrekk, og meterstanden starter på 0 i hvert.
Målt 17.08: 150 av 246 funn ligger i slike rapporter, og 17 av 37 adresser har
mer enn én IF-markør. Tidligere ble bare SISTE IF-markør brukt
(`{m["address"]: m["posisjon_m"] ...}`), og farten ble regnet ut som den ene
lengden delt på hele videoen. For disse adressene er det lineære estimatet
meningsløst. Nå gjelder:

  - nøyaktig én IF-markør (> 0 m): lineært estimat som sentrum i søkevinduet,
    som før.
  - ingen IF-markør eller flere: ingen estimat. Funn med rapportfoto søkes mot
    HELE videoen. Funn uten rapportfoto får ingen videoframe.

I tillegg lagres opptil --top-k adskilte kandidater per funn
(`video_frame_kandidater`), slik at OCR-kontrollen i
build_report_tk_candidates.py kan velge den som viser riktig meterstand.
Filnavnene har funnets indeks, så to funn på samme meter i hvert sitt strekk
ikke lenger overskriver hverandre.

VIDEOIDENTITET (ML-009.2, 17.12.2026):
Med --video-mapping brukes den lokale koblingstabellen video_mapping.local.csv
(se video_identity.py) i stedet for å lete i mapper:
  - Adressen matches mot ORIGINALNAVNENE i tabellen (samme regel som før),
    men filen som åpnes er den pseudonymiserte kopien (V-....mp4).
  - Eksakte kopier (samme SHA-256) er én video. Den søkes én gang og teller
    én gang, selv om den finnes i flere mapper eller under flere navn.
  - video_fil, video_id og video_sha256 i findings_with_video.json er
    pseudonymiserte. Videoframes får navn etter VideoID, ikke adresse.
  - Hvert funn får video_kobling_status: entydig, tvetydig eller mangler, med
    årsaker i video_kobling_merknader. Tvetydige koblinger godkjennes aldri
    automatisk; de merkes og føres videre for manuell kontroll.
  - Manglende og tvetydige koblinger skrives i egne lokale registre:
    video_mangler.local.csv og video_tvetydig.local.csv. Tall uten adresser
    står i match_videos_oppsummering.json.
Uten --video-mapping virker skriptet som før, med originale filnavn i
--videos-dir. Da får funnene ingen video_id/video_sha256.

Usage (Windows):
    python training\\match_videos.py ^
        --video-mapping C:\\rorinspektor-training\\video_mapping.local.csv ^
        --parsed-dir C:\\rorinspektor-training\\reports_parsed ^
        --out C:\\rorinspektor-training\\reports_parsed_video_20261217
    python training\\match_videos.py --videos-dir "%USERPROFILE%\\OneDrive\\Zapit_Videoer" ^
        --parsed-dir C:\\rorinspektor-training\\reports_parsed ^
        --out C:\\rorinspektor-training\\reports_parsed
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))

from frame_align import align_findings_in_video, imread_unicode, imwrite_unicode, signature  # noqa: E402
from video_identity import (  # noqa: E402
    Koblingstabell, Video, VideoIdentitetFeil, adresse_i_navn, inspeksjonskode, les_koblingstabell,
)
from video_identity import normaliser_navn as normalize  # noqa: E402  (flyttet dit, uendret)

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}

KOBLING_ENTYDIG = "entydig"
KOBLING_TVETYDIG = "tvetydig"
KOBLING_MANGLER = "mangler"
MANGLER_FELTER = ["rapport", "arsak", "video_id", "video_fil", "antall_funn"]
TVETYDIG_FELTER = ["rapport", "strekk_overskrift", "arsak", "videoer", "antall_funn", "detalj"]


@dataclass(frozen=True)
class VideoKilde:
    """Én unik video slik dette skriptet bruker den.

    sti:       filen som åpnes
    navn:      filnavnet som skrives i video_fil (pseudonymisert med koblingstabell)
    sokenavn:  filnavn uten endelse som adresse og strekknavn matches mot. Med
               koblingstabell er det originalnavnene, som bare brukes lokalt.
    """

    sti: Path
    navn: str
    sokenavn: tuple[str, ...]
    storrelse: int
    video_id: str | None = None
    sha256: str | None = None
    inspeksjoner: tuple[str, ...] = ()

    @classmethod
    def fra_fil(cls, sti: Path) -> "VideoKilde":
        kode = inspeksjonskode(sti.name)
        return cls(sti=sti, navn=sti.name, sokenavn=(sti.stem,), storrelse=sti.stat().st_size,
                   inspeksjoner=(kode,) if kode else ())

    @classmethod
    def fra_video(cls, video: Video) -> "VideoKilde":
        return cls(sti=video.sti, navn=video.filnavn,
                   sokenavn=tuple(PureWindowsPath(n).stem for n in video.originalnavn),
                   storrelse=video.bytes, video_id=video.video_id, sha256=video.sha256,
                   inspeksjoner=video.inspeksjoner)

    @property
    def identitet(self) -> str:
        """SHA-256 når den er kjent, ellers stien. Samme identitet = samme video."""
        return self.sha256 or str(self.sti)


def _sokenavn(v) -> tuple[str, ...]:
    return v.sokenavn if isinstance(v, VideoKilde) else (v.stem,)


def _storrelse(v) -> int:
    return v.storrelse if isinstance(v, VideoKilde) else v.stat().st_size


def _sorteringsnavn(v) -> str:
    return (v.video_id or v.navn) if isinstance(v, VideoKilde) else v.name


def find_videos_for_address(address, videos_dirs):
    """Alle videoer som matcher adressen (eksakt navn foran delstreng)."""
    target = normalize(address)
    # Bulk-downloaded filenames (zapit_download.ps1) look like
    # "#AM0000_Eksempelveien 1, Sted_Strekknavn.mp4" — DispId + address +
    # video name, not just the address — so match by substring, not equality.
    exact = []
    substring = []
    for videos_dir in videos_dirs:
        if not Path(videos_dir).exists():
            continue
        for f in Path(videos_dir).iterdir():
            if f.suffix.lower() not in VIDEO_EXTS:
                continue
            stem_norm = normalize(f.stem)
            if stem_norm == target:
                exact.append(f)
            elif adresse_i_navn(address, f.stem):
                substring.append(f)
    return exact or substring


def find_video_for_address(address, videos_dirs):
    candidates = find_videos_for_address(address, videos_dirs)
    if not candidates:
        return None
    # Prefer the largest file among duplicates (more likely the complete download).
    return max(candidates, key=lambda f: f.stat().st_size)


def velg_video(kandidater, strekk_overskrift):
    """Velg video for et funn. Returnerer (video | None, begrunnelse).

    Har adressen flere videoer, og nøyaktig én av dem har rørstrekkets navn
    (fra "Foto fra <strekk>" i rapporten) i filnavnet, brukes den. Ellers
    brukes den største filen, og valget merkes som usikkert. main() søker da
    i alle videoene (se videoer_for_funn). Om filnavnene faktisk inneholder
    strekknavnet er ikke kontrollert mot ekte data.
    """
    if not kandidater:
        return None, "ingen_video"
    if len(kandidater) == 1:
        return kandidater[0], "eneste_video"
    strekk = normalize(strekk_overskrift or "")
    if len(strekk) >= 4:
        treff = [v for v in kandidater if any(strekk in normalize(n) for n in _sokenavn(v))]
        if len(treff) == 1:
            return treff[0], "strekknavn_i_filnavn"
    return max(kandidater, key=_storrelse), "storste_av_flere_usikker"


def videoer_for_funn(kandidater, strekk_overskrift):
    """Videoene et funn skal søkes i, og begrunnelsen.

    Er valget entydig (én video, eller strekknavnet i filnavnet), søkes bare
    den. Ellers søkes alle adressens videoer, og kandidatframes fra alle tas
    vare på. Stikkprøven ML-009 (17.12.2026) viste at den største filen ofte
    var feil kjøring, retning eller dag; OCR-kontrollen i
    build_report_tk_candidates.py velger da blant kandidatene fra alle.
    """
    video, valg = velg_video(kandidater, strekk_overskrift)
    if valg == "storste_av_flere_usikker":
        return sorted(kandidater, key=_sorteringsnavn), "alle_videoer_sokt"
    return ([video] if video is not None else []), valg


def get_video_duration(video_path):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    if fps <= 0 or frame_count <= 0:
        return None
    return frame_count / fps


def video_kan_aapnes(video_path):
    cap = cv2.VideoCapture(str(video_path))
    ok = cap.isOpened()
    cap.release()
    return ok


def finn_videokilder(adresse, videos_dirs, koblingstabell: Koblingstabell | None):
    """Unike videoer for en rapport. Med koblingstabell er eksakte kopier
    (samme SHA-256) allerede slått sammen til én video."""
    if koblingstabell is not None:
        return [VideoKilde.fra_video(v) for v in koblingstabell.finn_for_adresse(adresse)]
    return [VideoKilde.fra_fil(p) for p in find_videos_for_address(adresse, videos_dirs or [])]


def kobling_for_funn(alle, valgte, valg, rapporter_per_video, utilgjengelig):
    """Status og årsaker for koblingen rapport -> video for ett funn.

    alle:    alle unike videoer for rapporten
    valgte:  videoene funnet skal søkes i (før utilgjengelige er fjernet)
    Returnerer (status, merknader, søkbare videoer).
    """
    sokbare = [v for v in valgte if v.identitet not in utilgjengelig]
    merknader = []
    if not alle:
        return KOBLING_MANGLER, ["ingen_video_for_rapport"], []
    if not sokbare:
        return KOBLING_MANGLER, sorted({utilgjengelig[v.identitet] for v in valgte}), []
    if valg == "alle_videoer_sokt":
        merknader.append("flere_videoer_uklart_valg")
        if len({k for v in alle for k in v.inspeksjoner}) > 1:
            merknader.append("videoer_fra_flere_inspeksjoner")
    if len(sokbare) < len(valgte):
        merknader.append("noen_videoer_utilgjengelige")
    if any(len(rapporter_per_video[v.identitet]) > 1 for v in sokbare):
        merknader.append("samme_video_flere_rapporter")
    if any(len(v.inspeksjoner) > 1 for v in sokbare):
        merknader.append("samme_video_flere_inspeksjoner")
    return (KOBLING_TVETYDIG if merknader else KOBLING_ENTYDIG), merknader, sokbare


def skriv_csv(path, felter, rader):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=felter)
        writer.writeheader()
        writer.writerows(rader)


TIDSESTIMAT_LINEAERT = "lineaert_en_if"
TIDSESTIMAT_INGEN_IF = "ingen_if_hele_videoen"
TIDSESTIMAT_FLERE_IF = "flere_if_hele_videoen"


def if_per_strekk(markers):
    """IF-lengder per (adresse, strekk_overskrift). Krever at parse_reports.py
    har registrert strekk_overskrift; ellers er strekket None."""
    ut = defaultdict(list)
    for m in markers:
        if m.get("kode") == "IF":
            ut[(m["address"], m.get("strekk_overskrift"))].append(float(m["posisjon_m"]))
    return dict(ut)


def tidsestimat_per_adresse(markers):
    """IF-markører per adresse og hvilken tidsestimering som er gyldig.

    Returnerer {adresse: {"if_posisjoner": [...], "metode": ...}}. Lineært
    estimat er bare gyldig når adressen har nøyaktig én IF-markør med
    positiv lengde. Med flere IF-markører er det flere rørstrekk, og en fart
    regnet fra én av dem stemmer ikke for de andre.
    """
    per_adresse = defaultdict(list)
    for m in markers:
        if m.get("kode") == "IF":
            per_adresse[m["address"]].append(float(m["posisjon_m"]))
    ut = {}
    for adresse, posisjoner in per_adresse.items():
        if len(posisjoner) == 1 and posisjoner[0] > 0:
            metode = TIDSESTIMAT_LINEAERT
        elif len(posisjoner) > 1:
            metode = TIDSESTIMAT_FLERE_IF
        else:
            metode = TIDSESTIMAT_INGEN_IF
        ut[adresse] = {"if_posisjoner": posisjoner, "metode": metode}
    return ut


def frame_filnavn(adresse, indeks, posisjon_m, kandidat_nr):
    """Unikt filnavn per funn og kandidat. Indeksen er funnets plass i
    findings.json, så to funn på samme meter i ulike strekk ikke kolliderer."""
    return (f"{adresse.replace(' ', '_')}_{indeks:04d}_{posisjon_m}m_k{kandidat_nr}.jpg"
            .replace(",", "_"))


def frame_filnavn_video(video_id, indeks, posisjon_m, kandidat_nr):
    """Adressefritt filnavn når videoen har VideoID (koblingstabell)."""
    return f"{video_id}_{indeks:04d}_{posisjon_m}m_k{kandidat_nr}.jpg".replace(",", "_")


def histogram(scores, bins=10):
    """Enkel tekst-histogram, slik at terskelen kan settes ut fra hvordan
    scorene faktisk fordeler seg og ikke ut fra en gjetning."""
    scores = [s for s in scores if s is not None]
    if not scores:
        return ["(ingen scorer)"]
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-9:
        return [f"  alle scorer = {lo:.3f} ({len(scores)} stk)"]
    width = (hi - lo) / bins
    counts = Counter(min(bins - 1, int((s - lo) / width)) for s in scores)
    peak = max(counts.values())
    lines = []
    for b in range(bins):
        c = counts.get(b, 0)
        bar = "#" * int(round(30 * c / peak)) if peak else ""
        lines.append(f"  {lo + b * width:6.3f}–{lo + (b + 1) * width:6.3f}  {c:4d} {bar}")
    return lines


def skriv_registre(out_dir, findings, videos_for_addr, utilgjengelig, utilgjengelig_funn, koblingstabell):
    """Skriv manglende og tvetydige koblinger hver for seg.

    Filene har adresser og heter derfor *.local.csv (gitignorert). De skrives
    alltid, også tomme, slik at null rader er et synlig resultat.
    """
    funn_per_rapport = Counter(f["address"] for f in findings)
    mangler = []
    for addr, videoer in sorted(videos_for_addr.items()):
        if not videoer:
            mangler.append({"rapport": addr, "arsak": "ingen_video_for_rapport", "video_id": "",
                            "video_fil": "", "antall_funn": funn_per_rapport[addr]})
        for v in videoer:
            if v.identitet in utilgjengelig:
                mangler.append({"rapport": addr, "arsak": utilgjengelig[v.identitet], "video_id": v.video_id or "",
                                "video_fil": v.navn, "antall_funn": utilgjengelig_funn[(addr, v.identitet)]})
    skriv_csv(out_dir / "video_mangler.local.csv", MANGLER_FELTER, mangler)

    tvetydig = Counter()
    for f in findings:
        if f["video_kobling_status"] != KOBLING_TVETYDIG:
            continue
        for merknad in f["video_kobling_merknader"]:
            tvetydig[(f["address"], f.get("strekk_overskrift") or "", merknad, ";".join(f["videoer_sokt"]))] += 1
    rader = [{"rapport": a, "strekk_overskrift": s, "arsak": m, "videoer": v, "antall_funn": n, "detalj": ""}
             for (a, s, m, v), n in sorted(tvetydig.items())]
    if koblingstabell is not None:
        for navn, ider in sorted(koblingstabell.tvetydige_originalnavn.items()):
            rader.append({"rapport": "", "strekk_overskrift": "", "arsak": "originalnavn_med_ulikt_innhold",
                          "videoer": ";".join(ider), "antall_funn": 0, "detalj": navn})
    skriv_csv(out_dir / "video_tvetydig.local.csv", TVETYDIG_FELTER, rader)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos-dir", action="append", default=None,
                    help="Mappe med videoer med originale filnavn. Kan gis flere ganger. "
                         "Brukes når --video-mapping ikke er gitt.")
    ap.add_argument("--video-mapping", type=Path, default=None,
                    help="Lokal koblingstabell video_mapping.local.csv (VideoID, SHA256, OriginalName, "
                         "OriginalPath, PseudonymizedPath, Bytes). Gir pseudonymiserte VideoID-er og "
                         "SHA-256-basert duplikatfjerning. Kan ikke kombineres med --videos-dir.")
    ap.add_argument("--parsed-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--window", type=float, default=45.0,
                    help="Søkevindu i sekunder på hver side av det lineære estimatet.")
    ap.add_argument("--stride", type=int, default=5,
                    help="Sammenlikn hver N-te frame. Lavere = mer nøyaktig, tregere.")
    ap.add_argument("--min-score", type=float, default=0.50,
                    help="Laveste likhetsscore som godtas. Under denne settes video_frame=null "
                         "og prepare_dataset.py bruker rapportfotoet i stedet. FORELØPIG VERDI — "
                         "sett den ut fra score-fordelingen og QA-arket, ikke fra magefølelse.")
    ap.add_argument("--top-k", type=int, default=3,
                    help="Antall adskilte kandidatframes som lagres per funn, for OCR-kontrollen.")
    ap.add_argument("--min-separation", type=float, default=10.0,
                    help="Minste avstand i sekunder mellom to kandidater for samme funn.")
    ap.add_argument("--overwrite", action="store_true",
                    help="Tillat å skrive over findings_with_video.json i --out. Standard: nekt.")
    ap.add_argument("--no-align", action="store_true",
                    help="Skru av bildeforankringen og bruk kun den gamle lineære utregningen "
                         "(til sammenlikning — ikke anbefalt for produksjon).")
    args = ap.parse_args()
    if args.top_k < 1:
        ap.error("--top-k må være minst 1")
    if bool(args.videos_dir) == bool(args.video_mapping):
        ap.error("Oppgi enten --videos-dir (originale filnavn) eller --video-mapping (koblingstabell), "
                 "ikke begge og ikke ingen.")
    start = time.monotonic()
    koblingstabell = None
    if args.video_mapping:
        try:
            koblingstabell = les_koblingstabell(args.video_mapping)
        except VideoIdentitetFeil as exc:
            ap.error(str(exc))
        print(f"Koblingstabell: {koblingstabell.rader} rader, {len(koblingstabell.videoer)} unike videoer "
              f"(SHA-256)")

    parsed_dir = Path(args.parsed_dir)
    findings = json.loads((parsed_dir / "findings.json").read_text(encoding="utf-8"))
    markers = json.loads((parsed_dir / "markers.json").read_text(encoding="utf-8"))
    estimat_for = tidsestimat_per_adresse(markers)
    strekk_if = if_per_strekk(markers)

    out_dir = Path(args.out)
    if (out_dir / "findings_with_video.json").exists() and not args.overwrite:
        ap.error(f"{out_dir / 'findings_with_video.json'} finnes allerede. Velg en ny --out-mappe "
                 "(kopier parsed-mappen først) eller bruk --overwrite.")
    frames_dir = out_dir / "video_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    videos_for_addr = {}
    rapporter_per_video = defaultdict(set)   # videoidentitet -> rapporter (normalisert)
    for addr in sorted({f["address"] for f in findings}):
        videos_for_addr[addr] = finn_videokilder(addr, args.videos_dir, koblingstabell)
        for v in videos_for_addr[addr]:
            rapporter_per_video[v.identitet].add(normalize(addr))
        if not videos_for_addr[addr]:
            print(f"ADVARSEL: fant ingen video for '{addr}'")
        elif len(videos_for_addr[addr]) > 1:
            print(f"MERK: {len(videos_for_addr[addr])} videoer for '{addr}': "
                  + ", ".join(v.navn for v in videos_for_addr[addr]))

    # Hver unike video sjekkes én gang: finnes filen, og kan den åpnes?
    utilgjengelig = {}
    for v in {v.identitet: v for vs in videos_for_addr.values() for v in vs}.values():
        if not v.sti.is_file():
            utilgjengelig[v.identitet] = "videofil_mangler_paa_disk"
        elif not video_kan_aapnes(v.sti):
            utilgjengelig[v.identitet] = "video_kan_ikke_aapnes"
    if utilgjengelig:
        print(f"ADVARSEL: {len(utilgjengelig)} koblede videoer mangler eller kan ikke åpnes; "
              "se video_mangler.local.csv")

    stats = Counter()
    by_video = defaultdict(list)
    utilgjengelig_funn = Counter()   # (rapport, videoidentitet) -> funn som skulle søkt i videoen
    for indeks, f in enumerate(findings):
        info = estimat_for.get(f["address"], {"if_posisjoner": [], "metode": TIDSESTIMAT_INGEN_IF})
        f["video_frame"] = None
        f["match_score"] = None
        f["video_frame_time_s"] = None
        f["video_frame_est_time_s"] = None
        f["video_frame_kandidater"] = []
        f["if_markorer"] = len(info["if_posisjoner"])
        f["tidsestimat_metode"] = info["metode"]
        # Lengden på funnets eget strekk (fra IF-markøren i samme strekk).
        # Et funn lenger inn enn strekket er langt tyder på feil kobling.
        lengder = strekk_if.get((f["address"], f.get("strekk_overskrift")), [])
        f["strekk_lengde_m"] = lengder[0] if len(lengder) == 1 else None
        f["posisjon_utenfor_strekk"] = bool(
            f["strekk_lengde_m"] is not None and f["posisjon_m"] > f["strekk_lengde_m"] + 0.5)
        if f["posisjon_utenfor_strekk"]:
            stats["posisjon_utenfor_strekk"] += 1
        alle = videos_for_addr.get(f["address"], [])
        valgte, valg = videoer_for_funn(alle, f.get("strekk_overskrift"))
        status, merknader, videoer = kobling_for_funn(alle, valgte, valg, rapporter_per_video, utilgjengelig)
        f["video_identitet"] = "koblingstabell" if koblingstabell is not None else "filnavn"
        f["video_fil"] = videoer[0].navn if len(videoer) == 1 else None
        f["video_id"] = videoer[0].video_id if len(videoer) == 1 else None
        f["video_sha256"] = videoer[0].sha256 if len(videoer) == 1 else None
        f["videoer_sokt"] = sorted(v.navn for v in videoer)
        # Lokalt felt: inspeksjonskoder fra originalnavnene (rapport -> inspeksjon).
        f["video_inspeksjoner"] = sorted({k for v in videoer for k in v.inspeksjoner})
        f["video_valg"] = valg
        f["video_kobling_status"] = status
        f["video_kobling_merknader"] = merknader
        stats[f"video_{valg}"] += 1
        stats[f"kobling_{status}"] += 1
        for v in valgte:
            if v.identitet in utilgjengelig:
                utilgjengelig_funn[(f["address"], v.identitet)] += 1
        for video in videoer:
            by_video[(f["address"], video)].append((indeks, f))

    # Lineært estimat bare når adressen har én IF-markør OG alle funnene
    # bruker samme video. Ellers søkes hele videoen.
    videos_per_addr = Counter(addr for addr, _video in by_video)
    all_scores = []
    # Kandidater per funn, samlet over alle videoer funnet er søkt i.
    samlet: dict[int, list[dict]] = defaultdict(list)
    lav_score: dict[int, float] = {}
    estimert_tid: dict[int, float] = {}

    for (addr, video), addr_findings in by_video.items():
        duration = get_video_duration(video.sti)
        info = estimat_for.get(addr, {"if_posisjoner": [], "metode": TIDSESTIMAT_INGEN_IF})
        if info["metode"] == TIDSESTIMAT_LINEAERT and duration and videos_per_addr[addr] == 1:
            hastighet = info["if_posisjoner"][0] / duration
            print(f"{addr}: video={video.navn} ({duration:.1f}s), én IF@{info['if_posisjoner'][0]}m "
                  f"-> hastighet={hastighet:.4f} m/s (sentrum i søkevinduet)")
        else:
            # Ingen gyldig fart: søk hele videoen. Ingen standardfart-gjetning.
            hastighet = None
            print(f"{addr}: video={video.navn}, {len(info['if_posisjoner'])} IF-markører, "
                  f"{videos_per_addr[addr]} video(er) -> intet lineært estimat, søker hele videoen")

        targets = []
        for _indeks, f in addr_findings:
            est = f["posisjon_m"] / hastighet if hastighet else None
            sig = None
            if not args.no_align and f.get("image"):
                thumb_path = parsed_dir / f["image"]
                if thumb_path.exists():
                    sig = signature(imread_unicode(thumb_path))
                    if sig is None:
                        stats["fasitfoto_ubrukelig"] += 1
                else:
                    stats["fasitfoto_mangler"] += 1
            targets.append({"est_time_s": est, "signature": sig})

        n_sig = sum(1 for t in targets if t["signature"] is not None)
        vindu = f"±{args.window:.0f}s" if hastighet else "hele videoen"
        print(f"\n{addr}: {len(targets)} funn ({n_sig} med fasitfoto å forankre mot) "
              f"— søker {vindu}, hver {args.stride}. frame")
        results = align_findings_in_video(video.sti, targets, args.window, args.stride,
                                          top_k=args.top_k, min_separation_s=args.min_separation)

        for (indeks, f), res in zip(addr_findings, results):
            if res is None:
                continue
            score = res["score"]
            all_scores.append(score)
            if score is not None and score < args.min_score:
                # Dårlig treff i denne videoen: heller ingen videoframe enn feil.
                lav_score[indeks] = max(lav_score.get(indeks, -2.0), round(score, 4))
                continue

            # Filnavnet inneholder adressen, som ofte har æ/ø/å. Skrives med
            # imwrite_unicode — cv2.imwrite feiler stille på slike stier på
            # Windows og returnerer False, noe den gamle koden ikke sjekket.
            kandidater = res.get("candidates") or [res]
            for kand in kandidater:
                if kand["score"] is not None and kand["score"] < args.min_score:
                    continue
                nr = len(samlet[indeks]) + 1          # unikt også over flere videoer
                out_name = (frame_filnavn_video(video.video_id, indeks, f["posisjon_m"], nr) if video.video_id
                            else frame_filnavn(addr, indeks, f["posisjon_m"], nr))
                out_path = frames_dir / out_name
                if not imwrite_unicode(out_path, kand["frame"]):
                    print(f"  ADVARSEL: klarte ikke skrive {out_path}")
                    stats["skrivefeil"] += 1
                    continue
                samlet[indeks].append({
                    "video_frame": f"video_frames/{out_name}",
                    "time_s": round(kand["time_s"], 2),
                    "score": round(kand["score"], 4) if kand["score"] is not None else None,
                    "video_fil": video.navn,
                    "video_id": video.video_id,
                    "video_sha256": video.sha256,
                })
            if hastighet:
                estimert_tid[indeks] = round(f["posisjon_m"] / hastighet, 2)

    # Ferdigstill hvert funn: beste kandidat over alle videoer først.
    for indeks, f in enumerate(findings):
        if f["video_kobling_status"] == KOBLING_MANGLER:
            continue
        lagret = sorted(samlet.get(indeks, []),
                        key=lambda k: -(k["score"] if k["score"] is not None else -2.0))
        if not lagret:
            if indeks in lav_score:
                stats["forkastet_lav_score"] += 1
                f["match_score"] = lav_score[indeks]
            else:
                stats["ingen_frame"] += 1
            continue
        beste = lagret[0]
        f["video_frame"] = beste["video_frame"]
        f["video_frame_time_s"] = beste["time_s"]
        f["match_score"] = beste["score"]
        f["video_fil"] = beste["video_fil"]
        f["video_id"] = beste["video_id"]
        f["video_sha256"] = beste["video_sha256"]
        f["video_frame_kandidater"] = lagret
        if indeks in estimert_tid:
            f["video_frame_est_time_s"] = estimert_tid[indeks]
        stats["forankret" if beste["score"] is not None else "lineaert_estimat"] += 1
        stats[f"metode_{f['tidsestimat_metode']}"] += 1
        if len({k["video_fil"] for k in lagret}) > 1:
            stats["kandidater_fra_flere_videoer"] += 1

    with_frame = sum(1 for f in findings if f["video_frame"])
    with_thumb = sum(1 for f in findings if not f["video_frame"] and f.get("image"))
    without_any = sum(1 for f in findings if not f["video_frame"] and not f.get("image"))

    (out_dir / "findings_with_video.json").write_text(
        json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    skriv_registre(out_dir, findings, videos_for_addr, utilgjengelig, utilgjengelig_funn, koblingstabell)
    oppsummering = {
        "identitetskilde": "koblingstabell" if koblingstabell is not None else "filnavn",
        "funn": len(findings),
        "rapporter": len(videos_for_addr),
        "rapporter_uten_video": sum(1 for v in videos_for_addr.values() if not v),
        "unike_videoer_i_koblingstabell": len(koblingstabell.videoer) if koblingstabell is not None else None,
        "unike_videoer_koblet_til_rapport": len({v.identitet for vs in videos_for_addr.values() for v in vs}),
        "videoer_utilgjengelige": dict(sorted(Counter(utilgjengelig.values()).items())),
        "funn_med_videoframe": with_frame,
        "funn_med_rapportfoto_som_reserve": with_thumb,
        "funn_uten_bilde": without_any,
        "videokobling": {s: sum(1 for f in findings if f["video_kobling_status"] == s)
                         for s in (KOBLING_ENTYDIG, KOBLING_TVETYDIG, KOBLING_MANGLER)},
        "tvetydighetsarsaker": dict(sorted(Counter(
            m for f in findings if f["video_kobling_status"] == KOBLING_TVETYDIG
            for m in f["video_kobling_merknader"]).items())),
        "fordeling": dict(sorted(stats.items())),
        "parametre": {"window_s": args.window, "stride": args.stride, "min_score": args.min_score,
                      "top_k": args.top_k, "min_separation_s": args.min_separation,
                      "no_align": args.no_align},
        "behandlingstid_s": round(time.monotonic() - start, 1),
        "merk": "Ingen adresser her. Detaljer per rapport står i *.local.csv og findings_with_video.json.",
    }
    (out_dir / "match_videos_oppsummering.json").write_text(
        json.dumps(oppsummering, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n{'=' * 66}")
    print(f"{with_frame}/{len(findings)} funn fikk en videoframe")
    print(f"{with_thumb}/{len(findings)} faller tilbake til rapportfotoet (fortsatt brukbare)")
    print(f"{without_any}/{len(findings)} har verken videoframe eller foto — går tapt")
    print("\nFordeling:")
    for k, v in stats.most_common():
        print(f"  {k:24s} {v}")

    scored = [s for s in all_scores if s is not None]
    if scored:
        scored_sorted = sorted(scored)
        med = scored_sorted[len(scored_sorted) // 2]
        print(f"\nLikhetsscore (n={len(scored)}): min={min(scored):.3f} median={med:.3f} "
              f"maks={max(scored):.3f}")
        print(f"Terskel nå: {args.min_score}")
        for line in histogram(scored):
            print(line)
        print("\nSett terskelen ut fra denne fordelingen OG QA-arket (qa_sheet.py) — "
              "\nrørvegger likner på hverandre, så en score kan være høy uten at det er "
              "\nsamme sted. Bildene er fasit, ikke tallet.")

    print(f"\nVideokobling: {oppsummering['videokobling']}  "
          f"(tvetydige godkjennes ikke automatisk; se video_tvetydig.local.csv)")
    print(f"Behandlingstid: {oppsummering['behandlingstid_s']} s")
    print(f"\nSkrevet til {out_dir / 'findings_with_video.json'}")


if __name__ == "__main__":
    main()
