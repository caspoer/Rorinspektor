"""Datasett-revisjon for Rørinspektør VLM-treningssettet.

Kjøres FØR hver treningskjøring. Måler det som faktisk avgjør om en
finjustering blir bra, og som ingen loss-kurve avslører:

  1. LEKKASJE  — samme bilde, samme inspeksjonsjobb, samme video eller
                 samme adresse på begge sider av splitten. Uten dette
                 måler valideringstapet memorering, ikke generalisering.
  2. VEKTING   — hvor mange ganger hvert UNIKE bilde faktisk opptrer i
                 treningsfilen. Filnavnkollisjoner kan gi enkeltbilder
                 titalls ganger vekten de skulle hatt.
  3. LABELS    — hvor mye informasjon hvert målfelt faktisk bærer.
                 Et felt som er konstant i 95 % av eksemplene lærer
                 modellen å gjenta en konstant, ikke å se.
  4. FORDELING — klassebalanse per split, og andel sterke (ekte rapport)
                 mot svake (mappenivå/antatt normal) labels.

Ingen GPU, ingen tunge avhengigheter. Kun stdlib + valgfritt Pillow.

Bruk:
    python audit_dataset.py --data-dir C:\\rorinspektor-training\\data_v2
    python audit_dataset.py --data-dir ... --findings C:\\rorinspektor-training\\reports_parsed\\findings_with_video.json
    python audit_dataset.py --data-dir ... --hash-images --strict

Exit-kode 1 ved hard feil (lekkasje eller ugyldig JSON) når --strict er satt,
slik at den kan brukes som port i et byggeskript.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from pathlib import Path

# --- Taksonomi ---------------------------------------------------------
# Koder som IKKE er avvik, men posisjonsmarkører brukt til planlegging
# (meter strømpeforing, hvor grenrør må åpnes igjen osv.). Kilde:
# INFO_KODER i distill_reports.py + de faktiske rapporttekstene
# ("Tilkopling", "Retningsendring", "Materialendring").
INFO_KODER = {"LCA", "BDB", "BCA"}

# Task B-rader (rapportskriving) har ingen bilder. De er gyldige eksempler,
# ikke feil, og målet deres er prosa — ikke JSON.
TASKB = "(task b — rapporttekst)"

# Terskler for hva som regnes som en degenerert (informasjonsfattig) label.
DEGENERERT_ANDEL = 0.90   # ett enkelt verdi dekker >= 90 % av eksemplene
LAV_ENTROPI_BITS = 0.50   # eller entropien er under en halv bit


# --- Gruppenøkler ------------------------------------------------------
# En "gruppe" er alt som deler visuelt opphav og derfor MÅ havne på samme
# side av en split. To frames fra samme inspeksjonsjobb er nesten samme
# bilde: samme rør, samme lys, samme kamera, ofte sekunder fra hverandre.

_RE_ZAPIT = re.compile(r"^zapit_(?P<code>.+?)_(?P<job>[A-ZÆØÅ]{2}\d{3,6})_", re.IGNORECASE)
_RE_VIDNORMAL = re.compile(r"^vidnormal_(?P<stem>.+)_\d+\.jpg$", re.IGNORECASE)
# Halen "_<hash>" kom med de kollisjonsfrie filnavnene og er valgfri, slik at
# reserven virker for både gamle og nye datasett.
_RE_REPORT = re.compile(r"^report_(?P<idx>\d+)(?:_[0-9a-f]+)?\.jpg$", re.IGNORECASE)
_RE_NORMAL = re.compile(r"^normal_(?:(?P<split>train|val)_)?(?P<stem>.+)\.jpg$", re.IGNORECASE)
_RE_APP = re.compile(r"^app_(?P<idx>\d+)\.jpg$", re.IGNORECASE)


_RE_ADRESSE = re.compile(r"Adresse:\s*(.+)")


def kilde_av(filnavn: str) -> str:
    """Hvilken datakilde bildet kommer fra — avgjør labelkvalitet."""
    if filnavn == TASKB:
        return "taskb"
    for prefiks in ("vidnormal", "zapit", "report", "normal", "app"):
        if filnavn.startswith(prefiks + "_"):
            return prefiks
    return "ukjent"


def normaliser_adresse(s: str) -> str:
    """Speiler normaliser() i prepare_dataset_v3.py — MÅ gjøre det, ellers
    grupperer revisjonen annerledes enn splitten faktisk ble gjort og gir
    enten falsk trygghet eller falsk alarm.

    Fjerner " (N)"-suffikset fra duplikatnedlastinger ("Hansteens gate 12A"
    og "Hansteens gate 12A (1)" er samme inspeksjon), folder til ASCII og
    senker til små bokstaver."""
    t = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    t = re.sub(r"\s*\(\d+\)\s*$", "", t)
    return re.sub(r"[^a-z0-9]", "", t.lower())


def les_gruppekart(data_dir: Path) -> dict[str, str]:
    """grupper.json fra prepare_dataset_v3.py: filnavn -> gruppenøkkel.

    Dette er det autoritative gruppesvaret, fordi det er nøkkelen splitten
    faktisk ble gjort på. Mangler fila, faller vi tilbake til å gjette ut av
    filnavn — se advarselen i gruppe_av()."""
    sti = data_dir / "grupper.json"
    if not sti.exists():
        return {}
    rå = json.loads(sti.read_text(encoding="utf-8"))
    return {k: (v["gruppe"] if isinstance(v, dict) else v) for k, v in rå.items()}


def gruppe_av(filnavn: str, report_adresse: dict[str, str],
              gruppekart: dict[str, str] | None = None) -> str:
    """Gruppenøkkel for lekkasjesjekk og gruppert splitting.

    `gruppekart` er grupper.json skrevet av prepare_dataset_v3.py: det
    AUTORITATIVE svaret, fordi det er samme nøkkel splitten faktisk ble gjort
    på. Finnes den, brukes den, og resten av denne funksjonen er bare reserve.

    Hvorfor reserven ikke holder alene — MÅLT 17.08.2026: da filnavnene ble
    kollisjonsfrie sluttet de å matche regexene under. "zapit_BAB_05b1b312.jpg"
    inneholder ikke lenger jobb-ID-en i det hele tatt, og
    "report_0000_afc8f3ae.jpg" har en hale `_RE_REPORT` ikke ventet. 3 935 av
    5 309 bilder (74 %) falt til "ugruppert:" — én gruppe hver — og da kan en
    lekkasjesjekk per definisjon aldri finne lekkasje. Den fant følgelig ikke
    at Nordbergveien 115 lå i både train og test.

    report_adresse: {indeks -> adresse} fra findings_with_video.json, brukt av
    reserven når gruppekartet mangler.
    """
    if gruppekart:
        g = gruppekart.get(filnavn)
        if g:
            return g

    if filnavn == TASKB:
        return TASKB  # overstyres av kalleren, som kjenner prompten

    m = _RE_ZAPIT.match(filnavn)
    if m:
        # Inspeksjonsjobb-ID (AM6018, ML3786, ...) = ett oppdrag = ett rør.
        return f"zapit-jobb:{m.group('job').upper()}"

    m = _RE_VIDNORMAL.match(filnavn)
    if m:
        return f"video:{m.group('stem')}"

    m = _RE_REPORT.match(filnavn)
    if m:
        adr = report_adresse.get(m.group("idx"))
        return f"adresse:{normaliser_adresse(adr)}" if adr else f"rapportbilde:{filnavn}"

    m = _RE_NORMAL.match(filnavn)
    if m:
        return f"normal:{filnavn}"

    m = _RE_APP.match(filnavn)
    if m:
        return f"app:{filnavn}"

    return f"ugruppert:{filnavn}"


# --- Innlasting --------------------------------------------------------
def les_jsonl(sti: Path) -> list[dict]:
    rader = []
    with open(sti, encoding="utf-8") as f:
        for linjenr, linje in enumerate(f, 1):
            linje = linje.strip()
            if not linje:
                continue
            try:
                rader.append(json.loads(linje))
            except json.JSONDecodeError as e:
                raise SystemExit(f"FEIL: {sti}:{linjenr} er ikke gyldig JSON: {e}")
    return rader


def les_report_adresser(findings_sti: Path | None) -> dict[str, str]:
    """Bygg {report_XXXX.jpg -> adresse}.

    Indekseringen MÅ speile prepare_dataset.build_report_examples: den
    bruker enumerate-indeksen over HELE findings-lista som filnavn, også
    for funn den senere hopper over. Derfor teller vi likt her.
    """
    if not findings_sti or not findings_sti.exists():
        return {}
    funn = json.loads(findings_sti.read_text(encoding="utf-8"))
    # Nøkkelen er INDEKSEN som streng, ikke et rekonstruert filnavn. Filnavnet
    # har fått en hash-hale siden denne funksjonen ble skrevet, og oppslaget
    # bommet da på samtlige 110 rapportbilder uten å si fra.
    return {f"{i:04d}": f.get("address", "?") for i, f in enumerate(funn)}


def mål_av(rad: dict) -> tuple[list[dict], str | None]:
    """Returner (observasjoner, feilmelding)."""
    try:
        tekst = rad["messages"][1]["content"]
    except (KeyError, IndexError, TypeError):
        return [], "mangler assistant-melding"
    try:
        d = json.loads(tekst)
    except json.JSONDecodeError as e:
        return [], f"ugyldig JSON i målet: {e}"
    obs = d.get("observasjoner")
    if not isinstance(obs, list):
        return [], "'observasjoner' mangler eller er ikke en liste"
    return obs, None


def bildenavn_av(rad: dict) -> str | None:
    bilder = rad.get("images") or []
    return os.path.basename(bilder[0]) if bilder else None


# --- Målinger ----------------------------------------------------------
def entropi(teller: collections.Counter) -> float:
    """Shannon-entropi i bits. 0 = alltid samme verdi = null informasjon."""
    n = sum(teller.values())
    if n == 0:
        return 0.0
    return -sum((c / n) * math.log2(c / n) for c in teller.values() if c)


class Split:
    """Én split (train/val/test) med alt vi trenger å vite om den."""

    def __init__(self, navn: str, rader: list[dict], report_adresse: dict[str, str],
                 gruppekart: dict[str, str] | None = None):
        self.navn = navn
        self.rader = rader
        self.gruppekart = gruppekart or {}
        self.feil: list[str] = []

        self.vekt = collections.Counter()          # filnavn -> antall rader
        self.kilde = collections.Counter()         # kilde -> antall rader
        self.grupper: set[str] = set()
        self.gruppe_av_fil: dict[str, str] = {}
        self.kode = collections.Counter()
        self.grad = collections.Counter()
        self.klokke = collections.Counter()
        self.confidence = collections.Counter()
        self.nøkkelsett = collections.Counter()
        self.obs_per_bilde = collections.Counter()
        self.taskb_grupper: set[str] = set()
        self.felt_finnes = collections.Counter()
        self.merknad_ikke_tom = 0
        self.merknad_med_kommentar = 0
        self.tomme_mål = 0

        # Fritekst som ikke kan utledes av bildet alene — operatørens egne
        # notater ("rør fra vask i kjelleren"). Trenes modellen på dette,
        # lærer den å dikte. Vi flagger alt etter det siste strukturerte
        # feltet (Kl .../Gradering .../Type: ...).
        kommentar_re = re.compile(
            r"(Kl\s*[\d,\-\s]+|Gradering\s*\d|Type:\s*[^,]+|Retning:\s*[^,]+)\s*(?P<hale>[a-zæøåA-ZÆØÅ][^,]{4,})$"
        )

        self.n_taskb = 0
        for rad in rader:
            navn_fil = bildenavn_av(rad)
            if not navn_fil:
                # Task B: funnliste inn, rapportprosa ut. Grupperes på
                # adressen prompten gjelder, slik at en testadresse ikke
                # kan lekke inn gjennom rapportteksten sin.
                self.n_taskb += 1
                navn_fil = TASKB
                self.vekt[navn_fil] += 1
                self.kilde["taskb"] += 1
                bruker = rad["messages"][0]["content"]
                m = _RE_ADRESSE.search(bruker)
                g = (f"adresse:{normaliser_adresse(m.group(1).strip())}" if m
                     else f"syntetisk:{hashlib.md5(bruker.encode()).hexdigest()[:8]}")
                self.grupper.add(g)
                self.gruppe_av_fil.setdefault(navn_fil, g)
                self.taskb_grupper.add(g)
                continue
            self.vekt[navn_fil] += 1
            self.kilde[kilde_av(navn_fil)] += 1
            g = gruppe_av(navn_fil, report_adresse, self.gruppekart)
            self.grupper.add(g)
            self.gruppe_av_fil[navn_fil] = g

            obs, feil = mål_av(rad)
            if feil:
                self.feil.append(f"{navn_fil}: {feil}")
                continue
            self.obs_per_bilde[len(obs)] += 1
            if not obs:
                self.tomme_mål += 1
            maskert = set(rad.get("masker_felt") or [])
            for o in obs:
                self.nøkkelsett[tuple(sorted(o.keys()))] += 1
                self.kode[o.get("kode")] += 1
                # Et felt som maskeres ut av tapet trenes ikke på, og skal
                # ikke telles som om modellen lærte konstanten.
                for felt, teller in (("grad", self.grad), ("klokke", self.klokke),
                                     ("confidence", self.confidence)):
                    if felt not in o or felt in maskert:
                        continue
                    self.felt_finnes[felt] += 1
                    teller[o.get(felt)] += 1
                m = (o.get("merknad") or "").strip()
                if m:
                    self.merknad_ikke_tom += 1
                    if kommentar_re.search(m):
                        self.merknad_med_kommentar += 1

    @property
    def n_rader(self) -> int:
        return len(self.rader)

    @property
    def n_unike(self) -> int:
        return len(self.vekt)

    @property
    def n_avvik(self) -> int:
        return sum(c for k, c in self.kode.items() if k not in INFO_KODER)

    @property
    def n_info(self) -> int:
        return sum(c for k, c in self.kode.items() if k in INFO_KODER)


# --- Rapportering ------------------------------------------------------
def skriv_oversikt(splits: list[Split]) -> None:
    print("\n" + "=" * 78)
    print("1. OVERSIKT")
    print("=" * 78)
    hode = f"{'split':<8}{'rader':>8}{'unike bilder':>15}{'grupper':>10}{'tomme mål':>12}{'avvik':>8}{'info':>7}"
    print(hode)
    print("-" * len(hode))
    for s in splits:
        print(f"{s.navn:<8}{s.n_rader:>8}{s.n_unike:>15}{len(s.grupper):>10}"
              f"{s.tomme_mål:>12}{s.n_avvik:>8}{s.n_info:>7}")
    print("\n  'grupper' = antall uavhengige visuelle opphav (inspeksjonsjobb,")
    print("  video eller adresse). Det er DETTE tallet som setter taket for hvor")
    print("  mye modellen kan generalisere — ikke antall bilder.")


def skriv_kilder(splits: list[Split]) -> None:
    print("\n" + "=" * 78)
    print("2. KILDER OG LABELKVALITET")
    print("=" * 78)
    styrke = {
        "report": "STERK   — ekte kode/grad/klokke fra godkjent PDF-rapport",
        "app":    "MIDDELS — bekreftet av operatør i appen",
        "zapit":  "SVAK    — mappenivå-label, grad/klokke er oppdiktet",
        "normal": "SVAK    — antatt avviksfri",
        "vidnormal": "SVÆRT SVAK — tilfeldig frame antatt avviksfri, aldri verifisert",
    }
    for s in splits:
        print(f"\n  [{s.navn}]")
        for kilde, antall in s.kilde.most_common():
            andel = 100 * antall / max(1, s.n_rader)
            print(f"    {kilde:<11} {antall:>6} rader ({andel:5.1f} %)  {styrke.get(kilde, '?')}")
        sterke = s.kilde.get("report", 0) + s.kilde.get("app", 0)
        print(f"    -> andel STERKT merkede rader: {100 * sterke / max(1, s.n_rader):.1f} %")


def skriv_vekting(splits: list[Split]) -> list[str]:
    print("\n" + "=" * 78)
    print("3. FAKTISK VEKTING PER UNIKE BILDE")
    print("=" * 78)
    advarsler = []
    for s in splits:
        bildevekt = {n: c for n, c in s.vekt.items() if n != TASKB}
        vekter = collections.Counter(bildevekt.values())
        print(f"\n  [{s.navn}] gjentakelser -> antall unike bilder:")
        for v, n in sorted(vekter.items()):
            print(f"    x{v:<4} {n:>6} bilder")
        maks = max(bildevekt.values(), default=0)
        if maks > 1:
            verste = collections.Counter(bildevekt).most_common(3)
            median = sorted(bildevekt.values())[len(bildevekt) // 2]
            if maks >= 4 * max(1, median):
                advarsler.append(
                    f"[{s.navn}] ett enkelt bilde har {maks}x vekt mot median {median}x "
                    f"(tilsiktet oversampling ELLER filnavnkollisjon — sammenlign med "
                    f"oversamplings-utskriften) — "
                    f"verst: {', '.join(f'{n} ({c}x)' for n, c in verste)}"
                )
                print(f"    MERK: {maks}x mot median {median}x. To mulige årsaker,")
                print("    med helt ulik alvorlighet:")
                print("      1) TILSIKTET oversampling av sjeldne klasser. Sjekk mot")
                print("         oversamplings-utskriften fra prepare_dataset — stemmer")
                print("         faktorene overens, er dette som det skal være.")
                print("      2) FILNAVNKOLLISJON: flere kilder skriver til samme filnavn,")
                print("         filen overskrives, og alle radene peker på det ene")
                print("         gjenværende bildet. Da er vektingen utilsiktet.")
    return advarsler


def skriv_labelfelt(splits: list[Split]) -> list[str]:
    print("\n" + "=" * 78)
    print("4. INFORMASJONSINNHOLD I MÅLFELTENE")
    print("=" * 78)
    advarsler = []
    for s in splits:
        print(f"\n  [{s.navn}] {sum(s.kode.values())} observasjoner")
        for felt, teller in (("kode", s.kode), ("grad", s.grad),
                             ("klokke", s.klokke), ("confidence", s.confidence)):
            n = sum(teller.values())
            if n == 0:
                continue
            topp, topp_n = teller.most_common(1)[0]
            andel = topp_n / n
            h = entropi(teller)
            flagg = ""
            if andel >= DEGENERERT_ANDEL or h < LAV_ENTROPI_BITS:
                flagg = "  <-- DEGENERERT"
                if s.navn == "train":
                    advarsler.append(
                        f"[train] feltet '{felt}' er {topp!r} i {100 * andel:.1f} % av "
                        f"observasjonene (entropi {h:.2f} bits) — modellen lærer en konstant"
                    )
            print(f"    {felt:<11} {len(teller):>3} verdier | entropi {h:5.2f} bits | "
                  f"vanligst {str(topp):<6} {100 * andel:5.1f} %{flagg}")
        if s.merknad_ikke_tom:
            andel_k = 100 * s.merknad_med_kommentar / s.merknad_ikke_tom
            print(f"    merknad     {s.merknad_ikke_tom} ikke-tomme, hvorav {s.merknad_med_kommentar} "
                  f"({andel_k:.0f} %) har fritekst som ikke kan utledes av bildet")
            if s.navn == "train" and s.merknad_med_kommentar:
                advarsler.append(
                    f"[train] {s.merknad_med_kommentar} merknader inneholder operatørkommentarer "
                    f"('rør fra vask i kjelleren' o.l.) som er umulige å se i bildet — "
                    f"dette trener modellen til å dikte"
                )
        if len(s.nøkkelsett) > 1:
            print(f"    ADVARSEL: {len(s.nøkkelsett)} ulike nøkkelsett i observasjonene "
                  f"(variabelt skjema gir ustabil JSON):")
            for ns, c in s.nøkkelsett.most_common(5):
                print(f"      {c:>6}  {list(ns)}")
    return advarsler


def skriv_fordeling(splits: list[Split]) -> list[str]:
    print("\n" + "=" * 78)
    print("5. KLASSEFORDELING")
    print("=" * 78)
    alle_koder = sorted({k for s in splits for k in s.kode if k}, )
    kolonner = "".join(f"{s.navn:>12}" for s in splits)
    print(f"\n  {'kode':<8}{'type':<7}{kolonner}")
    print("  " + "-" * (15 + 12 * len(splits)))
    for kode in sorted(alle_koder, key=lambda k: -splits[0].kode.get(k, 0)):
        typ = "INFO" if kode in INFO_KODER else "avvik"
        rad = "".join(f"{s.kode.get(kode, 0):>12}" for s in splits)
        print(f"  {kode:<8}{typ:<7}{rad}")

    advarsler = []
    tr = splits[0]
    mangler = [k for s in splits[1:] for k in alle_koder if s.kode.get(k, 0) == 0]
    if mangler:
        advarsler.append(
            f"klasser uten eksempler i minst én evalueringssplit: {sorted(set(mangler))} — "
            f"presisjon/gjenkall kan ikke måles for disse"
        )
    har_type = any("type" in ns for ns in tr.nøkkelsett)
    if tr.n_info and tr.tomme_mål and not har_type:
        advarsler.append(
            f"[train] {tr.n_info} observasjoner er INFO-koder ({', '.join(sorted(INFO_KODER))}) "
            f"merket som avvik, samtidig som {tr.tomme_mål} rader sier 'ingen avvik'. "
            f"Tilkoblinger, retningsendringer og materialendringer finnes i nesten enhver "
            f"videosekvens — de samme visuelle trekkene får da to motstridende fasitsvar. "
            f"Skjemaet mangler et 'type'-felt som kunne skilt dem."
        )
    elif tr.n_info and tr.kilde.get("vidnormal"):
        advarsler.append(
            f"[train] skjemaet skiller avvik fra info, men {tr.kilde['vidnormal']} 'antatt "
            f"normale' videoframes er fortsatt aldri verifisert. En tilfeldig frame inneholder "
            f"ofte en tilkopling eller skjøt, så noen av dem er trolig feilmerket som tomme."
        )
    return advarsler


def sjekk_gruppedekning(splits: list[Split], maks_ugruppert: float = 0.10) -> list[str]:
    """Er grupperingen i det hele tatt i funksjon?

    Havner hvert bilde i sin egen gruppe, kan lekkasjesjekken over aldri
    finne noe — den sammenlikner grupper, og to grupper med hvert sitt navn
    overlapper aldri. Det er ikke «ingen lekkasje», det er ingen måling.

    Dette skjedde: 74 % av bildene falt til "ugruppert:" fordi filnavnene
    hadde endret form siden regexene ble skrevet, og revisjonen meldte grønt
    mens train og test faktisk delte byte-identiske bilder. En sjekk som
    ikke kan feile er ikke en sjekk.
    """
    print("\n" + "=" * 78)
    print("7. ER GRUPPERINGEN I FUNKSJON?")
    print("=" * 78)
    feil = []
    for sp in splits:
        filer = [n for n in sp.gruppe_av_fil if n != TASKB]
        if not filer:
            continue
        ugruppert = [n for n in filer
                     if sp.gruppe_av_fil[n].startswith(("ugruppert:", "rapportbilde:"))]
        andel = len(ugruppert) / len(filer)
        n_grupper = len({sp.gruppe_av_fil[n] for n in filer})
        print(f"  {sp.navn:<6} {len(filer):>5} bilder -> {n_grupper:>5} grupper "
              f"({len(filer) / max(1, n_grupper):.1f} bilder/gruppe), "
              f"ugruppert: {len(ugruppert)} ({100 * andel:.1f} %)")
        if ugruppert:
            print(f"         f.eks. {sorted(ugruppert)[:3]}")
        if andel > maks_ugruppert:
            feil.append(
                f"[{sp.navn}] {100 * andel:.0f} % av bildene er ugrupperte — "
                f"lekkasjesjekken måler ingenting for dem. Mangler grupper.json, "
                f"eller har filnavnene endret form?")
    if not feil:
        print("\n  OK: grupperingen dekker bildene, så lekkasjesjekken kan faktisk feile.")
    return feil


def skriv_lekkasje(splits: list[Split], har_adresser: bool) -> list[str]:
    print("\n" + "=" * 78)
    print("6. LEKKASJE MELLOM SPLITTENE")
    print("=" * 78)
    feil = []
    for i, a in enumerate(splits):
        for b in splits[i + 1:]:
            # TASKB er en plassholder alle Task B-rader deler, ikke en fil.
            fil_overlapp = (set(a.vekt) & set(b.vekt)) - {TASKB}
            gruppe_overlapp = a.grupper & b.grupper
            print(f"\n  {a.navn} <-> {b.navn}")
            print(f"    identiske filnavn:        {len(fil_overlapp)}")
            if fil_overlapp:
                print(f"      f.eks. {sorted(fil_overlapp)[:3]}")
            print(f"    delte grupper:            {len(gruppe_overlapp)} "
                  f"(av {len(a.grupper)} i {a.navn} / {len(b.grupper)} i {b.navn})")
            berørt = sum(c for n, c in b.vekt.items() if b.gruppe_av_fil.get(n) in gruppe_overlapp)
            andel = 100 * berørt / max(1, b.n_rader)
            print(f"    {b.navn}-rader fra en gruppe som også finnes i {a.navn}: "
                  f"{berørt} ({andel:.1f} %)")
            if fil_overlapp:
                feil.append(f"{len(fil_overlapp)} identiske bildefiler i både {a.navn} og {b.navn}")
            if andel >= 20:
                feil.append(
                    f"{andel:.0f} % av {b.navn} deler visuelt opphav med {a.navn} "
                    f"({len(gruppe_overlapp)} felles grupper) — tallene fra {b.navn} måler "
                    f"memorering, ikke generalisering"
                )
    if not har_adresser:
        print("\n  MERK: --findings ble ikke oppgitt, så rapportbilder er gruppert per")
        print("  bilde og ikke per adresse. Adresse-lekkasje kan derfor IKKE utelukkes.")
    return feil


def skriv_bildehasher(data_dir: Path, splits: list[Split]) -> list[str]:
    """Fanger identisk bildeinnhold under ulike filnavn."""
    print("\n" + "=" * 78)
    print("7. IDENTISK BILDEINNHOLD (md5)")
    print("=" * 78)
    bilde_dir = data_dir / "images"
    if not bilde_dir.exists():
        print(f"  Hopper over — fant ikke {bilde_dir}")
        return []

    hash_til = collections.defaultdict(set)   # md5 -> {(split, filnavn)}
    manglende = 0
    for s in splits:
        for navn in s.vekt:
            if navn == TASKB:
                continue
            p = bilde_dir / navn
            if not p.exists():
                manglende += 1
                continue
            h = hashlib.md5(p.read_bytes()).hexdigest()
            hash_til[h].add((s.navn, navn))

    if manglende:
        print(f"  ADVARSEL: {manglende} bilder referert i jsonl finnes ikke på disk.")

    kryss = [v for v in hash_til.values() if len({sp for sp, _ in v}) > 1]
    dubletter = [v for v in hash_til.values() if len(v) > 1]
    print(f"  unike bildeinnhold: {len(hash_til)}")
    print(f"  filnavn som deler innhold med et annet filnavn: {sum(len(v) for v in dubletter)}")
    print(f"  bildeinnhold som opptrer i MER ENN ÉN split: {len(kryss)}")
    feil = []
    if kryss:
        for v in list(kryss)[:5]:
            print(f"    {sorted(v)}")
        feil.append(f"{len(kryss)} bilder med identisk innhold finnes i flere splitter")
    if manglende:
        feil.append(f"{manglende} refererte bilder mangler på disk")
    return feil


# --- Hovedprogram ------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, type=Path,
                    help="Mappe med vlm_sft.jsonl / vlm_val.jsonl / (vlm_test.jsonl)")
    ap.add_argument("--train", default="vlm_sft.jsonl")
    ap.add_argument("--val", default="vlm_val.jsonl")
    ap.add_argument("--test", default="vlm_test.jsonl")
    ap.add_argument("--findings", type=Path, default=None,
                    help="findings_with_video.json — kreves for å oppdage adresse-lekkasje "
                         "mellom rapportbilder")
    ap.add_argument("--hash-images", action="store_true",
                    help="md5-hash alle bilder for å finne identisk innhold under ulike navn "
                         "(tregere, leser hele bildemappen)")
    ap.add_argument("--strict", action="store_true",
                    help="avslutt med kode 1 hvis det finnes lekkasje eller ugyldige mål")
    args = ap.parse_args()

    gruppekart = les_gruppekart(args.data_dir)
    if gruppekart:
        print(f"Leste gruppekart for {len(gruppekart)} eksempler fra "
              f"{args.data_dir / 'grupper.json'} (autoritativt).")
    else:
        print(f"MERK: fant ingen grupper.json i {args.data_dir} — grupper utledes av "
              "filnavn, som er upålitelig. Bygg datasettet på nytt med "
              "prepare_dataset_v3.py for å få den.")

    report_adresse = les_report_adresser(args.findings)
    if report_adresse:
        print(f"Leste {len(report_adresse)} rapportfunn -> "
              f"{len(set(report_adresse.values()))} unike adresser fra {args.findings}")

    splits: list[Split] = []
    for navn, filnavn in (("train", args.train), ("val", args.val), ("test", args.test)):
        sti = args.data_dir / filnavn
        if not sti.exists():
            if navn == "test":
                print(f"MERK: fant ingen testsplit ({sti}). Uten et testsett finnes det "
                      f"ingen tall du kan vise en kunde.")
            else:
                raise SystemExit(f"FEIL: fant ikke {sti}")
            continue
        splits.append(Split(navn, les_jsonl(sti), report_adresse, gruppekart))

    print(f"\nRevisjon av {args.data_dir}")

    skriv_oversikt(splits)
    skriv_kilder(splits)
    advarsler = []
    advarsler += skriv_vekting(splits)
    advarsler += skriv_labelfelt(splits)
    advarsler += skriv_fordeling(splits)
    harde_feil = skriv_lekkasje(splits, har_adresser=bool(report_adresse))
    harde_feil += sjekk_gruppedekning(splits)
    if args.hash_images:
        harde_feil += skriv_bildehasher(args.data_dir, splits)

    for s in splits:
        if s.feil:
            harde_feil.append(f"[{s.navn}] {len(s.feil)} rader med ugyldig mål "
                              f"(første: {s.feil[0]})")

    print("\n" + "=" * 78)
    print("SAMMENDRAG")
    print("=" * 78)
    if harde_feil:
        print(f"\n  {len(harde_feil)} HARDE FEIL — disse ugyldiggjør målingene dine:")
        for f in harde_feil:
            print(f"    * {f}")
    if advarsler:
        print(f"\n  {len(advarsler)} ADVARSLER — disse begrenser hvor god modellen kan bli:")
        for a in advarsler:
            print(f"    * {a}")
    if not harde_feil and not advarsler:
        print("\n  Ingen funn. Datasettet er klart for trening.")

    if args.strict and harde_feil:
        print("\n  --strict: avslutter med feilkode.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
