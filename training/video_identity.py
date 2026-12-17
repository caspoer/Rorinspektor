"""Videoidentitet for ML-009.2: SHA-256 for innhold, pseudonymisert VideoID i bruk.

Datagrunnlag (verifisert av Casper 17.12.2026 med PowerShell Get-FileHash):
1 544 videofiler, 768 unike etter SHA-256, 776 eksakte kopier og ingen
lesefeil. D:\\zapit_videoer har én pseudonymisert kopi (V-<16 heks>.mp4) av hver
unike video. OneDrive har originalene, med adresse i filnavnet.

Hvorfor både SHA-256 og VideoID:
  - SHA-256 er identiteten til innholdet. To filer med samme SHA-256 er samme
    video uansett navn og mappe, og telles, søkes og splittes som én.
  - VideoID (V-...) er et nøytralt navn på den samme videoen, 1:1 med SHA-256.
    Det kan stå i køer, manifest og datasett uten å avsløre adressen. Formatet
    er det samme som scripts/pseudonymize_zapit_media.py lager.
  - Originalnavnet (med adresse) brukes bare lokalt, til å finne hvilke videoer
    som hører til en rapport. Det skrives aldri til delbare filer, og
    feilmeldingene her viser bare radnummer og VideoID.

Lokale filer som leses (aldri i repoet):
  video_mapping.local.csv     VideoID, SHA256, OriginalName, OriginalPath,
                              PseudonymizedPath, Bytes (én rad per originalfil)
  video_inventory_sha256.csv  Name, Path, Bytes, SHA256 (én rad per fil)
  video_inventory_unique.csv  samme kolonner, én rad per SHA-256

Kommandoer:
  verifiser          tell og kryssjekk inventar og koblingstabell
  kontroller-splitt  nekt at samme video finnes i mer enn én datasplitt

Bruk (Windows):
    python training\\video_identity.py verifiser ^
        --koblingstabell C:\\rorinspektor-training\\video_mapping.local.csv ^
        --inventar C:\\rorinspektor-training\\video_inventory_sha256.csv ^
        --unikt-inventar C:\\rorinspektor-training\\video_inventory_unique.csv ^
        --forvent-unike 768 --sjekk-disk --rehash-antall 5
    python training\\video_identity.py kontroller-splitt ^
        --csv <datasett>.csv --split-kolonne split --video-kolonne video_sha256 ^
        --krev-videoidentitet

Skriptet leser bare. Det endrer ingen videoer, ingen koblingstabell og intet
inventar.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

VIDEO_ID_RE = re.compile(r"^V-[0-9A-F]{16}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Samme mønster som scripts/pseudonymize_zapit_media.py bruker for
# inspeksjonskoden (DispId) i de opprinnelige filnavnene.
INSPEKSJON_RE = re.compile(r"#([A-Z]{2}\d{4})", re.IGNORECASE)
MAPPING_KOLONNER = ("VideoID", "SHA256", "OriginalName", "OriginalPath", "PseudonymizedPath", "Bytes")
INVENTAR_KOLONNER = ("Name", "Path", "Bytes", "SHA256")
# Samme grense som match_videos.find_videos_for_address: kortere adresser
# matches bare eksakt, ellers blir delstrengtreffene for mange.
MIN_DELSTRENG = 6
STANDARD_FRO = 20261217
MAKS_FEIL_I_MELDING = 10


class VideoIdentitetFeil(ValueError):
    """Inventar eller koblingstabell kan ikke brukes uten å gjette."""


def normaliser_navn(s: str) -> str:
    """Adresse eller filnavn til sammenliknbar nøkkel (a-z0-9).

    Flyttet uendret fra match_videos.normalize, som nå er et alias for denne.
    """
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)  # fjern " (2)" fra dobbeltnedlastinger
    s = re.sub(r"[^a-z0-9]", "", s.lower())
    return s


def filnavn(sti: str) -> str:
    """Filnavnet i en sti fra Windows (\\) eller POSIX (/)."""
    return PureWindowsPath(sti).name


def inspeksjonskode(navn: str) -> str | None:
    m = INSPEKSJON_RE.search(navn)
    return m.group(1).upper() if m else None


def videonokkel(verdi: str) -> str:
    """Normaliser en VideoID eller SHA-256 for sammenlikning."""
    v = (verdi or "").strip()
    if SHA256_RE.match(v.lower()):
        return v.lower()
    return v.upper()


def les_csv(sti: Path, kolonner: Iterable[str]) -> list[dict[str, str]]:
    """Les CSV fra PowerShell Export-Csv (med eller uten BOM) eller Excel (semikolon)."""
    if not sti.is_file():
        raise VideoIdentitetFeil(f"Finner ikke {sti}")
    tekst = sti.read_text(encoding="utf-8-sig")
    forste = tekst.splitlines()[0] if tekst.strip() else ""
    if not forste:
        raise VideoIdentitetFeil(f"{sti} er tom")
    skille = ";" if forste.count(";") > forste.count(",") else ","
    leser = csv.DictReader(io.StringIO(tekst, newline=""), delimiter=skille)
    mangler = [k for k in kolonner if k not in (leser.fieldnames or [])]
    if mangler:
        raise VideoIdentitetFeil(f"{sti.name} mangler kolonnene {mangler}")
    return [{k: (v or "").strip() for k, v in rad.items() if k is not None} for rad in leser]


def sha256_fil(sti: Path) -> str:
    h = hashlib.sha256()
    with sti.open("rb") as kilde:
        for blokk in iter(lambda: kilde.read(8 * 1024 * 1024), b""):
            h.update(blokk)
    return h.hexdigest()


def _feilmelding(tittel: str, feil: list[str]) -> str:
    vist = feil[:MAKS_FEIL_I_MELDING]
    resten = len(feil) - len(vist)
    return tittel + "\n  " + "\n  ".join(vist) + (f"\n  ... og {resten} til" if resten else "")


@dataclass(frozen=True)
class Video:
    """Én unik video (ett SHA-256)."""

    video_id: str
    sha256: str
    sti: Path                      # den pseudonymiserte filen som åpnes
    bytes: int
    originalnavn: tuple[str, ...]  # lokalt: alle originalnavn med dette innholdet
    inspeksjoner: tuple[str, ...]  # lokalt: inspeksjonskoder fra originalnavnene

    @property
    def filnavn(self) -> str:
        return filnavn(str(self.sti))


@dataclass
class Koblingstabell:
    kilde: Path
    rader: int
    videoer: dict[str, Video]                                 # sha256 -> Video
    tvetydige_originalnavn: dict[str, tuple[str, ...]] = field(default_factory=dict)  # navn -> VideoID-er
    _sok: list[tuple[str, str]] = field(default_factory=list, repr=False)          # (normalisert stem, sha)

    def per_video_id(self) -> dict[str, Video]:
        return {v.video_id: v for v in self.videoer.values()}

    def finn_for_adresse(self, adresse: str) -> list[Video]:
        """Unike videoer (etter SHA-256) for en rapport, samme regel som
        match_videos.find_videos_for_address: eksakt navn foran delstreng."""
        mal = normaliser_navn(adresse)
        if not mal:
            return []
        shas = {sha for stem, sha in self._sok if stem == mal}
        if not shas and len(mal) >= MIN_DELSTRENG:
            shas = {sha for stem, sha in self._sok if mal in stem}
        return sorted((self.videoer[s] for s in shas), key=lambda v: v.video_id)


def les_koblingstabell(sti: Path) -> Koblingstabell:
    """Les og valider video_mapping.local.csv. Nekter heller enn å gjette."""
    sti = Path(sti)
    if ".local." not in sti.name:
        raise VideoIdentitetFeil(
            "Koblingstabellen inneholder adresser og må hete *.local.csv slik at den holdes utenfor Git")
    rader = les_csv(sti, MAPPING_KOLONNER)
    if not rader:
        raise VideoIdentitetFeil(f"{sti.name} har ingen rader")

    feil: list[str] = []
    sha_til_id: dict[str, set[str]] = defaultdict(set)
    id_til_sha: dict[str, set[str]] = defaultdict(set)
    sha_til_sti: dict[str, dict[str, str]] = defaultdict(dict)  # sha -> {casefold: sti}
    sha_til_bytes: dict[str, set[int]] = defaultdict(set)
    sha_til_navn: dict[str, set[str]] = defaultdict(set)
    orig_sti_til_sha: dict[str, set[str]] = defaultdict(set)
    navn_til_sha: dict[str, set[str]] = defaultdict(set)  # originalnavn (casefold) -> sha
    navn_visning: dict[str, str] = {}

    for nr, rad in enumerate(rader, 2):  # rad 1 er overskriften
        vid = rad["VideoID"].upper()
        sha = rad["SHA256"].lower()
        if not VIDEO_ID_RE.match(vid):
            feil.append(f"rad {nr}: VideoID har ikke formatet V-<16 heks>")
            continue
        if not SHA256_RE.match(sha):
            feil.append(f"rad {nr} ({vid}): SHA256 er ikke 64 heks-tegn")
            continue
        if not rad["OriginalName"] or not rad["OriginalPath"]:
            feil.append(f"rad {nr} ({vid}): originalnavn eller originalsti mangler")
            continue
        pseudo = rad["PseudonymizedPath"]
        if not pseudo or PureWindowsPath(pseudo).stem.upper() != vid:
            # Fanger at en originalsti (med adresse) har havnet i feil kolonne.
            feil.append(f"rad {nr} ({vid}): filnavnet i PseudonymizedPath er ikke {vid}")
            continue
        try:
            antall_bytes = int(rad["Bytes"])
        except ValueError:
            feil.append(f"rad {nr} ({vid}): Bytes er ikke et heltall")
            continue
        if antall_bytes < 0:
            feil.append(f"rad {nr} ({vid}): Bytes er negativ")
            continue
        sha_til_id[sha].add(vid)
        id_til_sha[vid].add(sha)
        sha_til_sti[sha][pseudo.casefold()] = pseudo
        sha_til_bytes[sha].add(antall_bytes)
        sha_til_navn[sha].add(rad["OriginalName"])
        orig_sti_til_sha[rad["OriginalPath"].casefold()].add(sha)
        navn_til_sha[rad["OriginalName"].casefold()].add(sha)
        navn_visning.setdefault(rad["OriginalName"].casefold(), rad["OriginalName"])

    for vid, shas in sorted(id_til_sha.items()):
        if len(shas) > 1:
            feil.append(f"{vid} peker på {len(shas)} ulike SHA-256")
    for sha, ider in sorted(sha_til_id.items()):
        if len(ider) > 1:
            feil.append(f"samme innhold har flere VideoID-er: {sorted(ider)}")
        if len(sha_til_sti[sha]) > 1:
            feil.append(f"{sorted(ider)[0]} har {len(sha_til_sti[sha])} ulike pseudonymiserte stier")
        if len(sha_til_bytes[sha]) > 1:
            feil.append(f"{sorted(ider)[0]} har ulike filstørrelser for samme SHA-256")
    dobbel_sti = sum(1 for shas in orig_sti_til_sha.values() if len(shas) > 1)
    if dobbel_sti:
        feil.append(f"{dobbel_sti} originalstier er oppført med ulikt innhold")
    if feil:
        raise VideoIdentitetFeil(_feilmelding(f"{sti.name} kan ikke brukes:", feil))

    videoer: dict[str, Video] = {}
    sok: list[tuple[str, str]] = []
    for sha, navn in sha_til_navn.items():
        originalnavn = tuple(sorted(navn, key=str.casefold))
        videoer[sha] = Video(
            video_id=next(iter(sha_til_id[sha])),
            sha256=sha,
            sti=Path(next(iter(sha_til_sti[sha].values()))),
            bytes=next(iter(sha_til_bytes[sha])),
            originalnavn=originalnavn,
            inspeksjoner=tuple(sorted({k for n in originalnavn if (k := inspeksjonskode(n))})),
        )
        sok.extend((normaliser_navn(PureWindowsPath(n).stem), sha) for n in originalnavn)

    # Samme originalnavn med ulikt innhold: en rapport som treffer navnet kan
    # ikke vite hvilken video som er riktig. Registreres, avgjøres ikke.
    tvetydige = {navn_visning[k]: tuple(sorted(videoer[s].video_id for s in shas))
                 for k, shas in navn_til_sha.items() if len(shas) > 1}
    return Koblingstabell(kilde=sti, rader=len(rader), videoer=videoer,
                          tvetydige_originalnavn=tvetydige, _sok=sorted(sok))


def _inventar_tall(rader: list[dict[str, str]]) -> tuple[dict, dict[str, list[dict[str, str]]], list[str]]:
    feil: list[str] = []
    per_sha: dict[str, list[dict[str, str]]] = defaultdict(list)
    lesefeil = 0
    for nr, rad in enumerate(rader, 2):
        sha = rad["SHA256"].lower()
        if not sha:
            lesefeil += 1
            continue
        if not SHA256_RE.match(sha):
            feil.append(f"inventar rad {nr}: SHA256 er ikke 64 heks-tegn")
            continue
        per_sha[sha].append(rad)
    for sha, gruppe in per_sha.items():
        if len({r["Bytes"] for r in gruppe}) > 1:
            feil.append("inventaret har ulike filstørrelser for samme SHA-256")
            break
    if lesefeil:
        feil.append(f"inventaret har {lesefeil} filer uten SHA-256 (lesefeil); tallene er da ikke til å stole på")
    tall = {
        "filer": len(rader),
        "lesefeil": lesefeil,
        "unike_videoer": len(per_sha),
        "duplikatgrupper": sum(1 for g in per_sha.values() if len(g) > 1),
        "overflodige_kopier": sum(len(g) - 1 for g in per_sha.values()),
    }
    return tall, per_sha, feil


def verifiser(koblingstabell: Path, inventar: Path | None = None, unikt_inventar: Path | None = None,
              forvent_unike: int | None = None, sjekk_disk: bool = False, rehash_antall: int = 0,
              fro: int = STANDARD_FRO) -> dict:
    """Kryssjekk inventar og koblingstabell. Returnerer bare tall og VideoID-er."""
    tabell = les_koblingstabell(koblingstabell)
    feil: list[str] = []
    rapport: dict = {}
    tabell_shas = set(tabell.videoer)

    if inventar is not None:
        tall, per_sha, inv_feil = _inventar_tall(les_csv(inventar, INVENTAR_KOLONNER))
        feil.extend(inv_feil)
        rapport["inventar"] = tall
        uten_id = set(per_sha) - tabell_shas
        uten_inv = tabell_shas - set(per_sha)
        rapport["kryss_inventar_koblingstabell"] = {
            "sha256_i_inventar_uten_videoid": len(uten_id),
            "videoid_uten_inventar": sorted(tabell.videoer[s].video_id for s in uten_inv),
        }
        if uten_id:
            feil.append(f"{len(uten_id)} unike videoer i inventaret mangler VideoID i koblingstabellen")
        if uten_inv:
            feil.append(f"{len(uten_inv)} VideoID-er i koblingstabellen finnes ikke i inventaret")
        if forvent_unike is not None and tall["unike_videoer"] != forvent_unike:
            feil.append(f"inventaret har {tall['unike_videoer']} unike videoer, forventet {forvent_unike}")

    if unikt_inventar is not None:
        unike_rader = les_csv(unikt_inventar, INVENTAR_KOLONNER)
        shas = [r["SHA256"].lower() for r in unike_rader]
        dupl = len(shas) - len(set(shas))
        rapport["unikt_inventar"] = {"rader": len(unike_rader), "dupliserte_sha256": dupl}
        if dupl:
            feil.append(f"det unike inventaret har {dupl} SHA-256 som står flere ganger")
        if set(shas) != tabell_shas:
            feil.append("det unike inventaret og koblingstabellen har ikke samme sett av SHA-256")

    flere_navn = [v for v in tabell.videoer.values() if len(v.originalnavn) > 1]
    flere_insp = [v for v in tabell.videoer.values() if len(v.inspeksjoner) > 1]
    rapport["koblingstabell"] = {
        "rader": tabell.rader,
        "unike_videoid": len(tabell.per_video_id()),
        "unike_sha256": len(tabell.videoer),
        "videoer_med_flere_originalnavn": len(flere_navn),
        "videoer_uten_inspeksjonskode": sum(1 for v in tabell.videoer.values() if not v.inspeksjoner),
        "innhold_i_flere_inspeksjoner": sorted(v.video_id for v in flere_insp),
        "originalnavn_med_ulikt_innhold": sorted(tabell.tvetydige_originalnavn.values()),
    }
    if forvent_unike is not None and len(tabell.videoer) != forvent_unike:
        feil.append(f"koblingstabellen har {len(tabell.videoer)} unike videoer, forventet {forvent_unike}")

    if sjekk_disk:
        mangler = sorted(v.video_id for v in tabell.videoer.values() if not v.sti.is_file())
        rapport["disk"] = {"kontrollert": len(tabell.videoer), "pseudonymisert_fil_mangler": mangler}
        if mangler:
            feil.append(f"{len(mangler)} pseudonymiserte videofiler mangler på disk")

    if rehash_antall:
        utvalg = random.Random(fro).sample(sorted(tabell.videoer), min(rehash_antall, len(tabell.videoer)))
        avvik, ikke_lest = [], []
        for sha in utvalg:
            video = tabell.videoer[sha]
            if not video.sti.is_file():
                ikke_lest.append(video.video_id)
            elif sha256_fil(video.sti) != sha:
                avvik.append(video.video_id)
        rapport["rehash"] = {"kontrollert": len(utvalg) - len(ikke_lest), "ikke_lest": ikke_lest,
                             "avvik": avvik, "fro": fro}
        if avvik:
            feil.append(f"{len(avvik)} pseudonymiserte filer har ikke SHA-256 fra koblingstabellen")
        if ikke_lest:
            feil.append(f"{len(ikke_lest)} filer i rehash-utvalget kunne ikke leses")

    rapport["forventet_unike"] = forvent_unike
    rapport["feil"] = feil
    rapport["ok"] = not feil
    return rapport


def splittgrupper(par: Iterable[tuple[str, str | None]]) -> dict[str, str]:
    """Slå sammen grupper som deler minst én video.

    `par` er (gruppe, videonøkkel). Grupper som har samme videonøkkel
    (SHA-256 eller VideoID) havner i samme komponent. Returnerer
    gruppe -> splittgruppe, der splittgruppen er det minste gruppenavnet i
    komponenten. Grupper uten delt video beholder sitt eget navn. Splittes det
    etter splittgruppen, kan samme video ikke havne i to splitter.
    """
    forelder: dict[str, str] = {}

    def finn(x: str) -> str:
        rot = x
        while forelder[rot] != rot:
            rot = forelder[rot]
        while forelder[x] != rot:
            forelder[x], x = rot, forelder[x]
        return rot

    eier: dict[str, str] = {}
    for gruppe, video in par:
        if not gruppe:
            raise VideoIdentitetFeil("En rad mangler gruppe; kan ikke splitte trygt")
        forelder.setdefault(gruppe, gruppe)
        if not video:
            continue
        nokkel = videonokkel(video)
        if nokkel not in eier:
            eier[nokkel] = gruppe
            continue
        a, b = finn(gruppe), finn(eier[nokkel])
        if a != b:
            liten, stor = sorted((a, b))
            forelder[stor] = liten
    return {g: finn(g) for g in sorted(forelder)}


def finn_splittlekkasje(rader: Iterable[Mapping[str, str]], split_felt: str = "split",
                        video_felt: str = "video_sha256") -> dict:
    """Finn videoer som står i mer enn én datasplitt."""
    per_video: dict[str, set[str]] = defaultdict(set)
    antall = uten_video = uten_split = 0
    for rad in rader:
        antall += 1
        split = (rad.get(split_felt) or "").strip()
        video = (rad.get(video_felt) or "").strip()
        if not split:
            uten_split += 1
            continue
        if not video:
            uten_video += 1
            continue
        per_video[videonokkel(video)].add(split)
    lekkasjer = [{"video": v, "splitter": sorted(s)} for v, s in sorted(per_video.items()) if len(s) > 1]
    return {
        "rader": antall,
        "unike_videoer": len(per_video),
        "rader_uten_split": uten_split,
        "rader_uten_videoidentitet": uten_video,
        "per_split": dict(sorted(Counter(s for ss in per_video.values() for s in ss).items())),
        "lekkasjer": lekkasjer,
        "ok": not lekkasjer and not uten_split,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kommando", required=True)

    p_ver = sub.add_parser("verifiser", help="Kryssjekk inventar og koblingstabell")
    p_ver.add_argument("--koblingstabell", type=Path, required=True, help="video_mapping.local.csv")
    p_ver.add_argument("--inventar", type=Path, help="video_inventory_sha256.csv (alle filer)")
    p_ver.add_argument("--unikt-inventar", type=Path, help="video_inventory_unique.csv (én rad per SHA-256)")
    p_ver.add_argument("--forvent-unike", type=int, help="Forventet antall unike videoer, f.eks. 768")
    p_ver.add_argument("--sjekk-disk", action="store_true",
                       help="Kontroller at hver pseudonymiserte fil finnes")
    p_ver.add_argument("--rehash-antall", type=int, default=0,
                       help="Regn SHA-256 på nytt for et tilfeldig utvalg pseudonymiserte filer")
    p_ver.add_argument("--fro", type=int, default=STANDARD_FRO)

    p_spl = sub.add_parser("kontroller-splitt", help="Nekt samme video i flere datasplitter")
    p_spl.add_argument("--csv", type=Path, action="append", required=True,
                       help="CSV med én rad per bilde. Kan gjentas; radene vurderes samlet.")
    p_spl.add_argument("--split-kolonne", default="split")
    p_spl.add_argument("--video-kolonne", default="video_sha256",
                       help="Kolonnen med SHA-256 eller VideoID (de er 1:1)")
    p_spl.add_argument("--krev-videoidentitet", action="store_true",
                       help="Feil også når en rad mangler videoidentitet")
    args = parser.parse_args(argv)

    try:
        if args.kommando == "verifiser":
            if args.rehash_antall < 0:
                parser.error("--rehash-antall kan ikke være negativ")
            resultat = verifiser(args.koblingstabell, args.inventar, args.unikt_inventar,
                                 args.forvent_unike, args.sjekk_disk, args.rehash_antall, args.fro)
            ok = resultat["ok"]
        else:
            rader: list[dict[str, str]] = []
            for sti in args.csv:
                rader.extend(les_csv(sti, (args.split_kolonne, args.video_kolonne)))
            resultat = finn_splittlekkasje(rader, args.split_kolonne, args.video_kolonne)
            ok = resultat["ok"] and not (args.krev_videoidentitet and resultat["rader_uten_videoidentitet"])
            resultat["ok"] = ok
    except VideoIdentitetFeil as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
