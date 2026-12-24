"""Kontroll av datalekkasje på tvers av datakilder (ML-009.2).

Serveren (server/dataset_preparation.py) splitter etter gruppenavnet til hvert
bilde: group_id, så inspection_group, så source_file. Splitten er
sha256("frø:gruppe") 70/15/15. Kildene bruker ulike gruppenavn for samme
inspeksjon:

  - eldre datasett: inspeksjonskoden (to bokstaver og fire siffer), f.eks.
    tk_re_group_split_v3
  - Zapit-køen: inspeksjonskoden med # foran, slik den står først i
    bildenavnet (build_zapit_review_queue.py::inspection_group)
  - videovurderingsbatcher: G-grupper fra pseudonymize_zapit_media.py
    (review_inventory.csv: media_id = VideoID, group_id = G-gruppe)
  - rapportkøen: RPT-grupper fra build_report_tk_candidates.py

Samme video eller samme inspeksjon kan derfor havne i flere splitter selv om
hver kilde er lekkasjefri for seg. Dette skriptet kobler gruppene sammen og
nekter når en sammenkoblet komponent står i mer enn én split.

Koblinger (union-find):
  gruppe – video       når en rad har video_sha256, video_id, media_id eller
                       candidate_video_ids. VideoID slås opp til SHA-256 i
                       koblingstabellen, så samme innhold er én node.
  gruppe – inspeksjon  når gruppenavnet selv er en inspeksjonskode, med
                       eller uten # foran (^#?[A-Z]{2}\\d{4}$), eller raden har
                       kolonnen inspeksjonskode / original_group.
  video – inspeksjon   fra koblingstabellen: koden i originalnavnet (#AB1234).
  gruppe – bilde       når raden har image_sha256, source_image_sha256 eller
                       sha256 (bildets fingeravtrykk, som i split_manifest.csv).

Split per gruppe:
  faktisk    fra kolonnen split (f.eks. serverens split_manifest.csv eller en
             frosset gruppesplitt). Bare train, val og test godtas.
  forventet  når --fro er gitt og gruppen ikke har faktisk split: samme formel
             som serveren, gitt at gruppenavnet brukes uendret som gruppe.

Resultatet er ok bare når ingen komponent har mer enn én split, og alle
grupper har en split. Uten --fro og uten split-kolonne kan kontrollen ikke
konkludere, og den svarer da ikke ok.

Videoidentitet: VideoID er et alias for SHA-256 og er 1:1 med det bare via
koblingstabellen. En VideoID som ikke kan oversettes, kan ikke møte samme video
oppgitt som SHA-256 i en annen kilde, og heller ikke inspeksjonskoden. Derfor:
  - med --koblingstabell: en VideoID som ikke står i tabellen, gjør resultatet
    ikke ok (videoid_ukjent_i_koblingstabell);
  - uten tabell: finnes det SHA-256 i noen kilde, må hver VideoID stå sammen
    med nøyaktig ett SHA-256 i minst én rad. Ellers er resultatet ikke ok
    (videoid_uten_kobling_til_sha256, blandet_videonokkel).
En rad med nøyaktig én VideoID og ett SHA-256 må stemme med tabellen, eller 1:1
med de andre radene. Ellers er det en inndatafeil (exit 2).

Krevde kilder (--krev-kilde NAVN, kan gjentas): kontrollen er bare så god som
kildene den får. En kilde som er krevd, men ikke gitt eller uten grupper, gjør
resultatet ikke ok. Bruk det for alle kilder som skal inn i et frosset datasett.

Personvern: oppsummeringen har bare tall. Gruppenavn (inspeksjonskoder,
G- og RPT-grupper) skrives bare til komponenter.local.csv og lekkasjer.local.csv,
som er gitignorert. Feilmeldinger viser radnummer og kolonne, ikke verdier.

Exit-koder: 0 ok, 1 lekkasje eller grupper uten split, 2 feil i inndata.

Bruk (Windows):
    python training\\kildelekkasje.py ^
        --koblingstabell C:\\rorinspektor-training\\video_mapping.local.csv ^
        --kilde rapportko=<ny kø>\\report_tk_review_queue.csv ^
        --kilde videobatch=<sti>\\zapit_review_inventory_<tid>.csv ^
        --kilde zapit=<sti>\\zapit_tk_re_review_queue.csv ^
        --kilde frosset=<sti>\\tk_re_group_split_v3_20260819.csv ^
        --kilde server=<datasett>\\split_manifest.csv ^
        --krev-kilde videobatch --krev-kilde zapit --krev-kilde frosset ^
        --krev-kilde server ^
        --fro <serverens split-frø> ^
        --ut C:\\rorinspektor-training\\kildelekkasje_<dato>
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from video_identity import (  # noqa: E402
    SHA256_RE, VIDEO_ID_RE, Koblingstabell, VideoIdentitetFeil, les_csv, les_koblingstabell,
)

SPLITTER = ("train", "val", "test")
# Samme rekkefølge som server/dataset_preparation.py::_group.
GRUPPE_KOLONNER = ("group_id", "inspection_group", "group", "gruppe", "source_file")
VIDEO_KOLONNER = ("video_sha256", "video_id", "media_id", "candidate_video_ids")
BILDE_KOLONNER = ("image_sha256", "source_image_sha256", "sha256")
KODE_KOLONNER = ("inspeksjonskode", "original_group")
GRUPPE_SOM_KODE_RE = re.compile(r"^#?([A-Z]{2}\d{4})$", re.IGNORECASE)
KILDENAVN_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class KildeFeil(ValueError):
    """Inndata kan ikke brukes uten å gjette."""


def inspeksjonskode_fra(verdi: str) -> str | None:
    """Inspeksjonskoden i et gruppenavn, med eller uten # foran, ellers None."""
    m = GRUPPE_SOM_KODE_RE.match(verdi.strip())
    return m.group(1).upper() if m else None


