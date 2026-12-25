"""Lag en TK/RE-vurderingskø fra inspeksjonsrapporter som er koblet til video.

Rapportkodene TK (tilkobling) og RE (retningsendring, bekreftet mot rapportteksten
2026-12-17) gir kandidater med forslag TKx1 eller REx1. --classes TK begrenser til TK.

Hvorfor: fp-tk-re-v1 har for få treningsklare TK-eksempler (3 mot 48 RE per
statusrunden 2026-11-13). Rapportene inneholder hundrevis av TK-registreringer
med meterstand og operatørens eget foto, og training/match_videos.py finner
allerede den videoframen som likner mest på fotoet. Dette skriptet tar de
forankrede TK-funnene videre til en vurderingskø i samme format som
scripts/build_review_queue_manifest.py leser.

Rekkefølge:
    1. parse_reports.py            -> findings.json + rapportfoto
    2. training/match_videos.py    -> findings_with_video.json + video_frames/
    3. dette skriptet              -> report_tk_review_queue.csv + images/
    4. scripts/build_review_queue_manifest.py --csv ... --image-root <out>/images

Datareglene som håndheves her:
    - Rapportkoden er en svak etikett. Ingen rad får fasitbokser. Alle rader har
      final_decision=TKx1 uten bokser, som manifestbyggeren gjør om til
      decision=PENDING med suggestedDecision=TKx1.
    - NEGATIVE er ikke en tillatt beslutning: et bilde rapporten peker på som
      tilkobling blir aldri automatisk negativt. Uklart bilde = EXCLUDE.
    - Funn uten fotoforankring (bare lineært tidsestimat) tas ikke med, fordi
      bildet da kan vise et helt annet sted i røret.
    - OCR-kontroll av meterstanden er obligatorisk (lagt til 17.12.2026).
      Videoframen kommer bare med hvis DVR-overlegget viser rapportens
      posisjon innenfor --ocr-toleranse. Blant kandidatene fra
      match_videos.py velges den beste som består. Viser rapportfotoet selv
      en annen meterstand, er fotoet feilparet med funnet, og funnet tas ikke
      med. Uleselig overlegg gir ingen rad i køen, men går til en egen
      manuell kontrollkø (manual_ocr_check.csv) der en person leser
      meterstanden. Funn som ligger lenger inn enn sitt eget rørstrekk er
      langt (posisjon_utenfor_strekk fra match_videos.py) tas ikke med.
      Bakgrunn: 17.08 viste bare
      4 av 24 lesbare frames meterstanden rapporten oppga, og
      parse_reports.py kan pare funn med feil foto.
    - Eksakte duplikater (SHA-256) mot eksisterende bilder hoppes over.
      Nærduplikater (pHash) flagges for manuell vurdering, aldri automatisk.
    - Adresser skrives aldri i kø-CSV, filnavn eller kontaktark. De erstattes
      med stabile pseudonymer (RPT-0001 ...). Koblingen ligger bare i
      pseudonymfilen, som skal ha endelsen .local og ikke deles.
    - Videoidentitet (ML-009.2): hver rad har video_id og video_sha256 fra
      match_videos.py --video-mapping, og video_link_status (entydig /
      tvetydig / ukjent) med årsaker. Tvetydige koblinger merkes og
      godkjennes aldri automatisk. --krev-videoidentitet nekter å bygge køen
      hvis et funn mangler video_id.
    - Splitt uten videolekkasje: report_group er rapportens eget pseudonym.
      inspection_group er report_group, men rapporter som deler minst én video
      (samme SHA-256) slås sammen til én gruppe (det minste RPT-nummeret).
      Manifestet og appen splitter etter inspection_group, så samme video kan
      da ikke havne i både trening og validering.
    - Ugyldige ML-009-kandidater (--ugyldige-kandidater, registeret fra
      training/ml009_ugyldige_kandidater.py): en videoframe som er byte-lik en
      av de 15 gamle kandidatene, brukes ikke i køen eller i manuell
      OCR-kontroll. Nærduplikater av dem flagges i near_duplicate_of.

Skriptet endrer aldri kilder. Det nekter å skrive til en ikke-tom målmappe.

Bruk (Windows):
    python training\\build_report_tk_candidates.py ^
        --parsed-dir C:\\rorinspektor-training\\reports_parsed ^
        --pseudonym-map C:\\rorinspektor-training\\report_pseudonyms.local.json ^
        --known-images "D:\\Ny mappe\\images" ^
        --out C:\\rorinspektor-training\\report_tk_queue_20261215
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_review_video_frames import phash, sha256  # noqa: E402
from frame_align import imread_unicode, imwrite_unicode  # noqa: E402
from match_videos import normalize  # noqa: E402
from ml009_ugyldige_kandidater import NAER_PREFIKS, UgyldigeKandidaterFeil, les_register  # noqa: E402
from video_identity import splittgrupper, videonokkel  # noqa: E402

CLASS_CODE_RES = {
    "TK": re.compile(r"^TK\d?(?:-|$)"),
    "RE": re.compile(r"^RE\d?(?:-|$)"),
}
DEFAULT_CLASSES = ("TK", "RE")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}
PSEUDONYM_RE = re.compile(r"^RPT-\d{4,}$")
DEFAULT_NEAR_DUPLICATE_BITS = 6
# Godkjenningskrav ML-009 (Casper 17.12.2026): maksimalt avvik ±0,5 m mellom
# OCR-lest meterstand og rapportens posisjon.
OCR_TOLERANSE_M = 0.5

# Datoen i DVR-overlegget. Formater sett i ekte bilder 17.12.2026:
# "10-06-2026", "2026-07-08", "08.06.26". Tosifret år regnes som 20xx, og
# "08.06.26" som dag.måned.år (norsk). Det siste er en antakelse.
_DATO_RE = re.compile(r"(\d{1,4})[-./](\d{1,2})[-./](\d{2,4})")


def normaliser_dato(tekst: str | None) -> str | None:
    """Gjør en overleggsdato om til ÅÅÅÅ-MM-DD, eller None hvis den ikke kan tolkes."""
    if not tekst:
        return None
    m = _DATO_RE.search(tekst)
    if not m:
        return None
    a, b, c = m.groups()
    if len(a) == 4:
        year, month, day = int(a), int(b), int(c)
    elif len(c) in (2, 4) and len(a) <= 2:
        day, month, year = int(a), int(b), int(c)
        if len(c) == 2:
            year += 2000
    else:
        return None
    if not (1 <= month <= 12 and 1 <= day <= 31 and 2000 <= year <= 2100):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"

ALLOWED_DECISIONS = "TKx1 | TKx2 | REx1 | EXCLUDE"
CLASS_RULES = {
    "TK": {
        "prefix": "RTK",
        "suggested": "TKx1",
        "task": "REVIEW_REPORT_TK",
        "box_rule": (
            "Rapporten sier tilkobling her, men det er en svak etikett. Tell selvstendige sidegrener: "
            "1 gren = TKx1, 2 reelle sidegrener = TKx2, hovedløp som endrer retning = REx1. "
            "Tegn én tett boks rundt selve tilkoblingspunktet. Synes ikke tilkoblingen, "
            "eller er bildet uklart: EXCLUDE."
        ),
    },
    "RE": {
        "prefix": "RRE",
        "suggested": "REx1",
        "task": "REVIEW_REPORT_RE",
        "box_rule": (
            "Rapporten sier retningsendring her, men det er en svak etikett. Hovedløpet som fortsetter "
            "gjennom en synlig retningsendring = REx1, med én boks rundt bare den lokale overgangen. "
            "Er det i stedet en selvstendig sidegren: TKx1 (to reelle sidegrener: TKx2). "
            "Synes ikke overgangen, eller er bildet uklart: EXCLUDE."
        ),
    },
}

QUEUE_FIELDS = [
    "review_id", "inspection_group", "report_group", "observation_bundle", "source_image", "source_path",
    "report_class", "report_segment", "report_code", "report_position_m", "report_text", "report_clock",
    "report_finding_index", "video_id", "video_sha256", "video_link_status", "video_link_notes",
    "video_time_s", "video_est_time_s", "match_score", "video_candidate_rank",
    "ocr_video_position_m", "ocr_report_photo_position_m", "ocr_date_check", "position_neighbours", "reference_photo",
    "near_duplicate_of", "near_duplicate_bits",
    "source_boxes", "review_task", "allowed_final_decisions", "box_rule",
    "final_decision", "final_boxes_yolo", "box_action", "review_confidence", "reviewer_note",
]

SKIPPED_FIELDS = [
    "report_class", "inspection_group", "report_code", "report_position_m", "reason", "match_score", "has_report_photo",
    "ocr_video_positions_m", "ocr_report_photo_position_m",
    "report_group", "report_finding_index", "video_link_status", "video_link_notes",
]


MANUAL_FIELDS = [
    "review_id", "inspection_group", "report_segment", "report_class", "report_code", "report_position_m",
    "report_text", "candidate_images", "candidate_scores", "ocr_video_positions_m",
    "ocr_report_photo_position_m", "reference_photo", "reason",
    "manual_position_m", "chosen_candidate", "reviewer_note",
    "report_group", "report_finding_index", "candidate_video_ids", "video_link_status", "video_link_notes",
]


class CandidateBuildError(ValueError):
    """Inndata kan ikke brukes uten å gjette."""


def report_class(code: str) -> str | None:
    """TK eller RE for en rapportkode, ellers None."""
    value = (code or "").strip().upper()
    for name, pattern in CLASS_CODE_RES.items():
        if pattern.match(value):
            return name
    return None


def is_tk_code(code: str) -> bool:
    return report_class(code) == "TK"


def hamming_hex(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def image_phash(path: Path) -> str | None:
    image = imread_unicode(path)
    if image is None:
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    return phash(gray)


def load_pseudonyms(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    mapping = data.get("address_key_to_pseudonym") if isinstance(data, dict) else None
    if not isinstance(mapping, dict):
        raise CandidateBuildError(f"Pseudonymfilen har ukjent format: {path}")
    seen: set[str] = set()
    for key, value in mapping.items():
        if not PSEUDONYM_RE.match(str(value)) or value in seen:
            raise CandidateBuildError(f"Ugyldig eller dobbelt pseudonym for {key!r} i {path}")
        seen.add(value)
    return dict(mapping)


def assign_pseudonym(mapping: dict[str, str], address: str) -> str:
    key = normalize(address)
    if not key:
        raise CandidateBuildError("Et funn har tom eller uleselig adresse; kan ikke gruppere det trygt")
    if key not in mapping:
        used = [int(value.split("-")[1]) for value in mapping.values()]
        mapping[key] = f"RPT-{(max(used) + 1) if used else 1:04d}"
    return mapping[key]


def save_pseudonyms(path: Path, mapping: dict[str, str]) -> None:
    payload = {
        "warning": "Lokal kobling mellom adresse og pseudonym. Ikke del, ikke commit.",
        "address_key_to_pseudonym": dict(sorted(mapping.items(), key=lambda item: item[1])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def index_known_images(dirs: list[Path]) -> tuple[set[str], list[tuple[str, str]]]:
    """SHA-256-sett og (pHash, relativ id) for eksisterende bilder."""
    shas: set[str] = set()
    hashes: list[tuple[str, str]] = []
    for root in dirs:
        if not root.is_dir():
            raise CandidateBuildError(f"--known-images finnes ikke: {root}")
        for index, path in enumerate(sorted(p for p in root.rglob("*") if p.suffix.lower() in IMAGE_EXTS)):
            shas.add(sha256(path))
            value = image_phash(path)
            if value is not None:
                hashes.append((value, f"{root.name}/{path.relative_to(root).as_posix()}"))
            if index and index % 2000 == 0:
                print(f"  indeksert {index} kjente bilder i {root}")
    return shas, hashes


def nearest(value: str, hashes: list[tuple[str, str]]) -> tuple[int, str] | None:
    best: tuple[int, str] | None = None
    for other, name in hashes:
        bits = hamming_hex(value, other)
        if best is None or bits < best[0]:
            best = (bits, name)
    return best


def format_clock(finding: dict) -> str:
    start, end = finding.get("klokke_fra"), finding.get("klokke_til")
    if start is None:
        return ""
    return f"{start}-{end}" if end is not None else str(start)


def render_contact_sheets(rows: list[dict[str, str]], out_dir: Path, per_sheet: int = 12) -> int:
    """Rapportfoto til venstre, videoframe til høyre, review-ID over. Ingen adresse."""
    sheet_dir = out_dir / "contact_sheets"
    sheet_dir.mkdir()
    cell_w, cell_h, label_h = 320, 240, 28
    written = 0
    for start in range(0, len(rows), per_sheet):
        chunk = rows[start:start + per_sheet]
        tiles = []
        for row in chunk:
            pair = []
            for rel in (row["reference_photo"], f"images/{row['source_image']}"):
                image = imread_unicode(out_dir / rel) if rel else None
                if image is None:
                    image = np.zeros((cell_h, cell_w, 3), dtype=np.uint8)
                pair.append(cv2.resize(image, (cell_w, cell_h), interpolation=cv2.INTER_AREA))
            label = np.full((label_h, cell_w * 2, 3), 255, dtype=np.uint8)
            text = f"{row['review_id']}  {row['report_code']}  {row['report_position_m']} m  score {row['match_score']}"
            if row["near_duplicate_of"]:
                text += "  NÆR-DUPLIKAT?"
            if row.get("video_link_status") == "tvetydig":
                text += "  VIDEO?"
            if row.get("position_neighbours"):
                text += "  NABO?"
            cv2.putText(label, text.encode("ascii", "replace").decode(), (6, 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
            tiles.append(np.vstack([label, np.hstack(pair)]))
        columns = 2
        while len(tiles) % columns:
            tiles.append(np.full_like(tiles[0], 255))
        grid = np.vstack([np.hstack(tiles[i:i + columns]) for i in range(0, len(tiles), columns)])
        written += 1
        if not imwrite_unicode(sheet_dir / f"sheet_{written:03d}.jpg", grid, quality=88):
            raise CandidateBuildError(f"Klarte ikke skrive kontaktark {written}")
    return written


def _fmt_m(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


DATE_CHECK_STATUSES = ("sammenlignet", "mangler_rapportfoto", "mangler_videoframe", "av")


def _date_check_status(enabled: bool, photo_date: str | None, video_date: str | None) -> str:
    """Om datoen faktisk ble sammenlignet for en rad i køen, og ellers hvorfor ikke.

    mangler_rapportfoto dekker både manglende rapportfoto og uleselig dato i det.
    """
    if not enabled:
        return "av"
    if not photo_date:
        return "mangler_rapportfoto"
    if not video_date:
        return "mangler_videoframe"
    return "sammenlignet"


def _video_candidates(finding: dict) -> list[dict]:
    """Kandidatframes fra match_videos.py, beste score først.

    Eldre findings-filer har bare `video_frame`; da er den eneste kandidat.
    """
    candidates = finding.get("video_frame_kandidater") or []
    if not candidates and finding.get("video_frame"):
        candidates = [{"video_frame": finding["video_frame"], "score": finding.get("match_score"),
                       "time_s": finding.get("video_frame_time_s"), "video_id": finding.get("video_id"),
                       "video_sha256": finding.get("video_sha256")}]
    return sorted(candidates, key=lambda c: -(c.get("score") if c.get("score") is not None else -2.0))


def _video_key(candidate: dict) -> str | None:
    """SHA-256 når den finnes, ellers VideoID. None uten videoidentitet.

    VideoID er 1:1 med SHA-256 bare via koblingstabellen. splittgrupper() nekter
    derfor at noen kandidater har SHA-256 og andre bare VideoID."""
    value = candidate.get("video_sha256") or candidate.get("video_id")
    return videonokkel(str(value)) if value else None


def _link_status(finding: dict) -> tuple[str, str]:
    status = str(finding.get("video_kobling_status") or "ukjent")
    return status, ";".join(str(m) for m in finding.get("video_kobling_merknader") or [])


def build(parsed_dir: Path, out_dir: Path, pseudonym_map: Path, known_dirs: list[Path],
          min_score: float | None, near_bits: int, contact_sheets: bool = True,
          classes: tuple[str, ...] = DEFAULT_CLASSES, *,
          ocr_reader: Callable[[Path], float | None] | None = None,
          ocr_tolerance_m: float = OCR_TOLERANSE_M,
          date_reader: Callable[[Path], str | None] | None = None,
          require_video_identity: bool = False,
          invalid_register: Path | None = None) -> dict:
    """Bygg køen. `ocr_reader(sti) -> meterstand | None` er påkrevd: den leser
    DVR-overlegget, og uten den finnes ingen kontroll av at bildet viser
    riktig sted i røret.

    `date_reader(sti) -> datotekst | None` er valgfri. Når både rapportfotoet
    og en videoframe har lesbar dato og datoene er ulike, er videoen fra en
    annen inspeksjon, og kandidaten avvises uansett meterstand. Uleselig dato
    avgjør ingenting; da gjelder bare meterstanden.

    `require_video_identity=True` nekter å bygge køen når et kandidatfunn
    med videoframe mangler video_id (match_videos.py uten --video-mapping).

    `invalid_register` er registeret fra ml009_ugyldige_kandidater.py. En
    videoframe som er byte-lik (SHA-256) en ugyldig kandidat, brukes ikke,
    verken i køen eller i manuell OCR-kontroll. Finnes ingen annen kandidat,
    utelates funnet med årsak hoppet_over_ugyldig_ml009_kandidat. Nærduplikater
    av de ugyldige bildene flagges i near_duplicate_of. Arkivet må stemme med
    registeret, ellers bygges ingen kø."""
    if ocr_reader is None:
        raise CandidateBuildError("OCR-kontroll av meterstanden er påkrevd; ocr_reader mangler")
    if not 0 < ocr_tolerance_m <= 2.0:
        raise CandidateBuildError("ocr_tolerance_m må være mellom 0 og 2 meter")
    ocr_cache: dict[Path, float | None] = {}

    def read_meter(path: Path) -> float | None:
        if path not in ocr_cache:
            value = ocr_reader(path)
            ocr_cache[path] = None if value is None else float(value)
        return ocr_cache[path]

    date_cache: dict[Path, str | None] = {}

    def read_date(path: Path) -> str | None:
        if date_reader is None:
            return None
        if path not in date_cache:
            date_cache[path] = normaliser_dato(date_reader(path))
        return date_cache[path]

    segment_ids: dict[tuple[str, str], str] = {}

    def segment_label(group: str, finding: dict) -> str:
        """Stabil, adressefri etikett for rørstrekket (S1, S2 ...) innen gruppen."""
        name = finding.get("strekk_overskrift")
        if not name:
            return ""
        key = (group, str(name))
        if key not in segment_ids:
            segment_ids[key] = f"S{sum(1 for g, _n in segment_ids if g == group) + 1}"
        return segment_ids[key]

    unknown = set(classes) - set(CLASS_RULES)
    if not classes or unknown:
        raise CandidateBuildError(f"Ukjente klasser: {sorted(unknown)}; tillatt er {sorted(CLASS_RULES)}")
    parsed_dir, out_dir = parsed_dir.resolve(), out_dir.resolve()
    findings_path = parsed_dir / "findings_with_video.json"
    if not findings_path.is_file():
        raise CandidateBuildError(f"Finner ikke {findings_path}. Kjør training/match_videos.py først.")
    if not pseudonym_map.name.endswith(".local.json"):
        raise CandidateBuildError("--pseudonym-map må slutte på .local.json slik at den er gitignorert")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise CandidateBuildError(f"Nekter å overskrive ikke-tom målmappe: {out_dir}")
    if pseudonym_map.resolve().is_relative_to(out_dir):
        raise CandidateBuildError("Pseudonymfilen kan ikke ligge i målmappen; målmappen kan bli delt")

    findings = json.loads(findings_path.read_text(encoding="utf-8"))
    if not isinstance(findings, list):
        raise CandidateBuildError("findings_with_video.json skal være en liste")
    if require_video_identity:
        missing = sum(1 for f in findings
                      if report_class(str(f.get("kode", ""))) in classes and f.get("video_frame")
                      and any(not c.get("video_id") for c in _video_candidates(f)))
        if missing:
            raise CandidateBuildError(
                f"{missing} TK/RE-funn med videoframe mangler video_id. Kjør training/match_videos.py med "
                "--video-mapping, eller bygg uten --krev-videoidentitet.")

    invalid = None
    if invalid_register is not None:
        try:
            invalid = les_register(invalid_register, kontroller_arkiv=True)
        except UgyldigeKandidaterFeil as exc:
            raise CandidateBuildError(f"--ugyldige-kandidater: {exc}") from exc
    invalid_shas: dict[str, str] = dict(invalid.bilde_sha) if invalid else {}
    invalid_hashes: list[tuple[str, str]] = list(invalid.phasher) if invalid else []

    def is_invalid(path: Path) -> bool:
        return bool(invalid_shas) and sha256(path).upper() in invalid_shas

    mapping = load_pseudonyms(pseudonym_map)
    known_shas, known_hashes = index_known_images(known_dirs)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "images").mkdir()
    (out_dir / "reference").mkdir()
    manual_dir = out_dir / "manual_ocr_check"
    manual_rows: list[dict[str, str]] = []

    stats: Counter = Counter()
    rows: list[dict[str, str]] = []
    queue_shas: set[str] = set()
    queue_hashes: list[tuple[str, str]] = []
    per_group: Counter = Counter()

    tk_findings = [f for f in findings if report_class(str(f.get("kode", ""))) in classes]
    stats["funn_totalt"] = len(findings)
    class_totals = Counter(report_class(str(f.get("kode", ""))) for f in tk_findings)
    for name in classes:
        stats[f"{name.lower()}_funn"] = class_totals[name]
    class_ids: Counter = Counter()
    tk_findings.sort(key=lambda f: (normalize(str(f.get("address", ""))), float(f.get("posisjon_m") or 0)))
    finding_index = {id(f): i for i, f in enumerate(findings)}

    # Forhåndspass i samme rekkefølge som før, så RPT-numrene blir de samme.
    # Rapporter som deler en video (samme SHA-256) slås sammen til én
    # splittgruppe, slik at samme video ikke kan havne i to splitter.
    report_group_of: dict[int, str] = {}
    pairs: list[tuple[str, str | None]] = []
    for finding in tk_findings:
        rpt = assign_pseudonym(mapping, str(finding.get("address", "")))
        report_group_of[id(finding)] = rpt
        keys = {k for c in _video_candidates(finding) if (k := _video_key(c))}
        if finding.get("video_sha256") or finding.get("video_id"):
            keys.add(_video_key(finding))
        if keys:
            pairs.extend((rpt, k) for k in sorted(keys))
        else:
            pairs.append((rpt, None))
    split_group_of = splittgrupper(pairs)
    groups_per_video: dict[str, set[str]] = {}
    for rpt, key in pairs:
        if key:
            groups_per_video.setdefault(key, set()).add(rpt)

    def group_of(finding: dict) -> str:
        return split_group_of[report_group_of[id(finding)]]

    def neighbours(finding: dict, meter: float) -> list[int]:
        """Andre TK/RE-funn i samme rapport og strekk som meterstanden også passer til.

        OCR-kontrollen kan ikke skille disse. Kjenner ett av funnene ikke strekket
        sitt, regnes de som mulige naboer. Alle klassene i CLASS_RULES er med, også
        når køen bare bygges for én av dem."""
        segment = finding.get("strekk_overskrift")
        address = normalize(str(finding.get("address", "")))
        return sorted(
            finding_index[id(other)] for other in findings
            if other is not finding
            and report_class(str(other.get("kode", ""))) in CLASS_RULES
            and normalize(str(other.get("address", ""))) == address
            and (not segment or not other.get("strekk_overskrift") or other["strekk_overskrift"] == segment)
            and abs(float(other.get("posisjon_m") or 0) - meter) <= ocr_tolerance_m)

    skipped: list[dict[str, str]] = []

    def skip(finding: dict, reason: str, ocr_video: list[float | None] | None = None,
             ocr_photo: float | None = None) -> None:
        stats[reason] += 1
        score_value = finding.get("match_score")
        status, notes = _link_status(finding)
        skipped.append({
            "report_group": report_group_of[id(finding)],
            "report_finding_index": str(finding_index[id(finding)]),
            "video_link_status": status,
            "video_link_notes": notes,
            "ocr_video_positions_m": ";".join("uleselig" if v is None else f"{v:.2f}" for v in (ocr_video or [])),
            "ocr_report_photo_position_m": _fmt_m(ocr_photo),
            "report_class": report_class(str(finding.get("kode", ""))) or "",
            "inspection_group": group_of(finding),
            "report_code": str(finding.get("kode", "")),
            "report_position_m": f"{float(finding.get('posisjon_m') or 0):.2f}",
            "reason": reason,
            "match_score": "" if score_value is None else f"{float(score_value):.4f}",
            "has_report_photo": "ja" if finding.get("image") else "nei",
        })

    for finding in tk_findings:
        frame_rel = finding.get("video_frame")
        score = finding.get("match_score")
        if not frame_rel:
            # match_videos.py setter match_score også når den forkaster et svakt treff.
            skip(finding, "hoppet_over_lav_score_i_match_videos" if score is not None
                 else "hoppet_over_ingen_videoframe")
            continue
        if score is None:
            skip(finding, "hoppet_over_uten_fotoforankring")
            continue
        if finding.get("posisjon_utenfor_strekk"):
            skip(finding, "hoppet_over_posisjon_utenfor_eget_strekk")
            continue

        position = float(finding.get("posisjon_m") or 0)
        photo_rel = finding.get("image")
        photo_ocr = None
        photo_date = None
        if photo_rel and (parsed_dir / photo_rel).is_file():
            photo_ocr = read_meter(parsed_dir / photo_rel)
            photo_date = read_date(parsed_dir / photo_rel)
            if photo_ocr is not None and abs(photo_ocr - position) > ocr_tolerance_m:
                # Fotoet hører til et annet funn. Da var forankringen rettet mot
                # feil sted, uansett hva videoframen viser.
                skip(finding, "hoppet_over_rapportfoto_viser_annen_meterstand", ocr_photo=photo_ocr)
                continue

        chosen, chosen_rank, ocr_values, missing_on_disk, invalid_seen = None, 0, [], 0, 0
        chosen_date: str | None = None
        date_rejected: list[float | None] = []
        ocr_candidates: list[dict] = []  # samme rekkefølge og lengde som ocr_values
        for rank, candidate in enumerate(_video_candidates(finding), 1):
            candidate_path = parsed_dir / str(candidate.get("video_frame") or "")
            if not candidate.get("video_frame") or not candidate_path.is_file():
                missing_on_disk += 1
                continue
            if is_invalid(candidate_path):
                # Samme bilde som en ugyldig ML-009-kandidat: brukes aldri igjen.
                invalid_seen += 1
                stats["ugyldig_ml009_kandidatbilde_blokkert"] += 1
                continue
            value = read_meter(candidate_path)
            video_date = read_date(candidate_path)
            if photo_date and video_date and video_date != photo_date:
                # Annen inspeksjon (eller annet strekk filmet en annen dag).
                date_rejected.append(value)
                continue
            ocr_values.append(value)
            ocr_candidates.append(candidate)
            if value is not None and abs(value - position) <= ocr_tolerance_m:
                chosen, chosen_rank, chosen_date = candidate, rank, video_date
                break
        if chosen is None:
            if date_rejected and not ocr_values:
                skip(finding, "hoppet_over_annen_inspeksjonsdato", date_rejected, photo_ocr)
            elif not ocr_values and invalid_seen:
                skip(finding, "hoppet_over_ugyldig_ml009_kandidat", ocr_values, photo_ocr)
            elif not ocr_values and missing_on_disk:
                skip(finding, "hoppet_over_videoframe_mangler_paa_disk", ocr_values, photo_ocr)
            elif None in ocr_values:
                # Minst én kandidat kunne ikke leses. Den kan være riktig, så
                # funnet går til manuell kontroll i stedet for å forsvinne.
                stats["til_manuell_ocr_kontroll"] += 1
                group = group_of(finding)
                review_id = f"MOCR-{len(manual_rows) + 1:04d}"
                manual_dir.mkdir(exist_ok=True)
                images = []
                for rank, candidate in enumerate(ocr_candidates, 1):
                    src = parsed_dir / str(candidate["video_frame"])
                    name = f"{group}__{review_id}_k{rank}{src.suffix.lower() or '.jpg'}"
                    shutil.copy2(src, manual_dir / name)
                    images.append(name)
                reference = ""
                if photo_rel and (parsed_dir / photo_rel).is_file():
                    reference = f"{group}__{review_id}_rapportfoto{Path(photo_rel).suffix.lower() or '.jpg'}"
                    shutil.copy2(parsed_dir / photo_rel, manual_dir / reference)
                status, notes = _link_status(finding)
                manual_rows.append({
                    "report_group": report_group_of[id(finding)],
                    "report_finding_index": str(finding_index[id(finding)]),
                    "candidate_video_ids": ";".join(str(c.get("video_id") or "") for c in ocr_candidates),
                    "video_link_status": status,
                    "video_link_notes": notes,
                    "review_id": review_id,
                    "inspection_group": group,
                    "report_segment": segment_label(report_group_of[id(finding)], finding),
                    "report_class": report_class(str(finding.get("kode", ""))) or "",
                    "report_code": str(finding.get("kode", "")),
                    "report_position_m": f"{position:.2f}",
                    "report_text": str(finding.get("observasjon", "")),
                    "candidate_images": ";".join(images),
                    "candidate_scores": ";".join(
                        "" if c.get("score") is None else f"{float(c['score']):.4f}" for c in ocr_candidates),
                    "ocr_video_positions_m": ";".join("uleselig" if v is None else f"{v:.2f}" for v in ocr_values),
                    "ocr_report_photo_position_m": _fmt_m(photo_ocr),
                    "reference_photo": reference,
                    "reason": "OCR kunne ikke lese meterstanden i minst én kandidat",
                    "manual_position_m": "",
                    "chosen_candidate": "",
                    "reviewer_note": "",
                })
            else:
                skip(finding, "hoppet_over_ocr_meterstand_avviker", ocr_values, photo_ocr)
            continue
        score = chosen.get("score")
        if score is None:
            skip(finding, "hoppet_over_uten_fotoforankring", ocr_values, photo_ocr)
            continue
        if min_score is not None and float(score) < min_score:
            skip(finding, "hoppet_over_under_min_score", ocr_values, photo_ocr)
            continue
        frame_path = parsed_dir / str(chosen["video_frame"])
        if chosen_rank > 1:
            stats["ocr_valgte_annen_kandidat_enn_beste_score"] += 1

        frame_sha = sha256(frame_path)
        if frame_sha in known_shas:
            skip(finding, "hoppet_over_eksakt_duplikat_kjent")
            continue
        if frame_sha in queue_shas:
            skip(finding, "hoppet_over_eksakt_duplikat_i_koen")
            continue
        frame_hash = image_phash(frame_path)
        if frame_hash is None:
            skip(finding, "hoppet_over_uleselig_bilde")
            continue

        group = group_of(finding)
        per_group[group] += 1
        cls = report_class(str(finding.get("kode", ""))) or ""
        rule = CLASS_RULES[cls]
        class_ids[cls] += 1
        review_id = f"{rule['prefix']}-{class_ids[cls]:04d}"
        image_name = f"{group}__{review_id}{frame_path.suffix.lower() or '.jpg'}"
        shutil.copy2(frame_path, out_dir / "images" / image_name)

        reference_rel = ""
        if photo_rel and (parsed_dir / photo_rel).is_file():
            reference_rel = f"reference/{group}__{review_id}_rapportfoto{Path(photo_rel).suffix.lower() or '.jpg'}"
            shutil.copy2(parsed_dir / photo_rel, out_dir / reference_rel)

        near = nearest(frame_hash, known_hashes + invalid_hashes + queue_hashes)
        near_name, near_value = "", ""
        if near is not None and near[0] <= near_bits:
            near_name, near_value = near[1], str(near[0])
            stats["flagget_naer_duplikat"] += 1
            if near_name.startswith(NAER_PREFIKS):
                stats["flagget_naer_ugyldig_ml009_kandidat"] += 1

        queue_shas.add(frame_sha)
        queue_hashes.append((frame_hash, f"queue/{review_id}"))
        status, notes = _link_status(finding)
        if status == "tvetydig":
            stats["i_koen_med_tvetydig_videokobling"] += 1
        date_check = _date_check_status(date_reader is not None, photo_date, chosen_date)
        stats[f"i_koen_dato_{date_check}"] += 1
        near_findings = neighbours(finding, float(ocr_values[-1]))
        if near_findings:
            stats["i_koen_med_nabofunn_innenfor_toleransen"] += 1
        rpt = report_group_of[id(finding)]
        segment = segment_label(rpt, finding)
        rows.append({
            "review_id": review_id,
            "inspection_group": group,
            "report_group": rpt,
            "report_finding_index": str(finding_index[id(finding)]),
            "video_id": str(chosen.get("video_id") or finding.get("video_id") or ""),
            "video_sha256": str(chosen.get("video_sha256") or finding.get("video_sha256") or ""),
            "video_link_status": status,
            "video_link_notes": notes,
            # Med strekk i nøkkelen blir to funn på samme meter i ulike strekk
            # ikke slått sammen til én observasjon.
            # Bunten følger rapporten (report_group), ikke splittgruppen: to
            # rapporter som deler video er fortsatt ulike observasjoner.
            "observation_bundle": (f"{rpt}::{segment}::{position:.2f}m" if segment else f"{rpt}::{position:.2f}m"),
            "report_segment": segment,
            "source_image": image_name,
            "source_path": str(out_dir / "images" / image_name),
            "report_class": cls,
            "report_code": str(finding.get("kode", "")),
            "report_position_m": f"{position:.2f}",
            "report_text": str(finding.get("observasjon", "")),
            "report_clock": format_clock(finding),
            "video_time_s": "" if chosen.get("time_s") is None else str(chosen["time_s"]),
            "video_est_time_s": str(finding.get("video_frame_est_time_s") or ""),
            "match_score": f"{float(score):.4f}",
            "video_candidate_rank": str(chosen_rank),
            "ocr_video_position_m": _fmt_m(ocr_values[-1]),
            "ocr_report_photo_position_m": _fmt_m(photo_ocr),
            "ocr_date_check": date_check,
            "position_neighbours": ";".join(str(i) for i in near_findings),
            "reference_photo": reference_rel,
            "near_duplicate_of": near_name,
            "near_duplicate_bits": near_value,
            "source_boxes": "",
            "review_task": rule["task"],
            "allowed_final_decisions": ALLOWED_DECISIONS,
            "box_rule": rule["box_rule"],
            "final_decision": rule["suggested"],
            "final_boxes_yolo": "",
            "box_action": "",
            "review_confidence": "",
            "reviewer_note": "",
        })
        stats["i_koen"] += 1

    with (out_dir / "report_tk_review_queue.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=QUEUE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    with (out_dir / "skipped_tk_findings.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SKIPPED_FIELDS)
        writer.writeheader()
        writer.writerows(skipped)
    with (out_dir / "manual_ocr_check.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANUAL_FIELDS)
        writer.writeheader()
        writer.writerows(manual_rows)
    if len(rows) + len(skipped) + len(manual_rows) != len(tk_findings):
        raise CandidateBuildError(
            f"Avstemming feilet: {len(rows)} i køen + {len(skipped)} utelatt + {len(manual_rows)} til manuell "
            f"OCR-kontroll != {len(tk_findings)} kandidatfunn")

    sheets = render_contact_sheets(rows, out_dir) if (contact_sheets and rows) else 0
    save_pseudonyms(pseudonym_map, mapping)

    summary = {
        "taxonomy": "fp-tk-re-v1",
        "queue_type": "report_tk_candidates",
        "counts": dict(sorted(stats.items())),
        "reconciliation": {
            "candidate_findings": len(tk_findings), "in_queue": len(rows), "skipped": len(skipped),
            "manual_ocr_check": len(manual_rows),
            "ok": len(rows) + len(skipped) + len(manual_rows) == len(tk_findings),
            "per_class": {
                name: {
                    "findings": class_totals[name],
                    "in_queue": sum(r["report_class"] == name for r in rows),
                    "skipped": sum(r["report_class"] == name for r in skipped),
                    "manual_ocr_check": sum(r["report_class"] == name for r in manual_rows),
                }
                for name in classes
            },
        },
        "classes": list(classes),
        "report_code_counts": dict(sorted(Counter(str(f.get("kode", "")) for f in findings).items(),
                                          key=lambda item: (-item[1], item[0]))),
        "report_code_counts_note": (
            "Alle rapportkoder i findings_with_video.json. Bare kodene for klassene i 'classes' tas med i køen; "
            "de andre (f.eks. FS, RB) hører til senere taksonomier og vises bare her."
        ),
        "inspection_groups": len(per_group),
        "video_identity": {
            "required": require_video_identity,
            "rows_with_video_id": sum(1 for r in rows if r["video_id"]),
            "rows_without_video_id": sum(1 for r in rows if not r["video_id"]),
            "unique_videos_in_queue": len({r["video_sha256"] or r["video_id"] for r in rows if r["video_id"]}),
            "video_link_status_in_queue": dict(sorted(Counter(r["video_link_status"] for r in rows).items())),
            "note": ("Tvetydige videokoblinger er merket i video_link_status og godkjennes ikke automatisk. "
                     "Kontroller at bildet hører til rapportens rørstrekk før en tvetydig rad brukes."),
        },
        "split_safety": {
            "report_groups": len(set(report_group_of.values())),
            "split_groups": len(set(split_group_of.values())),
            "report_groups_merged_due_to_shared_video": sum(
                1 for g, root in split_group_of.items() if g != root),
            "videos_shared_across_report_groups": sum(1 for gs in groups_per_video.values() if len(gs) > 1),
            "note": ("inspection_group er splittgruppen: rapporter som deler en video (SHA-256) har samme "
                     "inspection_group. report_group er rapportens eget pseudonym."),
        },
        "max_candidates_per_group": max(per_group.values()) if per_group else 0,
        "known_images_indexed": len(known_shas),
        "ml009_invalid_candidates": {
            "register_given": invalid is not None,
            "register_sha256": invalid.register_sha256 if invalid else None,
            "items_in_register": invalid.antall if invalid else 0,
            "archive_verified": invalid is not None,
            "candidate_frames_blocked": stats.get("ugyldig_ml009_kandidatbilde_blokkert", 0),
            "findings_skipped": stats.get("hoppet_over_ugyldig_ml009_kandidat", 0),
            "near_duplicates_flagged": stats.get("flagget_naer_ugyldig_ml009_kandidat", 0),
            "note": ("Videoframer som er byte-like en ugyldig ML-009-kandidat, er ikke brukt i køen eller i "
                     "manuell OCR-kontroll. Nærduplikater er flagget i near_duplicate_of (ugyldig_ml009/...)."),
        },
        "min_score": min_score,
        "ocr_gate": {
            "required": True,
            "tolerance_m": ocr_tolerance_m,
            "rows_with_position_neighbours": stats.get("i_koen_med_nabofunn_innenfor_toleransen", 0),
            "date_check": date_reader is not None,
            # Datoen sammenlignes bare når den kan leses i både rapportfotoet og
            # videoframen. Tellingen viser hvor mange rader i køen det gjelder.
            "date_compared_in_queue": {
                key: sum(1 for r in rows if r["ocr_date_check"] == key) for key in DATE_CHECK_STATUSES
            },
            "note": ("En rad kommer bare med når DVR-overlegget i videoframen viser rapportens posisjon "
                     "innenfor toleransen, og rapportfotoet ikke viser en annen meterstand. "
                     "Med datokontroll avvises også videoframer der overleggsdatoen er en annen "
                     "enn i rapportfotoet."),
        },
        "near_duplicate_max_bits": near_bits,
        "contact_sheets": sheets,
        "important_note": (
            "Dette er en vurderingskø, ikke treningsdata. Alle rader er forslag (TKx1/REx1) uten bokser. "
            "Ingen rad er positiv før en person har bekreftet den og tegnet boksen."
        ),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "README.md").write_text(
        "# TK/RE-kandidater fra inspeksjonsrapporter\n\n"
        "Hver rad er en videoframe som training/match_videos.py har forankret mot operatørens rapportfoto "
        "for en TK- eller RE-registrering (report_class). Rapportkoden er en svak etikett, og forslaget "
        "kan endres til en annen klasse.\n\n"
        "Meterstanden i videoframen er lest med OCR og stemmer med rapportens posisjon "
        "(ocr_video_position_m mot report_position_m). Kontroller likevel overlegget i bildet: OCR kan "
        "lese feil, og samme meterstand kan finnes i flere rørstrekk i samme rapport.\n\n"
        "- Synlig én selvstendig sidegren: TKx1, tett boks rundt tilkoblingspunktet.\n"
        "- To reelle sidegrener: TKx2.\n"
        "- Hovedløpet endrer retning (to åpninger av samme løp): REx1.\n"
        "- Tilkoblingen synes ikke, eller bildet er uklart: EXCLUDE. Aldri NEGATIVE fra denne køen.\n"
        "- Rader med position_neighbours (NABO? på kontaktarket): meterstanden passer også til et annet TK/RE-funn "
        "i rapporten. Tallene er report_finding_index. Kontroller hvilken tilkobling bildet viser.\n"
        "- Rader med near_duplicate_of må sjekkes mot det nevnte bildet før de brukes.\n\n"
        "Kontaktarkene viser rapportfoto til venstre og videoframe til høyre.\n\n"
        "video_id og video_sha256 identifiserer videoen uten adresse. video_link_status = tvetydig betyr at "
        "rapporten kunne kobles til flere videoer eller at videoen hører til flere rapporter eller inspeksjoner "
        "(årsak i video_link_notes). Slike rader godkjennes aldri automatisk: kontroller at bildet viser "
        "rapportens rørstrekk. inspection_group er splittgruppen (rapporter som deler en video er slått "
        "sammen); report_group er rapportens eget pseudonym.\n\n"
        "skipped_tk_findings.csv viser hvert TK/RE-funn som ikke kom med, med årsak. "
        "summary.json avstemmer at kø + utelatte = alle TK/RE-funn, per klasse, og teller alle rapportkoder.\n\n"
        "Neste steg: scripts/build_review_queue_manifest.py --csv report_tk_review_queue.csv "
        "--image-root images --queue-version <navn> --output <manifest.json>\n",
        encoding="utf-8",
    )
    return summary


def _tesseract_readers() -> tuple[Callable[[Path], float | None], Callable[[Path], str | None]]:
    """Ekte OCR-lesere for DVR-overlegget (overlegg.les_overlegg): meterstand og dato.

    Begge deler samme OCR-resultat per bilde, så hvert bilde leses én gang.
    Tesseract sjekkes ved første bilde, etter at argumentene og målmappen er
    validert. Mangler tesseract, stopper kjøringen med en tydelig melding i
    stedet for at alle bilder ser uleselige ut og køen blir tom uten forklaring.
    """
    state: dict[str, Callable[[Path], object]] = {}
    cache: dict[Path, object] = {}

    def overlay(path: Path):
        if "les" not in state:
            try:
                from overlegg import les_overlegg, sjekk_tesseract
            except ImportError as exc:
                raise SystemExit(f"FEIL: OCR er påkrevd, men {exc.name} mangler. Kjør: pip install pytesseract") from exc
            print(f"tesseract {sjekk_tesseract()} funnet.", file=sys.stderr)
            state["les"] = les_overlegg
        if path not in cache:
            cache[path] = state["les"](path)
        return cache[path]

    return (lambda path: overlay(path).posisjon_m), (lambda path: overlay(path).dato)


def _tesseract_reader() -> Callable[[Path], float | None]:
    """Bare meterstand (beholdt for eldre kall)."""
    return _tesseract_readers()[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parsed-dir", type=Path, required=True,
                        help="Mappen med findings_with_video.json fra training/match_videos.py")
    parser.add_argument("--out", type=Path, required=True, help="Ny, tom målmappe")
    parser.add_argument("--pseudonym-map", type=Path, required=True,
                        help="Lokal fil *.local.json med adresse -> RPT-nummer. Opprettes om den mangler, gjenbrukes ellers.")
    parser.add_argument("--known-images", type=Path, action="append", default=[],
                        help="Mappe med eksisterende datasettbilder for duplikatkontroll. Kan gjentas.")
    parser.add_argument("--min-score", type=float, default=None,
                        help="Ekstra nedre grense for match_score. Standard: bruk terskelen fra match_videos.py.")
    parser.add_argument("--near-duplicate-bits", type=int, default=DEFAULT_NEAR_DUPLICATE_BITS,
                        help="pHash-avstand (bits av 63) som flagges som mulig nærduplikat.")
    parser.add_argument("--classes", default=",".join(DEFAULT_CLASSES),
                        help="Kommaseparerte klasser fra rapportkodene: TK, RE eller TK,RE (standard).")
    parser.add_argument("--ocr-toleranse", type=float, default=OCR_TOLERANSE_M,
                        help="Største avvik i meter mellom OCR-lest meterstand og rapportens posisjon.")
    parser.add_argument("--uten-datokontroll", action="store_true",
                        help="Slå av kontrollen av at overleggsdatoen i video og rapportfoto er lik.")
    parser.add_argument("--krev-videoidentitet", action="store_true",
                        help="Nekt å bygge køen hvis et TK/RE-funn med videoframe mangler video_id "
                             "(krever match_videos.py --video-mapping). Bruk dette for ML-009.2.")
    parser.add_argument("--ugyldige-kandidater", type=Path, default=None,
                        help="Registeret fra ml009_ugyldige_kandidater.py; de bildene brukes aldri igjen.")
    parser.add_argument("--no-contact-sheets", action="store_true")
    args = parser.parse_args(argv)
    if not 0 <= args.near_duplicate_bits <= 63:
        parser.error("--near-duplicate-bits må være 0-63")
    if args.min_score is not None and not -1.0 <= args.min_score <= 1.0:
        parser.error("--min-score må være mellom -1 og 1")
    try:
        meter_reader, date_reader = _tesseract_readers()
        summary = build(args.parsed_dir, args.out, args.pseudonym_map, args.known_images,
                        args.min_score, args.near_duplicate_bits, not args.no_contact_sheets,
                        tuple(part.strip().upper() for part in args.classes.split(",") if part.strip()),
                        ocr_reader=meter_reader,
                        ocr_tolerance_m=args.ocr_toleranse,
                        date_reader=None if args.uten_datokontroll else date_reader,
                        require_video_identity=args.krev_videoidentitet,
                        invalid_register=args.ugyldige_kandidater)
    except CandidateBuildError as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
