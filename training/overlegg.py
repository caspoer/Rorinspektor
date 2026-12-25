"""Les DVR-overlegget i et inspeksjonsbilde.

Overlegget er tekst brent inn i bildet av opptakeren, med fast plassering.
Det inneholder mer enn meterstanden:

    2026-08-11    32,90 M    15:13:07        <- dato, posisjon, klokkeslett
    1,3 bar   8°n   326°r                    <- trykk, fall, KAMERAROTASJON

Dette er OCR, ikke maskinlæring. Verdiene står der; de skal leses, ikke
gjettes. En modell som gjetter meterstanden vil ta feil, og feilen vil se
helt riktig ut i rapporten.

ROTASJONEN ER IKKE VALGFRI. Et avvik som ligger på klokka 12 i bildet
ligger et helt annet sted i røret hvis kamerahodet er rotert 326 grader.
Uten korreksjonen blir klokkeslettet feil på de fleste bildene.

Verifisert mot 30 rapportbilder med kjent fasit: der teksten er hvit
leses meterstanden korrekt hver gang. Gule overlegg (eldre DVR-modeller)
krever egen kanalbehandling — derav `_kandidatbilder`.

Krever tesseract:
    Windows: https://github.com/UB-Mannheim/tesseract/wiki
             legg til i PATH, eller sett pytesseract.pytesseract.tesseract_cmd
    Linux:   apt install tesseract-ocr
    pip install pytesseract opencv-python
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import cv2
import numpy as np
import pytesseract

# Meterstand: "32,90 M", "0.70 m", "+024.5m". Komma og punktum om hverandre,
# og noen DVR-er setter fortegn og pil foran/bak.
_RE_METER = re.compile(r"[+-]?\s*(\d{1,3})\s*[.,]\s*(\d{1,2})\s*m\b", re.I)
# Rotasjon og fall: "326°r", "-7°n". Tesseract leser grad-tegnet ustabilt,
# så vi godtar at det mangler helt.
_RE_ROT = re.compile(r"(-?\d{1,3})\s*°?\s*r\b", re.I)
_RE_FALL = re.compile(r"(-?\d{1,3})\s*°?\s*n\b", re.I)
_RE_DATO = re.compile(r"(?<!\d)(\d{4}|\d{2})([-./])(\d{2})\2(\d{4}|\d{2}(?!\d))")
_RE_TID = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})")


@dataclass
class Overlegg:
    """Det som faktisk sto i bildet. None = ikke lest, ikke 0."""
    posisjon_m: float | None = None
    rotasjon_grader: int | None = None
    fall_grader: int | None = None
    dato: str | None = None
    tid: str | None = None
    raatekst: str = ""

    @property
    def har_posisjon(self) -> bool:
        return self.posisjon_m is not None


def _kandidatbilder(bgr: np.ndarray):
    """Flere forbehandlinger av samme utsnitt, prøvd i tur og orden.

    Overleggene varierer mellom DVR-modeller: hvit tekst på mørk bakgrunn,
    gul tekst, og noen med halvgjennomsiktig boks bak. Målt: gul tekst gir
    null treff på gråtoner (2 av 12 bilder i testen), fordi gult og lyst rør
    havner på samme gråverdi. Blåkanalen skiller dem — gult har lav blå,
    lyst rør har høy.
    """
    graa = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blaa = bgr[:, :, 0]
    yield graa
    yield cv2.threshold(graa, 180, 255, cv2.THRESH_BINARY)[1]
    yield cv2.threshold(blaa, 90, 255, cv2.THRESH_BINARY_INV)[1]   # gul tekst
    yield cv2.bitwise_not(cv2.threshold(graa, 100, 255, cv2.THRESH_BINARY)[1])


# Vanlige installasjonsstier på Windows. pip install pytesseract gir bare
# Python-innpakningen; selve tesseract.exe må installeres for seg.
_WINDOWS_STIER = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


def sjekk_tesseract() -> str:
    """Slå fast at tesseract.exe finnes, og si tydelig fra hvis ikke.

    Uten denne sjekken svelger _ocr feilen, alle bilder gir tom streng, og
    en manglende installasjon ser ut som om OCR-en ikke klarer å lese
    bildene. Det er en konfigurasjonsfeil forkledd som et datafunn — den
    typen som koster en ettermiddag.
    """
    import shutil

    if shutil.which("tesseract") is None:
        for sti in _WINDOWS_STIER:
            if Path(sti).exists():
                pytesseract.pytesseract.tesseract_cmd = sti
                break
    try:
        return str(pytesseract.get_tesseract_version())
    except Exception as e:
        raise SystemExit(
            "FEIL: finner ikke tesseract.exe.\n"
            "  `pip install pytesseract` gir bare Python-innpakningen — selve\n"
            "  programmet må installeres for seg:\n"
            "    https://github.com/UB-Mannheim/tesseract/wiki\n"
            "  Huk av for 'Add to PATH' under installasjonen, eller sett stien\n"
            "  manuelt i overlegg.py (_WINDOWS_STIER).\n"
            f"  Underliggende feil: {e}"
        )


def finn_dato(tekst: str) -> tuple[str, date] | None:
    """(datoteksten, datoen) når teksten har nøyaktig én gyldig dato, ellers None.

    Tosifret år regnes som 20xx i rekkefølgen dag.måned.år, som i
    build_report_tk_candidates.normaliser_dato.
    """
    funnet: dict[date, str] = {}
    for m in _RE_DATO.finditer(tekst):
        a, _, b, c = m.groups()
        if len(a) == 4 and len(c) != 2:
            continue
        aar, dag = (a, c) if len(a) == 4 else (c, a)
        try:
            verdi = date(int(aar) + (2000 if len(aar) == 2 else 0), int(b), int(dag))
        except ValueError:
            continue
        if 2000 <= verdi.year <= 2100:
            funnet.setdefault(verdi, m.group(0))
    if len(funnet) != 1:
        return None
    verdi, raatekst = next(iter(funnet.items()))
    return raatekst, verdi


def _les_dato(tekster: Iterable[str]) -> str | None:
    """Dato fra OCR av toppbåndet, med gråtonebildet først.

    Gråtonebildet avgjør når det har en lesbar dato. Ellers må alle de andre
    forbehandlingene som gir en dato, gi samme dato. Uenighet betyr uleselig:
    en feillest dato kan avvise riktig video.
    """
    it = iter(tekster)
    if treff := finn_dato(next(it, "")):
        return treff[0]
    andre = [treff for tekst in it if (treff := finn_dato(tekst))]
    return andre[0][0] if len({verdi for _raa, verdi in andre}) == 1 else None


def _ocr(bilde: np.ndarray, config: str) -> str:
    """Kjør tesseract. Uleselig frame -> tom streng; manglende installasjon
    -> hard feil, fanget av sjekk_tesseract() før kjøringen starter."""
    try:
        return pytesseract.image_to_string(bilde, config=config)
    except Exception:
        return ""


def _skaler(bilde: np.ndarray, mål_høyde: int = 120) -> np.ndarray:
    """Tesseract er merkbart bedre på stor tekst. Overleggsbåndet er tynt."""
    h = bilde.shape[0]
    if h >= mål_høyde:
        return bilde
    f = mål_høyde / h
    return cv2.resize(bilde, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)


def _les_bilde_unicode(sti: Path) -> np.ndarray | None:
    """Unicode-sikker bildeinnlesing.

    MÅLT 20.08.2026, kjøring av reparer_kobling.py mot ekte data: 57 av 344
    bilder feilet med "can't open/read file: check file path/integrity" —
    ALLE i adressemapper med æ/ø/å i navnet.
    17 av 50 adressemapper i datasettet har slike tegn. Filene finnes og er
    gyldige - bekreftet ved å liste mappene direkte.

    Årsaken er en kjent OpenCV-begrensning på Windows: cv2.imread() bruker
    et smalt (ANSI) filbane-API internt og feiler stille på enhver sti med
    tegn utenfor ASCII, uavhengig av om filen finnes. np.fromfile() bruker
    derimot Windows' brede (Unicode) API, og cv2.imdecode() dekoder deretter
    byte-bufferet uten å røre filsystemet igjen.
    """
    try:
        data = np.fromfile(str(sti), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def les_overlegg(sti_eller_bilde, båndhøyde: float = 0.14) -> Overlegg:
    """Les overlegget øverst i bildet.

    båndhøyde: andel av bildehøyden som beskjæres bort fra toppen og OCR-es.
    Måles fra toppen fordi alle DVR-modellene i datasettet legger meterstanden
    der. Er den nederst hos en modell, kall funksjonen på et speilvendt utsnitt.
    """
    if isinstance(sti_eller_bilde, (str, Path)):
        bgr = _les_bilde_unicode(Path(sti_eller_bilde))
        if bgr is None:
            return Overlegg()
    else:
        bgr = sti_eller_bilde

    # MÅLT: overlegget ligger i TO bånd, ikke ett. Øverst dato, meterstand og
    # klokkeslett; NEDERST trykk, fall (°n) og kamerarotasjon (°r). Første
    # versjon leste kun toppen og fikk derfor 0 av 30 rotasjoner — den
    # verdien klokkeslettet avhenger av.
    h = bgr.shape[0]
    n = max(1, int(h * båndhøyde))
    topp = bgr[:n]
    bunn = bgr[h - n:]
    resultat = Overlegg()
    biter = []

    toppbilder = list(_kandidatbilder(topp))
    topptekster: list[str] = []
    for nr, kandidat in enumerate(toppbilder + list(_kandidatbilder(bunn))):
        # Ingen tegn-hviteliste: tesseract 5 (LSTM) avviser konfigurasjonen
        # naar grad-tegnet er med, og feiler med TesseractError(-8). Regexene
        # under filtrerer uansett bort alt som ikke er tall og enhet.
        tekst = _ocr(_skaler(kandidat), "--psm 7")
        biter.append(tekst)
        if nr < len(toppbilder):
            topptekster.append(tekst)
        if resultat.posisjon_m is None:
            m = _RE_METER.search(tekst)
            if m:
                resultat.posisjon_m = float(f"{m.group(1)}.{m.group(2)}")
        if resultat.rotasjon_grader is None:
            m = _RE_ROT.search(tekst)
            if m and -360 <= int(m.group(1)) <= 360:
                resultat.rotasjon_grader = int(m.group(1))
        if resultat.fall_grader is None:
            m = _RE_FALL.search(tekst)
            if m and -90 <= int(m.group(1)) <= 90:
                resultat.fall_grader = int(m.group(1))
        if resultat.posisjon_m is not None and resultat.rotasjon_grader is not None:
            break

    # Dato og tid står i toppbåndet. Første tekst er gråtonebildet. MÅLT på
    # syntetiske overlegg 25.12.2026: gul tekst på lys bakgrunn ga meterstand i
    # 8 av 8 bilder, men dato i 0 av 8, fordi datoen bare ble lest i gråtoner.
    # Resten av toppbildene leses bare når gråtonebildet ikke har noen dato.
    def tekster():
        yield from topptekster
        for bilde in toppbilder[len(topptekster):]:
            tekst = _ocr(_skaler(bilde), "--psm 7")
            biter.append(tekst)
            yield tekst

    resultat.dato = _les_dato(tekster())
    m = _RE_TID.search(topptekster[0])
    if m:
        resultat.tid = m.group(0)

    resultat.raatekst = " | ".join(t.strip().replace("\n", " ") for t in biter if t.strip())
    return resultat


def klokke_fra_boks(boks_senter_x: float, boks_senter_y: float,
                    bilde_bredde: int, bilde_høyde: int,
                    rotasjon_grader: int | None = None) -> str:
    """Regn ut klokkeslett fra en boks i bildet.

    Dette skal REGNES, ikke predikeres. En språkmodell som skriver
    "klokke": "7" gjetter; her følger tallet av geometrien.

    Rørets senter antas å være bildets senter — det stemmer når kameraet
    er sentrert i røret, som er normalen ved rørinspeksjon. Er kameraet
    tydelig ute av senter, blir klokkeslettet tilsvarende unøyaktig, og da
    må rørsenteret finnes med sirkeldeteksjon i stedet.

    Rotasjonen fra overlegget trekkes fra: står kamerahodet 90 grader
    rotert, ligger det som ser ut som klokka 12 i bildet egentlig på 3.
    """
    dx = boks_senter_x - bilde_bredde / 2.0
    dy = boks_senter_y - bilde_høyde / 2.0

    # atan2 med y invertert: 0 grader = rett opp = klokka 12, med urviseren.
    vinkel = np.degrees(np.arctan2(dx, -dy)) % 360.0
    if rotasjon_grader is not None:
        vinkel = (vinkel - rotasjon_grader) % 360.0

    time = int(round(vinkel / 30.0)) % 12
    return "12" if time == 0 else str(time)


if __name__ == "__main__":
    import sys
    for sti in sys.argv[1:]:
        o = les_overlegg(sti)
        print(f"{Path(sti).name:<45} pos={o.posisjon_m}  rot={o.rotasjon_grader}  "
              f"fall={o.fall_grader}  {o.dato} {o.tid}")
