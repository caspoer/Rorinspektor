"""Register over de ugyldige ML-009-kandidatene (revisjonshistorikk og sperre).

Bakgrunn: den første TK-køen fra rapportfunn (PR #12, kjørt 17.12.2026, 15 rader)
ble laget før bildekoblingen i parse_reports.py ble rettet. Kandidatene der er
ugyldige: rapportfotoet kan høre til et annet funn enn koden og meterstanden
raden viser. De skal ikke brukes til trening, og de skal ikke komme inn igjen
i en ny kø.

To kommandoer:

`registrer` leser den gamle køen (report_tk_review_queue.csv og images/), krever
nøyaktig 15 TK-rader (--forvent-antall), og kopierer hele kømappen til en ny
arkivmappe utenfor git-arbeidstreet. Kopien kontrolleres mot SHA-256 for
CSV-filen og hvert bilde. Arkivet får registeret ugyldige_kandidater.json og
UGYLDIG.md. Den gamle kømappen endres ikke; kontrollen sammenligner størrelse
og endringstid før og etter.

`kontroller` sjekker at arkivet fortsatt stemmer med registeret.

Registeret brukes av:
  - build_report_tk_candidates.py --ugyldige-kandidater: et kandidatbilde med
    samme SHA-256 som en ugyldig kandidat brukes ikke, verken i køen eller i
    manuell OCR-kontroll. Nærduplikater (pHash) flagges i near_duplicate_of.
  - ml009_2_lokal_validering.py --ugyldige-kandidater: portene
    ugyldige_kandidater_registrert og ingen_gjenbruk_av_ugyldige_kandidater.
  - scripts/invalidate_ml009_candidates.mjs (Codex, gren
    codex/ml009-2-video-split-integration): registeret har feltene
    sourceCsvSha256 og items[].reviewId / items[].sourceImageSha256 som det
    skriptet leser for å markere de samme kandidatene i appdatabasen.

Gjenbruk avgjøres på bildets SHA-256, ikke på review_id: en ny kø nummererer
radene på nytt (RTK-0001 ...), så samme review_id i to køer betyr ingenting.

Ingenting slettes. Registeret og arkivet har bare pseudonyme gruppenavn (RPT-),
men arkivet har bildene og skal ligge utenfor repoet.

Bruk (Windows, fra repo-roten):
    python training\\ml009_ugyldige_kandidater.py registrer ^
        --gammel-ko "<mappen med den gamle køen fra 17.12.2026>" ^
        --arkiv C:\\rorinspektor-training\\ml009_ugyldige_kandidater_20261217
    python training\\ml009_ugyldige_kandidater.py kontroller ^
        --register C:\\rorinspektor-training\\ml009_ugyldige_kandidater_20261217\\ugyldige_kandidater.json

Exit-koder: 0 ok, 1 arkivet stemmer ikke med registeret, 2 feil i inndata.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

HER = Path(__file__).resolve().parent
REPO = HER.parent

SKJEMA = "ml009-ugyldige-kandidater-v1"
ARSAK = "ML-009: ugyldig rapportfoto/funn-kobling; ikke bruk til trening"
FORVENTET_ANTALL = 15
REGISTERFIL = "ugyldige_kandidater.json"
KO_CSV = "report_tk_review_queue.csv"
ARKIV_KO = "ko"
BILDEFILER = {".jpg", ".jpeg", ".png", ".bmp"}
NAER_PREFIKS = "ugyldig_ml009/"
_SHA_RE = re.compile(r"^[0-9A-F]{64}$")
_TK_RE = re.compile(r"^TK\d?(?:-|$)")


class UgyldigeKandidaterFeil(ValueError):
    """Registeret eller den gamle køen kan ikke brukes uten å gjette."""


@dataclass(frozen=True)
class Register:
    sti: Path
    data: dict
    register_sha256: str
    bilde_sha: dict[str, str] = field(default_factory=dict)  # SHA-256 (store bokstaver) -> reviewId
    phasher: list[tuple[str, str]] = field(default_factory=list)  # (pHash, "ugyldig_ml009/<reviewId>")

    @property
    def antall(self) -> int:
        return len(self.data["items"])


def sha256_fil(sti: Path) -> str:
    digest = hashlib.sha256()
    with sti.open("rb") as handle:
        for blokk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(blokk)
    return digest.hexdigest().upper()


def _i_arbeidstreet(sti: Path) -> bool:
    sti = sti.resolve()
    return sti == REPO or REPO in sti.parents


def _git_commit() -> str | None:
    try:
        res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def _stat_alle(mappe: Path) -> dict[str, tuple[int, int]]:
    ut = {}
    for p in sorted(mappe.rglob("*")):
        if p.is_file():
            st = p.stat()
            ut[p.relative_to(mappe).as_posix()] = (st.st_size, st.st_mtime_ns)
    return ut


def _les_ko(csv_sti: Path) -> list[dict]:
    with csv_sti.open(encoding="utf-8-sig", newline="") as handle:
        leser = csv.DictReader(handle)
        felter = set(leser.fieldnames or [])
        mangler = {"review_id", "source_image"} - felter
        if mangler:
            raise UgyldigeKandidaterFeil(f"{csv_sti.name} mangler kolonnene {sorted(mangler)}")
        return list(leser)


def _trygt_filnavn(navn: str) -> bool:
    return bool(navn) and Path(navn).name == navn and navn not in {".", ".."}


def registrer(gammel_ko: Path, arkiv: Path, forvent_antall: int = FORVENTET_ANTALL, arsak: str = ARSAK) -> dict:
    """Arkiver den gamle køen og skriv registeret. Returnerer en oppsummering uten stier."""
    from build_report_tk_candidates import image_phash  # krever OpenCV; bare her

    gammel_ko, arkiv = gammel_ko.resolve(), arkiv.resolve()
    csv_sti = gammel_ko / KO_CSV
    if not csv_sti.is_file():
        raise UgyldigeKandidaterFeil(f"Finner ikke {KO_CSV} i --gammel-ko")
    if arkiv.exists() and any(arkiv.iterdir()):
        raise UgyldigeKandidaterFeil("--arkiv er ikke tom; velg en ny mappe")
    if _i_arbeidstreet(arkiv):
        raise UgyldigeKandidaterFeil("--arkiv ligger i git-arbeidstreet; bildene kan da havne i en commit")
    if arkiv == gammel_ko or gammel_ko in arkiv.parents or arkiv in gammel_ko.parents:
        raise UgyldigeKandidaterFeil("--arkiv og --gammel-ko kan ikke ligge i hverandre")
    if not arsak.strip():
        raise UgyldigeKandidaterFeil("Årsaken kan ikke være tom")

    rader = _les_ko(csv_sti)
    if len(rader) != forvent_antall:
        raise UgyldigeKandidaterFeil(
            f"Køen har {len(rader)} rader, forventet {forvent_antall}. Kontroller at det er riktig kø.")
    ider = [str(r.get("review_id") or "").strip() for r in rader]
    if any(not i for i in ider) or len(set(ider)) != len(ider):
        raise UgyldigeKandidaterFeil("Hver rad må ha en unik review_id")
    for r in rader:
        klasse = str(r.get("report_class") or "").strip().upper()
        kode = str(r.get("report_code") or "").strip().upper()
        er_tk = klasse == "TK" if klasse else (bool(_TK_RE.match(kode)) if kode else None)
        if er_tk is False:
            raise UgyldigeKandidaterFeil(
                f"{r['review_id']} er ikke en TK-kandidat (report_class/report_code). Registeret gjelder "
                "bare de gamle TK-kandidatene.")
        navn = str(r.get("source_image") or "").strip()
        if not _trygt_filnavn(navn) or not (gammel_ko / "images" / navn).is_file():
            raise UgyldigeKandidaterFeil(f"{r['review_id']}: bildet finnes ikke i images/")

    for_ = _stat_alle(gammel_ko)
    shutil.copytree(gammel_ko, arkiv / ARKIV_KO)  # lager arkiv/ og arkiv/ko/

    csv_sha = sha256_fil(csv_sti)
    if sha256_fil(arkiv / ARKIV_KO / KO_CSV) != csv_sha:
        raise UgyldigeKandidaterFeil("Kopien av køfilen stemmer ikke med originalen")
    items, sett = [], set()
    for r in rader:
        navn = str(r["source_image"]).strip()
        original = gammel_ko / "images" / navn
        kopi = arkiv / ARKIV_KO / "images" / navn
        sha = sha256_fil(original)
        if sha256_fil(kopi) != sha:
            raise UgyldigeKandidaterFeil(f"{r['review_id']}: kopien av bildet stemmer ikke med originalen")
        if sha in sett:
            raise UgyldigeKandidaterFeil(f"{r['review_id']}: samme bilde (SHA-256) står på flere rader")
        sett.add(sha)
        ref = str(r.get("reference_photo") or "").strip()
        ref_sti = gammel_ko / ref if ref else None
        items.append({
            "reviewId": str(r["review_id"]).strip(),
            "sourceImage": navn,
            "sourceImageSha256": sha,
            "phash": image_phash(original) or "",
            "inspectionGroup": str(r.get("inspection_group") or "").strip(),
            "reportCode": str(r.get("report_code") or "").strip(),
            "reportPositionM": str(r.get("report_position_m") or "").strip(),
            "referencePhoto": ref,
            "referencePhotoSha256": sha256_fil(ref_sti) if ref_sti and ref_sti.is_file() else "",
        })
    if _stat_alle(gammel_ko) != for_:
        raise UgyldigeKandidaterFeil("Den gamle kømappen ble endret under registreringen")

    register = {
        "schema": SKJEMA,
        "ml": "ML-009",
        "status": "ugyldig",
        "reason": arsak.strip(),
        "registrert": datetime.now().isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "sourceCsv": KO_CSV,
        "sourceCsvSha256": csv_sha,
        "arkivKo": ARKIV_KO,
        "antall": len(items),
        "perKlasse": {"TK": len(items)},
        "items": items,
        "merk": ("Kandidatene skal ikke vurderes, promoteres, fryses eller brukes til trening. Gjenbruk avgjøres "
                 "på sourceImageSha256. Arkivet i arkivKo er den uendrede kopien av den gamle køen."),
    }
    (arkiv / REGISTERFIL).write_text(json.dumps(register, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (arkiv / "UGYLDIG.md").write_text(
        "# Ugyldige ML-009-kandidater\n\n"
        f"Årsak: {arsak.strip()}\n\n"
        f"Mappen `{ARKIV_KO}/` er en uendret kopi av den gamle TK-køen ({len(items)} rader), beholdt for "
        f"revisjonshistorikk. `{REGISTERFIL}` har SHA-256 for køfilen og hvert bilde.\n\n"
        "- Ikke vurder, importer, promoter eller tren på disse kandidatene.\n"
        "- Ikke slett eller endre mappen. Kontroller den med\n"
        "  `python training/ml009_ugyldige_kandidater.py kontroller --register <denne mappen>/"
        f"{REGISTERFIL}`.\n"
        "- Nye køer bygges med `--ugyldige-kandidater` slik at de samme bildene ikke kommer inn igjen.\n",
        encoding="utf-8")
    return {"antall": len(items), "per_klasse": {"TK": len(items)}, "source_csv_sha256": csv_sha,
            "register_sha256": sha256_fil(arkiv / REGISTERFIL), "kopi_kontrollert": True,
            "gammel_ko_uendret": True}


def les_register(sti: Path, kontroller_arkiv: bool = False) -> Register:
    """Les og valider registeret. Med kontroller_arkiv må arkivkopien stemme med hashene."""
    sti = Path(sti)
    if not sti.is_file():
        raise UgyldigeKandidaterFeil("Registeret finnes ikke")
    try:
        data = json.loads(sti.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise UgyldigeKandidaterFeil("Registeret er ikke gyldig JSON") from exc
    if not isinstance(data, dict) or data.get("schema") != SKJEMA or data.get("status") != "ugyldig":
        raise UgyldigeKandidaterFeil(f"Registeret har ikke skjemaet {SKJEMA} med status ugyldig")
    items = data.get("items")
    if not isinstance(items, list) or not items or data.get("antall") != len(items):
        raise UgyldigeKandidaterFeil("Registeret har ingen kandidater, eller antall stemmer ikke med items")
    if not _SHA_RE.match(str(data.get("sourceCsvSha256") or "").upper()):
        raise UgyldigeKandidaterFeil("sourceCsvSha256 mangler eller er ugyldig")
    bilde_sha: dict[str, str] = {}
    phasher: list[tuple[str, str]] = []
    for item in items:
        rid = str(item.get("reviewId") or "").strip() if isinstance(item, dict) else ""
        sha = str(item.get("sourceImageSha256") or "").upper() if isinstance(item, dict) else ""
        if not rid or not _SHA_RE.match(sha):
            raise UgyldigeKandidaterFeil("En kandidat mangler reviewId eller har ugyldig sourceImageSha256")
        if rid in bilde_sha.values() or sha in bilde_sha:
            raise UgyldigeKandidaterFeil(f"{rid}: dobbel reviewId eller samme bilde to ganger")
        bilde_sha[sha] = rid
        if item.get("phash"):
            phasher.append((str(item["phash"]), f"{NAER_PREFIKS}{rid}"))
    register = Register(sti=sti.resolve(), data=data, register_sha256=sha256_fil(sti), bilde_sha=bilde_sha,
                        phasher=phasher)
    if kontroller_arkiv:
        avvik = kontroller(register)
        if not avvik["ok"]:
            raise UgyldigeKandidaterFeil(
                f"Arkivet stemmer ikke med registeret: {avvik['mangler']} filer mangler, {avvik['endret']} endret")
    return register


def kontroller(register: Register) -> dict:
    """Stemmer arkivkopien (køfil og bilder) med hashene i registeret?"""
    ko = register.sti.parent / str(register.data.get("arkivKo") or ARKIV_KO)
    filer = [(ko / str(register.data.get("sourceCsv") or KO_CSV), str(register.data["sourceCsvSha256"]).upper())]
    for item in register.data["items"]:
        navn = str(item.get("sourceImage") or "")
        filer.append((ko / "images" / navn if _trygt_filnavn(navn) else ko / "images" / "_ugyldig_navn_",
                      str(item["sourceImageSha256"]).upper()))
    mangler = sum(1 for sti, _ in filer if not sti.is_file())
    endret = sum(1 for sti, sha in filer if sti.is_file() and sha256_fil(sti) != sha)
    return {"filer": len(filer), "mangler": mangler, "endret": endret, "ok": mangler == 0 and endret == 0}


def arkivfiler(register: Register) -> list[Path]:
    """Registeret og alle filene i arkivkopien (for kontroll av at de er uendret)."""
    ko = register.sti.parent / str(register.data.get("arkivKo") or ARKIV_KO)
    return [register.sti] + (sorted(p for p in ko.rglob("*") if p.is_file()) if ko.is_dir() else [])


def finn_gjenbruk(register: Register, mapper: dict[str, Path]) -> dict[str, dict]:
    """Tell bilder i hver mappe som er byte-like en ugyldig kandidat (SHA-256)."""
    ut: dict[str, dict] = {}
    for navn, mappe in mapper.items():
        if not mappe.is_dir():
            ut[navn] = {"mappe_finnes": False, "bilder": 0, "treff": 0, "treff_detaljer": []}
            continue
        bilder = sorted(p for p in mappe.rglob("*") if p.is_file() and p.suffix.lower() in BILDEFILER)
        treff = []
        for p in bilder:
            rid = register.bilde_sha.get(sha256_fil(p))
            if rid:
                treff.append({"bilde": p.name, "ugyldig_review_id": rid})
        ut[navn] = {"mappe_finnes": True, "bilder": len(bilder), "treff": len(treff), "treff_detaljer": treff}
    return ut


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kommando", required=True)
    r = sub.add_parser("registrer", help="Arkiver den gamle køen og skriv registeret")
    r.add_argument("--gammel-ko", type=Path, required=True, help="Mappen med report_tk_review_queue.csv og images/")
    r.add_argument("--arkiv", type=Path, required=True, help="Ny, tom mappe utenfor git-arbeidstreet")
    r.add_argument("--forvent-antall", type=int, default=FORVENTET_ANTALL)
    k = sub.add_parser("kontroller", help="Kontroller at arkivet stemmer med registeret")
    k.add_argument("--register", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.kommando == "registrer":
            if args.forvent_antall < 1:
                parser.error("--forvent-antall må være minst 1")
            print(json.dumps(registrer(args.gammel_ko, args.arkiv, args.forvent_antall), ensure_ascii=False,
                             indent=2))
            return 0
        register = les_register(args.register)
        res = kontroller(register)
        print(json.dumps({"antall": register.antall, **res}, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    except (UgyldigeKandidaterFeil, OSError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
