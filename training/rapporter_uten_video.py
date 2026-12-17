"""Hvorfor har noen rapporter ingen video? Lokal diagnose (ML-009.2).

match_videos.py kobler en rapport til videoer når den normaliserte adressen
(PDF-filnavnet) er lik, eller en delstreng av, et normalisert originalnavn i
koblingstabellen (video_identity.Koblingstabell.finn_for_adresse). For hver
rapport uten treff prøver dette skriptet svakere regler i rekkefølge, og
rapporterer den første som finner minst én video:

  1 translitterert   hele adressen, med æ/ø/å skrevet som ae/o/a eller ae/oe/aa
                     på begge sider (normaliseringen fjerner ø og æ helt, så
                     «Bjørnveien» og «Bjornveien» blir ulike nøkler)
  2 inspeksjonskode  en kode på formen XX0000 i rapportnavnet finnes blant
                     videoenes inspeksjonskoder
  3 gate_og_nummer   gatenavn og husnummer (teksten før første komma, fram til
                     første tall); et husnummer må ikke fortsette med et siffer
  4 bare_gatenavn    gatenavnet alene (minst 6 tegn); uten husnummer er det
                     teksten før første komma
  5 ingen_kandidat   ingen video med gatenavnet

Dette er en diagnose, ikke en kobling. Skriptet endrer ikke match_videos.py,
koblingstabellen eller noen kø, og ingen kandidat brukes før en person har
sett på den. Treff på nivå 1–3 tyder på at adressen er skrevet ulikt i
rapporten og i filnavnet. Nivå 4 kan være et nabohus. Nivå 5 tyder på at
videoen ikke finnes i inventaret.

Personvern: oppsummeringen har bare tall. Adresser, originalnavn og
VideoID-er står bare i rapporter_uten_video.local.csv.

Bruk (Windows, fra repo-roten):
    python training\\rapporter_uten_video.py ^
        --parsed-dir <--ut fra kjøringen>\\01_rapporter ^
        --koblingstabell C:\\rorinspektor-training\\video_mapping.local.csv ^
        --ut <--ut fra kjøringen>\\03_rapporter_uten_video

Exit-koder: 0 diagnosen er skrevet, 2 feil i inndata.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parent))

from video_identity import (  # noqa: E402
    MIN_DELSTRENG, Koblingstabell, VideoIdentitetFeil, les_koblingstabell, normaliser_navn,
)

REPO = Path(__file__).resolve().parents[1]
NIVAAER = ("translitterert", "inspeksjonskode", "gate_og_nummer", "bare_gatenavn", "ingen_kandidat")
DETALJFELT = ["rapport", "funn", "nivaa", "nokkel", "kandidatvideoer", "video_ids", "eksempel_originalnavn"]
MAKS_VIDEO_IDS = 20
MAKS_EKSEMPLER = 3
OPPSUMMERING = "rapporter_uten_video_oppsummering.json"
DETALJER = "rapporter_uten_video.local.csv"

_KORT = str.maketrans({"æ": "ae", "ø": "o", "å": "a", "Æ": "Ae", "Ø": "O", "Å": "A"})
_LANG = str.maketrans({"æ": "ae", "ø": "oe", "å": "aa", "Æ": "Ae", "Ø": "Oe", "Å": "Aa"})
_KODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2}\d{4})(?!\d)")
_GATE_NR_RE = re.compile(r"^(?P<gate>.*?\D)\s*(?P<nr>\d+)\s*(?P<bokstav>[A-Za-z](?![A-Za-z]))?")


class DiagnoseFeil(ValueError):
    """Inndata kan ikke brukes."""


def varianter(tekst: str) -> set[str]:
    """Normaliserte nøkler for de vanlige skrivemåtene av æ, ø og å."""
    return {v for v in (normaliser_navn(tekst), normaliser_navn(tekst.translate(_KORT)),
                        normaliser_navn(tekst.translate(_LANG))) if v}


def _uten_kode(adresse: str) -> str:
    """Rapportnavnet uten en innledende inspeksjonskode («#AB1234_»)."""
    return re.sub(r"^\s*#?[A-Za-z]{2}\d{4}[\s_-]*", "", adresse)


def gate_og_nummer(adresse: str) -> tuple[str, str | None] | None:
    """(gatenavn, gatenavn + husnummer | None) fra teksten før første komma.

    Uten husnummer er gatenavnet hele teksten før kommaet. None når teksten
    ikke har bokstaver.
    """
    forste = _uten_kode(adresse).split(",")[0].strip()
    m = _GATE_NR_RE.match(forste)
    gate = (m.group("gate") if m else forste).strip(" -_.")
    if not re.search(r"[^\W\d_]", gate):
        return None
    return gate, (f"{gate} {m.group('nr')}{m.group('bokstav') or ''}" if m else None)


class Videosok:
    """Søk i originalnavnene, med alle skrivemåter av æ/ø/å på begge sider."""

    def __init__(self, tabell: Koblingstabell) -> None:
        self.tabell = tabell
        self.stammer: list[tuple[str, str]] = []  # (normalisert stamme, sha)
        for sha, video in tabell.videoer.items():
            for navn in video.originalnavn:
                self.stammer += [(v, sha) for v in varianter(PureWindowsPath(navn).stem)]
        self.per_kode: dict[str, set[str]] = {}
        for sha, video in tabell.videoer.items():
            for kode in video.inspeksjoner:
                self.per_kode.setdefault(kode.upper(), set()).add(sha)

    def delstreng(self, nokler: set[str], husnummer: bool = False) -> set[str]:
        """SHA-er der en nøkkel er hele stammen, eller en delstreng (minst 6 tegn).

        Med husnummer=True kan nøkkelen ikke følges av et siffer i stammen
        («veien1» skal ikke treffe «veien12»).
        """
        treff: set[str] = set()
        for nokkel in nokler:
            for stamme, sha in self.stammer:
                if stamme == nokkel:
                    treff.add(sha)
                    continue
                if len(nokkel) < MIN_DELSTRENG:
                    continue
                start = stamme.find(nokkel)
                while start >= 0:
                    slutt = start + len(nokkel)
                    if not (husnummer and slutt < len(stamme) and stamme[slutt].isdigit()):
                        treff.add(sha)
                        break
                    start = stamme.find(nokkel, start + 1)
        return treff

    def kode(self, adresse: str) -> tuple[str, set[str]]:
        for kode in _KODE_RE.findall(adresse):
            if shas := self.per_kode.get(kode.upper()):
                return kode.upper(), shas
        return "", set()


def diagnose(adresse: str, sok: Videosok) -> tuple[str, str, set[str]]:
    """(nivå, nøkkelen som traff, SHA-er) for en rapport uten video."""
    # finn_for_adresse har allerede prøvd adressen mot stammene uten varianter;
    # et treff her skyldes derfor æ/ø/å på minst én av sidene.
    hele = varianter(adresse)
    if shas := sok.delstreng(hele):
        return "translitterert", ";".join(sorted(hele)), shas
    kode, shas = sok.kode(adresse)
    if shas:
        return "inspeksjonskode", kode, shas
    deler = gate_og_nummer(adresse)
    if deler:
        gate, gate_nr = deler
        nokler = {v for v in varianter(gate_nr or "") if len(v) >= MIN_DELSTRENG}
        if nokler and (shas := sok.delstreng(nokler, husnummer=True)):
            return "gate_og_nummer", ";".join(sorted(nokler)), shas
        nokler = {v for v in varianter(gate) if len(v) >= MIN_DELSTRENG}
        if nokler and (shas := sok.delstreng(nokler)):
            return "bare_gatenavn", ";".join(sorted(nokler)), shas
    return "ingen_kandidat", "", set()


def _les_funn(parsed_dir: Path) -> list[dict]:
    for navn in ("findings_with_video.json", "findings.json"):
        sti = parsed_dir / navn
        if sti.is_file():
            data = json.loads(sti.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise DiagnoseFeil(f"{navn} er ikke en liste med funn")
            return data
    raise DiagnoseFeil(f"Finner verken findings_with_video.json eller findings.json i {parsed_dir}")


def lag_diagnose(parsed_dir: Path, tabell: Koblingstabell) -> tuple[dict, list[dict]]:
    funn = _les_funn(parsed_dir)
    funn_per_rapport = Counter(str(f.get("address") or "").strip() for f in funn)
    funn_per_rapport.pop("", None)
    sok = Videosok(tabell)
    detaljer: list[dict] = []
    for adresse in sorted(funn_per_rapport):
        if tabell.finn_for_adresse(adresse):
            continue  # match_videos.py finner video for denne rapporten
        nivaa, nokkel, shas = diagnose(adresse, sok)
        videoer = sorted((tabell.videoer[s] for s in shas), key=lambda v: v.video_id)
        detaljer.append({
            "rapport": adresse,
            "funn": funn_per_rapport[adresse],
            "nivaa": nivaa,
            "nokkel": nokkel,
            "kandidatvideoer": len(videoer),
            "video_ids": ";".join(v.video_id for v in videoer[:MAKS_VIDEO_IDS]),
            "eksempel_originalnavn": ";".join(n for v in videoer[:MAKS_EKSEMPLER] for n in v.originalnavn[:1]),
        })
    per_nivaa = {}
    for nivaa in NIVAAER:
        rader = [d for d in detaljer if d["nivaa"] == nivaa]
        antall = [d["kandidatvideoer"] for d in rader]
        per_nivaa[nivaa] = {
            "rapporter": len(rader),
            "funn": sum(d["funn"] for d in rader),
            "kandidatvideoer_min": min(antall) if antall else 0,
            "kandidatvideoer_median": statistics.median(antall) if antall else 0,
            "kandidatvideoer_maks": max(antall) if antall else 0,
        }
    oppsummering = {
        "rapporter": len(funn_per_rapport),
        "rapporter_med_video": len(funn_per_rapport) - len(detaljer),
        "rapporter_uten_video": len(detaljer),
        "funn_i_rapporter_uten_video": sum(d["funn"] for d in detaljer),
        "per_nivaa": per_nivaa,
        "merk": ("Diagnose, ikke kobling: nivå 1–3 tyder på ulik skrivemåte i rapport og filnavn, nivå 4 kan "
                 "være et nabohus, nivå 5 tyder på at videoen ikke er i inventaret. Ingen kandidat brukes før "
                 "en person har sett på den. Adresser står bare i den lokale CSV-filen."),
    }
    return oppsummering, detaljer


def skriv(ut: Path, oppsummering: dict, detaljer: list[dict]) -> None:
    if ut.exists() and any(ut.iterdir()):
        raise DiagnoseFeil(f"Nekter å skrive til en mappe som ikke er tom: {ut}")
    ut.mkdir(parents=True, exist_ok=True)
    with (ut / DETALJER).open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=DETALJFELT)
        w.writeheader()
        w.writerows(detaljer)
    (ut / OPPSUMMERING).write_text(json.dumps(oppsummering, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parsed-dir", type=Path, required=True,
                        help="Mappen med findings.json (01_rapporter i en kjøring)")
    parser.add_argument("--koblingstabell", type=Path, required=True)
    parser.add_argument("--ut", type=Path, required=True, help="Ny, tom mappe utenfor git-arbeidstreet")
    args = parser.parse_args(argv)
    ut = args.ut.resolve()
    if ut == REPO or REPO in ut.parents:
        print("FEIL: --ut ligger i git-arbeidstreet; adresser kan da havne i en commit", file=sys.stderr)
        return 2
    try:
        tabell = les_koblingstabell(args.koblingstabell)
        oppsummering, detaljer = lag_diagnose(args.parsed_dir, tabell)
        skriv(ut, oppsummering, detaljer)
    except (DiagnoseFeil, VideoIdentitetFeil, OSError, json.JSONDecodeError) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(oppsummering, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