def split_for_group(group: str, seed: int) -> str:
    """Samme formel som server/dataset_preparation.py::split_for_group.

    Kopiert fordi serverfilen er låst og krever PIL. Testen
    test_split_formel_er_lik_serverens kontrollerer at de gir samme svar.
    """
    bucket = int(hashlib.sha256(f"{seed}:{group}".encode("utf-8")).hexdigest(), 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "val"
    return "test"


class _UnionFind:
    def __init__(self) -> None:
        self.forelder: dict[tuple[str, str], tuple[str, str]] = {}

    def legg_til(self, x: tuple[str, str]) -> None:
        self.forelder.setdefault(x, x)

    def finn(self, x: tuple[str, str]) -> tuple[str, str]:
        self.legg_til(x)
        rot = x
        while self.forelder[rot] != rot:
            rot = self.forelder[rot]
        while self.forelder[x] != rot:
            self.forelder[x], x = rot, self.forelder[x]
        return rot

    def slaa_sammen(self, a: tuple[str, str], b: tuple[str, str]) -> None:
        ra, rb = self.finn(a), self.finn(b)
        if ra != rb:
            liten, stor = sorted((ra, rb))
            self.forelder[stor] = liten


@dataclass
class _Gruppe:
    navn: str
    kilder: Counter = field(default_factory=Counter)          # kilde -> rader
    faktiske_splitter: set[str] = field(default_factory=set)
    koblet_via: set[str] = field(default_factory=set)


def _kolonner(felt: list[str], kandidater: tuple[str, ...]) -> list[str]:
    return [k for k in kandidater if k in felt]


def _videonode(verdi: str, per_id: dict[str, str] | None, radnr: int, kolonne: str) -> tuple[str, str]:
    """Videonoden for en verdi: SHA-256 når den er kjent, ellers VideoID.

    `per_id` er VideoID -> SHA-256 fra koblingstabellen, eller None uten tabell.
    En VideoID som ikke kan slås opp, blir stående som VideoID-node. Den kan da
    ikke møte samme video oppgitt som SHA-256 i en annen kilde; det avgjøres i
    kontroller_kilder.
    """
    v = verdi.strip()
    if SHA256_RE.match(v.lower()):
        return ("v", v.lower())
    if VIDEO_ID_RE.match(v.upper()):
        sha = per_id.get(v.upper()) if per_id is not None else None
        return ("v", sha) if sha else ("v", v.upper())
    raise KildeFeil(f"rad {radnr}: {kolonne} er verken VideoID (V-<16 heks>) eller SHA-256")


def _er_videoid_node(node: tuple[str, str]) -> bool:
    return bool(VIDEO_ID_RE.match(node[1]))


def _kontroller_par(vid: str, sha: str, per_id: dict[str, str] | None, tabell_sha_til_id: dict[str, str],
                    laerte_par: dict[str, str], laerte_sha: dict[str, str], hvor: str) -> None:
    """En rad med nøyaktig én VideoID og ett SHA-256 sier at de er samme video.

    Med koblingstabell må paret stemme med den. Uten tabell læres paret, og det
    må stemme 1:1 med parene i de andre radene. Meldingen viser ikke verdiene.
    """
    if per_id is not None:
        if (vid in per_id and per_id[vid] != sha) or (sha in tabell_sha_til_id and tabell_sha_til_id[sha] != vid):
            raise KildeFeil(f"{hvor}: VideoID og SHA-256 i raden stemmer ikke med koblingstabellen")
        return
    if laerte_par.get(vid, sha) != sha or laerte_sha.get(sha, vid) != vid:
        raise KildeFeil(f"{hvor}: VideoID og SHA-256 er ikke 1:1 med de andre radene")
    laerte_par[vid] = sha
    laerte_sha[sha] = vid


def les_kilde(navn: str, sti: Path) -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    """Les én kilde og finn kolonnene. Nekter hvis ingen gruppekolonne finnes."""
    try:
        rader = les_csv(sti, ())
    except VideoIdentitetFeil as exc:
        raise KildeFeil(f"{navn}: {exc}") from exc
    felt = list(rader[0]) if rader else []
    if not rader:
        tekst = sti.read_text(encoding="utf-8-sig").splitlines()
        skille = ";" if tekst and tekst[0].count(";") > tekst[0].count(",") else ","
        felt = next(csv.reader(tekst[:1], delimiter=skille), []) if tekst else []
    kolonner = {
        "gruppe": _kolonner(felt, GRUPPE_KOLONNER),
        "video": _kolonner(felt, VIDEO_KOLONNER),
        "bilde": _kolonner(felt, BILDE_KOLONNER),
        "kode": _kolonner(felt, KODE_KOLONNER),
        "split": ["split"] if "split" in felt else [],
    }
    if not kolonner["gruppe"]:
        raise KildeFeil(f"{navn}: finner ingen gruppekolonne ({', '.join(GRUPPE_KOLONNER)})")
    return rader, kolonner


def kontroller_kilder(kilder: list[tuple[str, Path]], koblingstabell: Koblingstabell | None = None,
                      fro: int | None = None, krevde: tuple[str, ...] | list[str] = ()
                      ) -> tuple[dict, list[dict[str, str]]]:
    """Returner (oppsummering uten navn, detaljrader med gruppenavn).

    `krevde` er kildenavn som må være gitt og ha minst én gruppe.
    """
    if not kilder:
        raise KildeFeil("Minst én kilde må gis")
    navn_brukt = [n for n, _ in kilder]
    if len(set(navn_brukt)) != len(navn_brukt):
        raise KildeFeil("Hver kilde må ha et eget navn")
    for navn in krevde:
        if not KILDENAVN_RE.match(navn):
            raise KildeFeil("Et krevd kildenavn kan bare ha bokstaver, tall, _ og - (maks 40)")

    uf = _UnionFind()
    grupper: dict[str, _Gruppe] = {}
    per_kilde: dict[str, dict] = {}
    per_id = {v.video_id: sha for sha, v in koblingstabell.videoer.items()} if koblingstabell else None
    # VideoID-forekomster som ikke ble oversatt av koblingstabellen: (kilde, VideoID).
    uoversatt: list[tuple[str, str]] = []
    tabell_sha_til_id = {sha: v.video_id for sha, v in koblingstabell.videoer.items()} if koblingstabell else {}
    # Uten koblingstabell: VideoID -> SHA-256 fra rader som har nøyaktig én av hver.
    laerte_par: dict[str, str] = {}
    laerte_sha: dict[str, str] = {}
    har_sha = False

    if koblingstabell:
        for sha, video in koblingstabell.videoer.items():
            uf.legg_til(("v", sha))
            for kode in video.inspeksjoner:
                uf.slaa_sammen(("v", sha), ("k", kode.upper()))

    # Kantene huskes per gruppe for å vise hva som koblet komponenten sammen.
    for kildenavn, sti in kilder:
        rader, kol = les_kilde(kildenavn, sti)
        k_tall: Counter = Counter()
        for radnr, rad in enumerate(rader, start=2):
            k_tall["rader"] += 1
            gruppe = next((rad[k] for k in kol["gruppe"] if rad.get(k)), "")
            if not gruppe:
                k_tall["rader_uten_gruppe"] += 1
                continue
            g = grupper.setdefault(gruppe, _Gruppe(gruppe))
            g.kilder[kildenavn] += 1
            node = ("g", gruppe)
            uf.legg_til(node)

            kode = inspeksjonskode_fra(gruppe)
            if kode:
                uf.slaa_sammen(node, ("k", kode))
                g.koblet_via.add("inspeksjonskode")
            for k in kol["kode"]:
                if rad.get(k):
                    kode = inspeksjonskode_fra(rad[k])
                    if not kode:
                        raise KildeFeil(f"{kildenavn}: rad {radnr}: {k} er ikke en inspeksjonskode")
                    uf.slaa_sammen(node, ("k", kode))
                    g.koblet_via.add("inspeksjonskode")

            har_video = False
            rad_sha: set[str] = set()
            rad_id: set[str] = set()
            for k in kol["video"]:
                for verdi in (rad.get(k) or "").split(";"):
                    if not verdi.strip():
                        continue
                    try:
                        vnode = _videonode(verdi, per_id, radnr, k)
                    except KildeFeil as exc:
                        raise KildeFeil(f"{kildenavn}: {exc}") from exc
                    uf.slaa_sammen(node, vnode)
                    har_video = True
                    v = verdi.strip()
                    if SHA256_RE.match(v.lower()):
                        rad_sha.add(v.lower())
                        har_sha = True
                    else:
                        rad_id.add(v.upper())
                        if _er_videoid_node(vnode):
                            uoversatt.append((kildenavn, v.upper()))
                        else:
                            har_sha = True  # oversatt av koblingstabellen
            if len(rad_sha) == 1 and len(rad_id) == 1:
                _kontroller_par(next(iter(rad_id)), next(iter(rad_sha)), per_id, tabell_sha_til_id,
                                laerte_par, laerte_sha, f"{kildenavn}: rad {radnr}")
            if har_video:
                k_tall["rader_med_video"] += 1
                g.koblet_via.add("video")

            for k in kol["bilde"]:
                verdi = (rad.get(k) or "").strip().lower()
                if not verdi:
                    continue
                if not SHA256_RE.match(verdi):
                    raise KildeFeil(f"{kildenavn}: rad {radnr}: {k} er ikke en SHA-256")
                uf.slaa_sammen(node, ("b", verdi))
                g.koblet_via.add("bilde")

            split = (rad.get("split") or "").strip().lower() if kol["split"] else ""
            if split:
                if split not in SPLITTER:
                    raise KildeFeil(f"{kildenavn}: rad {radnr}: split må være train, val eller test")
                g.faktiske_splitter.add(split)
                k_tall["rader_med_split"] += 1
        per_kilde[kildenavn] = {
            "rader": k_tall["rader"],
            "rader_uten_gruppe": k_tall["rader_uten_gruppe"],
            "rader_med_video": k_tall["rader_med_video"],
            "rader_med_split": k_tall["rader_med_split"],
            "grupper": sum(1 for g in grupper.values() if kildenavn in g.kilder),
            "kolonner": {k: v for k, v in kol.items() if v},
        }

    # Split per gruppe.
    split_av: dict[str, set[str]] = {}
    splitkilde: dict[str, str] = {}
    for navn, g in grupper.items():
        if g.faktiske_splitter:
            split_av[navn], splitkilde[navn] = set(g.faktiske_splitter), "faktisk"
        elif fro is not None:
            split_av[navn], splitkilde[navn] = {split_for_group(navn, fro)}, "forventet"
        else:
            split_av[navn], splitkilde[navn] = set(), "mangler"

    komponent_av: dict[str, tuple[str, str]] = {navn: uf.finn(("g", navn)) for navn in grupper}
    medlemmer: dict[tuple[str, str], list[str]] = defaultdict(list)
    for navn, rot in komponent_av.items():
        medlemmer[rot].append(navn)
    ordnet = sorted(medlemmer.values(), key=lambda gs: min(gs))
    komp_id = {navn: f"K-{i:04d}" for i, gs in enumerate(ordnet, 1) for navn in gs}

    lekk_komp, lekk_grupper, lekk_rader = 0, 0, 0
    lekk_per_kilde: Counter = Counter()
    splittkombinasjoner: Counter = Counter()
    koblet_via: Counter = Counter()
    detaljer: list[dict[str, str]] = []
    storst = max(ordnet, key=lambda gs: (sum(sum(grupper[n].kilder.values()) for n in gs), len(gs)),
                 default=[])
    rader_totalt = sum(sum(g.kilder.values()) for g in grupper.values())
    for gs in ordnet:
        splitter = set().union(*(split_av[n] for n in gs))
        lekk = len(splitter) > 1
        if len(gs) > 1:
            for via in sorted(set().union(*(grupper[n].koblet_via for n in gs))):
                koblet_via[via] += 1
        if lekk:
            lekk_komp += 1
            lekk_grupper += len(gs)
            splittkombinasjoner["+".join(s for s in SPLITTER if s in splitter)] += 1
            for n in gs:
                lekk_rader += sum(grupper[n].kilder.values())
                lekk_per_kilde.update(grupper[n].kilder)
        for n in sorted(gs):
            g = grupper[n]
            detaljer.append({
                "komponent": komp_id[n],
                "gruppe": n,
                "kilder": ";".join(f"{k}:{v}" for k, v in sorted(g.kilder.items())),
                "split": ";".join(s for s in SPLITTER if s in split_av[n]),
                "splitkilde": splitkilde[n],
                "komponent_splitter": ";".join(s for s in SPLITTER if s in splitter),
                "grupper_i_komponent": str(len(gs)),
                "koblet_via": ";".join(sorted(g.koblet_via)),
                "lekkasje": "ja" if lekk else "nei",
            })

    # Med koblingstabell er en ukjent VideoID en video som ikke er verifisert, og den
    # kan ikke kobles til inspeksjonskoden eller til samme video oppgitt som SHA-256.
    # Uten tabell er en VideoID trygg bare når alle kildene bruker VideoID, eller
    # når en rad har vist hvilket SHA-256 den hører til.
    if koblingstabell is not None:
        uten_oppslag = uoversatt
        blandet = False
    else:
        # Uten SHA-256 i noen kilde er det ingenting en VideoID kan gå glipp av.
        uten_oppslag = [(k, v) for k, v in uoversatt if v not in laerte_par] if har_sha else []
        blandet = bool(uten_oppslag)
    videoid_feil = (koblingstabell is not None and bool(uten_oppslag)) or blandet
    for kildenavn in per_kilde:
        per_kilde[kildenavn]["videoid_uten_oppslag"] = sum(1 for k, _ in uten_oppslag if k == kildenavn)

    uten_split = sum(1 for k in splitkilde.values() if k == "mangler")
    rader_uten_gruppe = sum(k["rader_uten_gruppe"] for k in per_kilde.values())
    krevd_mangler = sorted(set(krevde) - set(per_kilde))
    krevd_uten_grupper = sorted(n for n in set(krevde) & set(per_kilde) if per_kilde[n]["grupper"] == 0)
    oppsummering = {
        "kilder": per_kilde,
        "koblingstabell": {"brukt": koblingstabell is not None,
                           "videoer": len(koblingstabell.videoer) if koblingstabell else 0},
        "videoid_ukjent_i_koblingstabell": len(uten_oppslag) if koblingstabell is not None else 0,
        "videoid_uten_kobling_til_sha256": len(uten_oppslag) if koblingstabell is None else 0,
        "blandet_videonokkel": blandet,
        "fro": fro,
        "grupper": len(grupper),
        "grupper_med_faktisk_split": sum(1 for k in splitkilde.values() if k == "faktisk"),
        "grupper_med_forventet_split": sum(1 for k in splitkilde.values() if k == "forventet"),
        "grupper_uten_split": uten_split,
        "grupper_i_flere_faktiske_splitter": sum(1 for g in grupper.values() if len(g.faktiske_splitter) > 1),
        "komponenter": len(ordnet),
        "komponenter_med_flere_grupper": sum(1 for gs in ordnet if len(gs) > 1),
        "komponenter_med_grupper_fra_flere_kilder": sum(
            1 for gs in ordnet if len({k for n in gs for k in grupper[n].kilder}) > 1),
        "komponenter_sammenkoblet_via": dict(sorted(koblet_via.items())),
        "storste_komponent": {
            "grupper": len(storst),
            "rader": sum(sum(grupper[n].kilder.values()) for n in storst),
            "andel_rader": round(sum(sum(grupper[n].kilder.values()) for n in storst) / rader_totalt, 3)
            if rader_totalt else 0.0,
        },
        "lekkasje": {
            "komponenter": lekk_komp,
            "grupper": lekk_grupper,
            "rader": lekk_rader,
            "rader_per_kilde": dict(sorted(lekk_per_kilde.items())),
            "splittkombinasjoner": dict(sorted(splittkombinasjoner.items())),
        },
        "rader_uten_gruppe": rader_uten_gruppe,
        "krevde_kilder": {"krevd": sorted(set(krevde)), "mangler": krevd_mangler,
                          "uten_grupper": krevd_uten_grupper},
        "ok": (lekk_komp == 0 and uten_split == 0 and rader_uten_gruppe == 0
               and not krevd_mangler and not krevd_uten_grupper and not videoid_feil),
        "merk": ("Forventet split forutsetter at gruppenavnet brukes uendret som group_id/inspection_group "
                 "i serveren. En stor komponent betyr at mange grupper må splittes sammen; da kan 70/15/15 "
                 "bli skjev. Gruppenavn står bare i de lokale CSV-filene."),
    }
    return oppsummering, detaljer


DETALJFELT = ["komponent", "gruppe", "kilder", "split", "splitkilde", "komponent_splitter",
              "grupper_i_komponent", "koblet_via", "lekkasje"]


def skriv_resultat(ut: Path, oppsummering: dict, detaljer: list[dict[str, str]]) -> None:
    if ut.exists() and any(ut.iterdir()):
        raise KildeFeil(f"Nekter å overskrive ikke-tom målmappe: {ut}")
    ut.mkdir(parents=True, exist_ok=True)
    for filnavn, rader in (("komponenter.local.csv", detaljer),
                           ("lekkasjer.local.csv", [r for r in detaljer if r["lekkasje"] == "ja"])):
        with (ut / filnavn).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=DETALJFELT)
            writer.writeheader()
            writer.writerows(rader)
    (ut / "kildelekkasje_oppsummering.json").write_text(
        json.dumps(oppsummering, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _kilde_arg(verdi: str) -> tuple[str, Path]:
    if "=" not in verdi:
        raise argparse.ArgumentTypeError("Kilde må gis som NAVN=STI")
    navn, sti = verdi.split("=", 1)
    navn = navn.strip()
    if not KILDENAVN_RE.match(navn):
        raise argparse.ArgumentTypeError("Kildenavnet kan bare ha bokstaver, tall, _ og - (maks 40)")
    return navn, Path(sti.strip().strip('"'))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kilde", type=_kilde_arg, action="append", required=True,
                        help="NAVN=STI til en CSV med gruppekolonne. Gjentas for hver kilde.")
    parser.add_argument("--koblingstabell", type=Path, default=None,
                        help="video_mapping.local.csv: VideoID -> SHA-256 og inspeksjonskoder")
    parser.add_argument("--fro", type=int, default=None,
                        help="Serverens split-frø. Gir forventet split for grupper uten split-kolonne.")
    parser.add_argument("--krev-kilde", action="append", default=[], metavar="NAVN",
                        help="Kilde som må være gitt og ha grupper, ellers ikke ok. Gjentas.")
    parser.add_argument("--ut", type=Path, default=None,
                        help="Ny, tom mappe for oppsummering og lokale detaljfiler")
    args = parser.parse_args(argv)
    try:
        tabell = les_koblingstabell(args.koblingstabell) if args.koblingstabell else None
        oppsummering, detaljer = kontroller_kilder(args.kilde, tabell, args.fro, args.krev_kilde)
        if args.ut:
            skriv_resultat(args.ut, oppsummering, detaljer)
    except (KildeFeil, VideoIdentitetFeil) as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(oppsummering, ensure_ascii=False, indent=2))
    if not oppsummering["ok"]:
        print("IKKE OK: samme video eller inspeksjon står i flere splitter, grupper mangler split, "
              "en krevd kilde mangler, eller en VideoID kan ikke kobles til SHA-256.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
