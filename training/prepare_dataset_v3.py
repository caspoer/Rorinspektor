"""Bygg treningsdatasettet for Rørinspektør — gruppert 3-veis split.

Modellen skal kunne fire ting, og datasettet må trene alle fire uten å
lyve om noen av dem:

  1. skille avvik fra normalt rør
  2. si hvilken kode avviket har
  3. si hvilken alvorlighetsgrad det har
  4. skrive rapportteksten (Task B)

Fire endringer mot forrige versjon, hver med en målt begrunnelse.

--- 1. GRUPPERT SPLIT --------------------------------------------------
Forrige versjon splittet tilfeldig per rad. Målt resultat: 92 % av
valideringssettet delte visuelt opphav med treningssettet, og 207
bildefiler lå identisk i begge. To frames fra samme inspeksjonsjobb er
nesten samme bilde — samme rør, samme lys, sekunder imellom.
Nå splittes hele GRUPPER: én zapit-jobb, én video eller én adresse havner
i sin helhet i train, val eller test. Testsettet er hele adresser, som er
den eneste splitten som ligner på en ny jobb i produksjon.

--- 2. KOLLISJONSFRIE FILNAVN -----------------------------------------
Forrige versjon trunkerte videonavnet til 40 tegn. Videoer fra samme
adresse fikk samme filnavn, filen ble overskrevet, og alle radene pekte
på det siste bildet: ett bilde hadde 70x vekt i trening selv med
oversampling satt til 1. Nå får hvert bilde en kort hash av kildestien.

--- 3. INGEN OPPDIKTEDE VERDIER I TAPET -------------------------------
`grad` var 3 i 94,9 % av observasjonene og `klokke` "12" i 89,6 %, fordi
zapit-bildene kun har en mappe-label og fikk konstanter. `confidence` var
ikke tillit i det hele tatt, men et kildemerke (50 = zapit, 90 = rapport).

  - `confidence` er fjernet fra skjemaet.
  - `merknad` er fjernet fra Task A. Den inneholdt operatørnotater som
    ikke kan ses i bildet ("rør fra vask i kjelleren") og trente modellen
    til å dikte. Prosa hører hjemme i Task B.
  - `grad` og `klokke` beholdes i skjemaet, men eksempler uten ekte verdi
    merkes med "masker_felt". train.py maskerer da nettopp de tokenene ut
    av tapet. Bildet bidrar fortsatt fullt til kodelæringen, men modellen
    får aldri gradient på en oppdiktet grad.

--- 4. AVVIK OG INFORMASJONSPUNKT SKILLES -----------------------------
LCA, BDB og BCA (tilkopling, retningsendring, materialendring) er ikke
avvik — de er posisjonsmarkører rapporten trenger for å planlegge
strømpeforing. De utgjorde 38 % av alle "avvik" i forrige datasett, mens
2966 rader samtidig sa "ingen avvik" basert på tilfeldige videoframes som
nesten alltid inneholder nettopp en tilkopling eller skjøt. Samme
visuelle innhold hadde to motstridende fasitsvar.
Nå har hver observasjon et "type"-felt ("avvik" eller "info"), og
prompten spør etter observasjoner, ikke bare avvik.

Bruk:
    python prepare_dataset_v3.py --mapping mapping/zapit_to_wrc_mapping.csv \\
        --zapit-dir ../zapit_bilder --out C:/rorinspektor-training/data_v3
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import random
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

# --- Skjema -------------------------------------------------------------
PROMPT_A = (
    "Registrer observasjoner i rørveggen. Svar KUN med gyldig JSON på formen "
    "{\"observasjoner\": [{\"kode\", \"klokke\" (12,1-11), \"grad\" (1-5), "
    "\"type\" (\"avvik\" eller \"info\")}]}. "
    "Returner {\"observasjoner\": []} hvis røret er normalt."
)

# Posisjonsmarkører, ikke skader. Samme sett som INFO_KODER i
# distill_reports.py, bekreftet mot rapportteksten ("Tilkopling",
# "Retningsendring", "Materialendring").
INFO_KODER = {"LCA", "BDB", "BCA"}

# Felter som maskeres ut av tapet når kilden ikke har en ekte verdi.
MASK_SVAK = ["grad", "klokke"]

VAL_FRAKSJON = 0.15
TEST_FRAKSJON = 0.15

# Testadresser. Valgt for klassebredde uten å tømme treningssettet for de
# sjeldne kodene: til sammen ~17 % av rapportfunnene. Adressene er
# kundeopplysninger og ligger derfor ikke i koden. Oppgi dem kommaseparert med
# --test-addresses eller i miljøvariabelen under. Samme liste gir samme splitt.
TESTADRESSER_MILJOVARIABEL = "RORINSPEKTOR_TESTADRESSER"

ZAPIT_CAP_DEFAULT = 500
# Oversampling skjer KUN på treningssiden, etter splitten. Skjer den før,
# havner nær-identiske kopier på begge sider.
# Mål per WRc-kode, satt hver for seg for sterke og svake kilder. De ekte
# rapportfunnene er få (~200 totalt) men er de eneste med ekte grad og
# klokke, så de løftes hardere enn zapit-bildene.
MAAL_STERK = 250        # report + app: ekte kode, grad og klokke
MAAL_SVAK = 400         # zapit: kun mappe-label
MAKS_OVERSAMPLE = 20    # tak, så ett enkelt bilde ikke kan dominere en batch

# Råarkivet er delvis gitt lesbare mappenavn. Mapping-CSV-en beholder de
# opprinnelige Zapit-kodene som den autoritative taksonomien, mens denne tabellen
# oversetter kun de eksplisitt avklarte navneendringene. Legg ikke "gjetninger"
# her: ukjente mapper skal fortsatt stoppe byggingen.
#
# Deformasjon var tidligere DF og DE; begge er allerede slått sammen til DAF i
# mappingen, så DF er kun valgt som den kanoniske kilde-ID-en for aliaset.
SOURCE_FOLDER_ALIASES = {
    "Deformasjon": "DF",
    "Forskjøvet_skjøt": "FS",
    "Hindring": "HI",
    "ME-Materialendring": "ME",
    "Rust_Korrosjon": "KS",
}

# Disse inneholder ikke én dokumentert Zapit-kode per bilde og må aldri bli
# tolket som en klasse bare fordi de ligger under råarkivet. Listen er bevisst
# kort: alle andre ukjente mapper skal fortsatt gi hard feil ved bygging.
EXCLUDED_SOURCE_FOLDERS = {
    "Tilfeldige bilder fra rapporter",
    "Usikkerkategori",
}


# --- Hjelpere -----------------------------------------------------------
def kort_hash(s: str, n: int = 8) -> str:
    return hashlib.md5(str(s).encode("utf-8")).hexdigest()[:n]


def fil_hash(sti) -> str:
    """Hash av filens INNHOLD, ikke stien. Brukes til å oppdage at to
    forskjellige filnavn er nøyaktig samme bilde — det er nettopp slik
    duplikatnedlastingene skjuler seg."""
    h = hashlib.sha256()
    with open(sti, "rb") as f:
        for blokk in iter(lambda: f.read(1 << 20), b""):
            h.update(blokk)
    return h.hexdigest()


def normaliser(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def adressegruppe(adresse: str) -> str:
    """Gruppenøkkel for en adresse — normalisert, ikke rå streng.

    MÅLT 17.08.2026: fire adresser finnes i to varianter fordi rapporten er
    lastet ned to ganger ("<adresse>" og "<adresse> (1)").
    Med rå adressestreng som nøkkel ble de to ULIKE grupper, og samme fysiske
    inspeksjon havnet på hver sin side av splitten:

      adresse 1   6 funn i train  —  identiske 6 i val
      adresse 2   train           —  val
      adresse 3   (1) i train     —  5 funn i test

    Bildene er byte-identiske (sha256 verifisert på 0001.jpg og 0004.jpg),
    så det var ikke «liknende» data på begge sider — det var de samme
    filene. 5 av 90 sterke testrader (5,6 %) var smittet.

    Selvkontrollen nederst i fila fanget det ikke, fordi den sammenlikner
    gruppenavn og filnavn — og begge var forskjellige. Derfor sjekkes nå
    også bildeinnhold.

    `normaliser()` fjerner " (N)"-suffikset, folder til ASCII og senker til
    små bokstaver — samme funksjon som allerede brukes til å matche
    videofilnavn, så adresse og video normaliseres likt.
    """
    return f"adresse:{normaliser(adresse)}"


def les_mapping(sti):
    with open(sti, newline="", encoding="utf-8") as f:
        return {rad["source_code"]: rad for rad in csv.DictReader(f)}


def kildekode_for_mappe(mappenavn: str) -> str:
    """Returner kanonisk Zapit-kode for et fysisk råmappenavn."""
    return SOURCE_FOLDER_ALIASES.get(mappenavn, mappenavn)


def som_bool(s) -> bool:
    return str(s).strip().lower() in ("true", "1", "yes")


def parse_klokke(v):
    if v in (None, ""):
        return None
    m = re.search(r"(\d{1,2})", str(v))
    if not m:
        return None
    t = int(m.group(1))
    return str(t) if 1 <= t <= 12 else None


def observasjon(kode, grad=None, klokke=None):
    """Én observasjon i det faste skjemaet.

    Nøkkelrekkefølgen er bevisst: de maskerbare feltene (klokke, grad) står
    i midten, aldri sist. Verifisert mot Qwen-tokenizeren — står "klokke"
    sist, havner verdien og den avsluttende krøllparentesen i samme token,
    og feltmaskeringen i train.py ville tatt strukturtegnet ut av tapet
    sammen med verdien. Med denne rekkefølgen maskeres kun verdiene.
    """
    return {
        "kode": kode,
        "klokke": klokke if klokke is not None else "12",
        "grad": grad if grad is not None else 3,
        "type": "info" if kode in INFO_KODER else "avvik",
    }


def rad_a(bilde_rel, observasjoner, gruppe, kilde, masker_felt=None):
    """Task A-rad: bilde inn, JSON ut."""
    r = {
        "messages": [
            {"role": "user", "content": f"<image>{PROMPT_A}"},
            {"role": "assistant", "content": json.dumps({"observasjoner": observasjoner}, ensure_ascii=False)},
        ],
        "images": [bilde_rel],
        "_gruppe": gruppe,
        "_kilde": kilde,
    }
    if masker_felt:
        r["masker_felt"] = list(masker_felt)
    return r


def rad_b(bruker_tekst, rapport_tekst, gruppe):
    """Task B-rad: funnliste inn, rapportprosa ut. Ingen bilder."""
    return {
        "messages": [
            {"role": "user", "content": bruker_tekst},
            {"role": "assistant", "content": rapport_tekst},
        ],
        "images": [],
        "_gruppe": gruppe,
        "_kilde": "taskb",
    }


# --- Kildebyggere -------------------------------------------------------
def bygg_zapit(mapping, zapit_dir, bilde_ut, cap):
    """Mappenivå-labels. Kode er ekte, grad og klokke finnes ikke — de
    maskeres derfor ut av tapet i stedet for å fylles med konstanter."""
    zapit_dir = Path(zapit_dir)
    alle_mapper = {p.name for p in zapit_dir.iterdir() if p.is_dir()}
    eksplisitt_utelatt = sorted(alle_mapper & EXCLUDED_SOURCE_FOLDERS)
    mapper = alle_mapper - EXCLUDED_SOURCE_FOLDERS
    if eksplisitt_utelatt:
        print("Ekskluderer ikke-klassifiserte råmapper: " + ", ".join(eksplisitt_utelatt))
    kilde_for_mappe = {navn: kildekode_for_mappe(navn) for navn in mapper}
    mangler = {navn for navn, kode in kilde_for_mappe.items() if kode not in mapping}
    if mangler:
        raise SystemExit(
            f"FEIL: {len(mangler)} mapper i zapit_bilder mangler rad i mapping-CSV: "
            f"{sorted(mangler)}. Legg dem til (evt. include_in_training=false) først."
        )

    # To mapper som begge peker på samme kanoniske kode betyr dobbelt rådata
    # (for eksempel både gamle DF og nye Deformasjon). Ikke velg vilkårlig;
    # stopp så brukeren kan velge hvilken kopi som er riktig.
    mapper_per_kode = defaultdict(list)
    for mappenavn, kildekode in kilde_for_mappe.items():
        mapper_per_kode[kildekode].append(mappenavn)
    doble = {kode: navn for kode, navn in mapper_per_kode.items() if len(navn) > 1}
    if doble:
        detaljer = "; ".join(f"{kode}: {sorted(navn)}" for kode, navn in sorted(doble.items()))
        raise SystemExit(
            "FEIL: både gammelt og nytt mappenavn finnes for samme kildekode: " + detaljer + ". "
            "Flytt eller ekskluder duplikatene før trening, så bildet ikke får dobbel vekt."
        )

    jobb_re = re.compile(r"([A-ZÆØÅ]{2}\d{3,6})", re.IGNORECASE)
    rader, teller, cappet = [], Counter(), {}
    for mappenavn in sorted(mapper):
        kode_kilde = kilde_for_mappe[mappenavn]
        rad = mapping[kode_kilde]
        if not som_bool(rad.get("include_in_training")):
            continue
        mal_kode = (rad.get("target_kode") or "").strip()
        if not mal_kode:
            continue

        bilder = sorted(p for p in (zapit_dir / mappenavn).rglob("*")
                        if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        if cap and len(bilder) > cap:
            random.Random(42).shuffle(bilder)
            cappet[kode_kilde] = len(bilder)
            bilder = bilder[:cap]

        for p in bilder:
            m = jobb_re.search(p.stem)
            gruppe = f"zapitjobb:{m.group(1).upper()}" if m else f"zapitfil:{kort_hash(p)}"
            navn = f"zapit_{mal_kode}_{kort_hash(p)}.jpg"
            shutil.copy(p, bilde_ut / navn)
            rader.append(rad_a(f"images/{navn}", [observasjon(mal_kode)],
                               gruppe, "zapit", MASK_SVAK))
            teller[f"{kode_kilde}->{mal_kode}"] += 1

    if cappet:
        print(f"Cappet {len(cappet)} store zapit-klasser til maks {cap}: "
              + ", ".join(f"{k} ({v}->{cap})" for k, v in cappet.items()))
    return rader, teller


def finn_bilde(rot, funn):
    """Finn et brukbart bilde for et rapportfunn, i prioritert rekkefolge.

    MAALT 17.08.2026, og det snudde prioriteringen paa hodet:
    DVR-overlegget i bildene ble lest med OCR og sammenlignet med
    rapportens posisjon_m. Kun 4 av 24 lesbare video_frames viste den
    meterstanden rapporten sa de skulle vise. PDF-thumbnailene traff
    oftere, men var ogsaa feilparet - for en av adressene var 0001 og
    0002 byttet om helt presist.

    SETUP.md paastaar at videobildet er "verifisert mer presist enn
    PDF-ens bilde-kobling". Den paastanden er motbevist. Rekkefolgen er
    derfor snudd, og det VERIFISERTE bildet (fra reparer_kobling.py, der
    overlegget faktisk stemmer med posisjonen) gaar foerst.

    1. bilde_verifisert - OCR bekreftet at overlegget stemmer. Eneste
       kilde vi vet er riktig.
    2. image - rapportens egen thumbnail. Traff oftere enn videobildet,
       men rekkefolgen er ikke til aa stole paa.
    3. video_frame - uttrukket av match_videos.py. Demonstrert upaalitelig.

    Unicode: "Aa" lagres som ett tegn (NFC) eller A + ring (NFD), og
    match_videos.py skrev filene med en annen form enn JSON-en lagret.
    Derfor proeves begge normaliseringene.
    """
    import unicodedata as _ud

    for nokkel in ("bilde_verifisert", "image", "video_frame"):
        rel = funn.get(nokkel)
        if not rel:
            continue
        for form in (None, "NFC", "NFD"):
            kandidat = rot / (rel if form is None else _ud.normalize(form, rel))
            if kandidat.exists():
                return kandidat, nokkel
        mappe = (rot / rel).parent
        if mappe.exists():
            mal = _ud.normalize("NFC", Path(rel).name)
            for p in mappe.iterdir():
                if _ud.normalize("NFC", p.name) == mal:
                    return p, nokkel
    return None, None


def bygg_rapport(mapping, findings_sti, bilde_ut):
    """Ekte funn fra godkjente PDF-rapporter. Eneste kilde med ekte grad
    og klokke — disse maskeres derfor IKKE."""
    findings_sti = Path(findings_sti)
    funn = json.loads(findings_sti.read_text(encoding="utf-8"))
    rot = findings_sti.parent

    rader, teller = [], Counter()
    uten_mapping = uten_bilde = uverifisert = duplikater = 0
    kilde_teller = Counter()
    sett_bilder = set()
    # Slaas automatisk paa naar findings-fila er kjoert gjennom
    # reparer_kobling.py. Da finnes feltet, og da skal det brukes.
    krev_verifisert = any("bilde_verifisert" in f for f in funn)
    for i, f in enumerate(funn):
        rad = mapping.get(f["kode"])
        if rad is None or not som_bool(rad.get("include_in_training")):
            uten_mapping += 1
            continue
        mal_kode = (rad.get("target_kode") or "").strip()
        if not mal_kode:
            uten_mapping += 1
            continue

        kilde_sti, kilde_felt = finn_bilde(rot, f)
        if kilde_sti is None:
            uten_bilde += 1
            continue
        # Er findings-fila reparert, skal uverifiserte funn ikke brukes.
        # Stemmer ikke bildet med posisjonen, vet vi ikke om KODEN hoerer
        # til bildet heller - da er det ikke et sterkt eksempel, det er
        # stoey med et autoritativt stempel.
        if krev_verifisert and kilde_felt != "bilde_verifisert":
            uverifisert += 1
            continue

        # Info-koder har ingen gradering i rapporten, og skal ikke ha det.
        grad = f.get("gradering")
        klokke = parse_klokke(f.get("klokke_fra"))
        masker = [felt for felt, verdi in (("grad", grad), ("klokke", klokke)) if verdi is None]

        # Duplikatnedlastinger ("<adresse>" og "<adresse> (1)") gir to
        # findings-oppføringer som peker på byte-identiske bilder med samme
        # fasit. Normaliseringen av gruppenøkkelen hindrer at de havner på
        # hver sin side av splitten, men de teller fortsatt dobbelt i
        # oversamplingen. Nøkkelen er innhold + fasit: er begge like, er det
        # bokstavelig talt samme treningsrad, og ingenting går tapt ved å
        # droppe den andre. Er bildene ulike, beholdes begge — to funn i
        # samme rapport kan ligge på samme meter i hvert sitt rørstrekk.
        observasjoner = [observasjon(mal_kode, grad, klokke)]
        dedup_nokkel = (fil_hash(kilde_sti),
                        json.dumps(observasjoner, ensure_ascii=False, sort_keys=True))
        if dedup_nokkel in sett_bilder:
            duplikater += 1
            continue
        sett_bilder.add(dedup_nokkel)

        kilde_teller[kilde_felt] += 1
        navn = f"report_{i:04d}_{kort_hash(kilde_sti)}.jpg"
        shutil.copy(kilde_sti, bilde_ut / navn)
        rader.append(rad_a(f"images/{navn}", observasjoner,
                           adressegruppe(f["address"]), "report", masker))
        teller[f"{f['kode']}->{mal_kode}"] += 1

    if uten_mapping or uten_bilde:
        print(f"MERK: {uten_mapping} rapportfunn uten mapping, {uten_bilde} uten bilde på disk.")
    if duplikater:
        print(f"  {duplikater} rapportfunn droppet som eksakte duplikater "
              f"(byte-identisk bilde OG identisk fasit — samme rapport lastet ned flere ganger).")
    if krev_verifisert:
        print(f"  KREVER VERIFISERT BILDE (findings-fila er reparert): "
              f"{uverifisert} funn hoppet over fordi overlegget ikke stemte med posisjonen.")
    print(f"  rapportbilder hentet fra: " + ", ".join(f"{k}={v}" for k, v in sorted(kilde_teller.items())))
    return rader, teller


def bygg_normal(training_run_dir, bilde_ut):
    """Kuraterte avviksfrie bilder, deduplisert på faktisk filinnhold.

    ``training_run`` har historisk inneholdt samme bakgrunnsbilde under
    forskjellige navn, også på begge sider av sin gamle train/val-splitt.
    Kildestien kan derfor ikke brukes som identitet her: to identiske bilder
    må bli én rad før vår gruppebaserte 3-veis-splitt kjøres.
    """
    d = Path(training_run_dir)
    rader = []
    sett = set()
    for split in ("train", "val"):
        for p in sorted((d / "images" / split).glob("bg_*.jpg")) if (d / "images" / split).exists() else []:
            innhold = fil_hash(p)
            if innhold in sett:
                continue
            sett.add(innhold)
            navn = f"normal_{innhold[:8]}.jpg"
            shutil.copy(p, bilde_ut / navn)
            rader.append(rad_a(f"images/{navn}", [], f"normal:{innhold}", "normal"))
    return rader


def bygg_video_normal(videos_dir, ekskluder_adresser, bilde_ut, per_video):
    """Svake 'normalt rør'-frames fra videoer uten rapport.

    ADVARSEL som er verdt å lese før du skrur denne opp: disse rammene er
    aldri verifisert. En tilfeldig frame fra en inspeksjonsvideo inneholder
    nesten alltid en skjøt, og ofte en tilkopling eller retningsendring —
    altså nettopp de INFO-kodene modellen skal lære å registrere. Merket
    som "ingen observasjoner" lærer de modellen å tie. Det er trolig en
    hovedårsak til underdeteksjonen som ble observert på ekte video.
    Derfor er standarden nå lav, og de holdes under andelen ekte data.
    """
    import cv2

    videos_dir = Path(videos_dir)
    if not videos_dir.exists():
        return []

    ekskluder = {normaliser(a) for a in ekskluder_adresser}
    rng = random.Random(7)
    rader = []
    # To filer i videomappen kan være samme klipp under ulike navn. Gruppen
    # nedenfor er per fil, så uten denne kontrollen kan en identisk dekodet
    # frame ende på hver sin side av splitten.
    sett_innhold = set()

    for vf in sorted(videos_dir.iterdir()):
        if vf.suffix.lower() not in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            continue
        if normaliser(vf.stem) in ekskluder:
            continue
        cap = cv2.VideoCapture(str(vf))
        if not cap.isOpened():
            cap.release()
            continue
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        n_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        if fps <= 0 or n_frames <= 0:
            cap.release()
            continue
        varighet = n_frames / fps
        lo, hi = varighet * 0.15, varighet * 0.85
        if hi <= lo:
            cap.release()
            continue

        # Gruppen er videoen, ikke det trunkerte navnet — hele videoen
        # havner på samme side av splitten.
        gruppe = f"video:{kort_hash(vf)}"
        for i in range(per_video):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(rng.uniform(lo, hi) * fps))
            ok, frame = cap.read()
            if not ok:
                continue
            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if not ok:
                continue
            innhold = hashlib.sha256(buf.tobytes()).hexdigest()
            if innhold in sett_innhold:
                continue
            sett_innhold.add(innhold)
            # Hashen gjør navnet kollisjonsfritt selv for videoer fra samme
            # adresse — det var her 70x-vektingen oppsto.
            navn = f"vidnormal_{kort_hash(vf)}_{i}.jpg"
            (bilde_ut / navn).write_bytes(buf.tobytes())
            rader.append(rad_a(f"images/{navn}", [], gruppe, "vidnormal"))
        cap.release()

    print(f"Hentet {len(rader)} 'normalt rør'-frames fra umerkede videoer.")
    return rader


def bygg_app(app_sti, bilde_ut):
    """Operatørbekreftede eksempler fra appen. Grad og klokke er satt av et
    menneske og regnes som ekte."""
    rader = []
    for i, e in enumerate(json.loads(Path(app_sti).read_text(encoding="utf-8"))):
        url = e.get("image_url", "")
        if not url.startswith("data:image"):
            continue
        type_ = e.get("observation_type", "")
        if type_.startswith("mat_"):
            continue
        navn = f"app_{i:05d}.jpg"
        (bilde_ut / navn).write_bytes(base64.b64decode(url.split(",", 1)[1]))
        gruppe = f"app:{i:05d}"
        if type_ == "normal":
            rader.append(rad_a(f"images/{navn}", [], gruppe, "app"))
        else:
            kode = e.get("kode")
            if not kode:
                continue
            rader.append(rad_a(f"images/{navn}",
                               [observasjon(kode, e.get("severity"), parse_klokke(e.get("position")))],
                               gruppe, "app"))
    return rader


def bygg_taskb(sti):
    """Rapportskriving. Gruppen er adressen prompten gjelder, slik at en
    testadresse ikke lekker inn via rapportteksten sin."""
    if not Path(sti).exists():
        return []
    rader = []
    adr_re = re.compile(r"Adresse:\s*(.+)")
    for linje in open(sti, encoding="utf-8"):
        linje = linje.strip()
        if not linje:
            continue
        r = json.loads(linje)
        bruker = r["messages"][0]["content"]
        m = adr_re.search(bruker)
        gruppe = adressegruppe(m.group(1).strip()) if m else f"syntetisk:{kort_hash(bruker)}"
        rader.append(rad_b(bruker, r["messages"][1]["content"], gruppe))
    return rader


# --- Split --------------------------------------------------------------
def tildel_split(rader, test_adresser, seed=0):
    """Tildel hver GRUPPE til train, val eller test.

    Testsettet er hele adresser: alle bilder og all rapporttekst fra de
    valgte adressene holdes helt utenfor. Det er den eneste splitten som
    måler hvordan modellen gjør det på en jobb den aldri har sett.
    Resten av gruppene fordeles deterministisk på val og train.
    """
    grupper = sorted({r["_gruppe"] for r in rader})
    test_grupper = {adressegruppe(a) for a in test_adresser}

    funnet = test_grupper & set(grupper)
    mangler = test_grupper - set(grupper)
    if mangler:
        print(f"ADVARSEL: fant ikke disse testadressene i dataene: {sorted(mangler)}")

    # Bøtten regnes ut av gruppenavnet alene, ikke av posisjonen i en
    # stokket liste. Det gjør splitten STABIL: legger du til en ny
    # zapit-mappe eller flere rapporter, beholder alle eksisterende
    # grupper sin side. Med stokking ville hele fordelingen forskjøvet
    # seg, en jobb som lå i trening kunne havnet i test, og to kjøringer
    # ville ikke lenger vært sammenlignbare.
    def boette(g):
        return int(hashlib.md5(f"{seed}:{g}".encode("utf-8")).hexdigest(), 16) % 100

    grense_test = int(TEST_FRAKSJON * 100)
    grense_val = grense_test + int(VAL_FRAKSJON * 100)

    tildeling = {}
    for g in grupper:
        if g in funnet:
            tildeling[g] = "test"          # utpekte adresser overstyrer alltid
            continue
        b = boette(g)
        tildeling[g] = "test" if b < grense_test else ("val" if b < grense_val else "train")

    ut = defaultdict(list)
    for r in rader:
        ut[tildeling[r["_gruppe"]]].append(r)
    return ut, tildeling


def kode_av(rad):
    obs = json.loads(rad["messages"][1]["content"])["observasjoner"]
    return obs[0]["kode"] if obs else "(normal)"


STERKE_KILDER = {"report", "app"}


def oversample_trening(train_rader):
    """Balanser klassene — kun på treningssiden, kun etter splitten.

    Balanseres per klasse alene, drukner de ekte rapportfunnene: en klasse
    med 500 zapit-bilder og 20 rapportfunn får faktor 1, og de 20 eneste
    eksemplene med ekte grad og klokke utgjør 4 % av klassen. Derfor
    balanseres sterke og svake kilder hver for seg, mot hvert sitt mål.

      sterk (report, app) — ekte kode, grad og klokke, satt av menneske
      svak  (zapit)       — kun mappe-label, grad og klokke maskeres bort

    Task B og normal-eksempler holdes utenfor og beholder vekt 1: Task B
    fordi rapporttekst ikke har klasseskjevhet å rette, og normal fordi et
    kunstig løft av "ingen observasjoner" er nettopp det som ga
    underdeteksjon sist.
    """
    per_pool = defaultdict(list)
    passiv = []
    for r in train_rader:
        if r["_kilde"] == "taskb" or kode_av(r) == "(normal)":
            passiv.append(r)
        else:
            pool = "sterk" if r["_kilde"] in STERKE_KILDER else "svak"
            per_pool[(pool, kode_av(r))].append(r)

    ut = list(passiv)
    faktorer = {}
    for (pool, kode), rader in sorted(per_pool.items()):
        maal = MAAL_STERK if pool == "sterk" else MAAL_SVAK
        faktor = min(MAKS_OVERSAMPLE, max(1, round(maal / len(rader))))
        faktorer[(pool, kode)] = (len(rader), faktor)
        ut.extend(rader * faktor)
    return ut, faktorer


# --- Hovedprogram -------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--zapit-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--zapit-cap", type=int, default=ZAPIT_CAP_DEFAULT)
    ap.add_argument("--app-dataset", default=None)
    ap.add_argument("--normal-dir", default=r"D:\rorinspektor\training_run")
    ap.add_argument("--reports-findings",
                    default=r"C:\rorinspektor-training\reports_parsed\findings_with_video.json")
    ap.add_argument("--taskb", default=r"C:\rorinspektor-training\data\report_examples.jsonl",
                    help="report_examples.jsonl fra distill_reports.py — rapportskriving.")
    ap.add_argument("--videos-dir", default=str(Path.home() / "Downloads" / "Zapit_Videoer"))
    ap.add_argument("--video-normal-frames", type=int, default=1,
                    help="Frames per umerket video. Hold lavt — disse er aldri verifisert.")
    ap.add_argument("--test-addresses", default=os.environ.get(TESTADRESSER_MILJOVARIABEL, ""),
                    help="Kommaseparerte adresser som holdes helt utenfor trening og validering. "
                         f"Standard: miljøvariabelen {TESTADRESSER_MILJOVARIABEL}.")
    args = ap.parse_args()
    test_adresser = [a.strip() for a in args.test_addresses.split(",") if a.strip()]
    if not test_adresser:
        ap.error(f"oppgi testadresser med --test-addresses eller {TESTADRESSER_MILJOVARIABEL}")

    ut_dir = Path(args.out)
    bilde_ut = ut_dir / "images"
    bilde_ut.mkdir(parents=True, exist_ok=True)

    mapping = les_mapping(args.mapping)

    alle = []
    print("\nBygger kilder ...")
    zapit, zapit_teller = bygg_zapit(mapping, args.zapit_dir, bilde_ut, args.zapit_cap)
    alle += zapit
    print(f"  zapit      {len(zapit):>6}")

    rapport_teller = Counter()
    adresser = []
    if args.reports_findings and Path(args.reports_findings).exists():
        rapport, rapport_teller = bygg_rapport(mapping, args.reports_findings, bilde_ut)
        alle += rapport
        adresser = sorted({json.loads(Path(args.reports_findings).read_text(encoding="utf-8"))[i]["address"]
                           for i in range(len(json.loads(Path(args.reports_findings).read_text(encoding="utf-8"))))})
        print(f"  rapport    {len(rapport):>6}  ({len(adresser)} adresser)")

    if args.normal_dir and Path(args.normal_dir).exists():
        normal = bygg_normal(args.normal_dir, bilde_ut)
        alle += normal
        print(f"  normal     {len(normal):>6}")

    if args.videos_dir:
        vid = bygg_video_normal(args.videos_dir, adresser, bilde_ut, args.video_normal_frames)
        alle += vid
        print(f"  vidnormal  {len(vid):>6}")

    if args.app_dataset and Path(args.app_dataset).exists():
        app = bygg_app(args.app_dataset, bilde_ut)
        alle += app
        print(f"  app        {len(app):>6}")

    taskb = bygg_taskb(args.taskb) if args.taskb else []
    alle += taskb
    print(f"  taskb      {len(taskb):>6}  (rapportskriving, uten bilde)")

    # --- split ---
    splits, tildeling = tildel_split(alle, test_adresser)
    train_raa = splits["train"]
    train, faktorer = oversample_trening(train_raa)

    rng = random.Random(0)
    rng.shuffle(train)
    rng.shuffle(splits["val"])
    rng.shuffle(splits["test"])

    def skriv(navn, rader):
        sti = ut_dir / navn
        with open(sti, "w", encoding="utf-8") as f:
            for r in rader:
                r = {k: v for k, v in r.items() if not k.startswith("_")}
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return sti

    skriv("vlm_sft.jsonl", train)
    skriv("vlm_val.jsonl", splits["val"])
    skriv("vlm_test.jsonl", splits["test"])

    # Gruppenøklene skrives ut som egen fil, slik at audit_dataset.py kan LESE
    # dem i stedet for å gjette dem ut av filnavnene.
    #
    # MÅLT 17.08.2026: den gjettingen var i praksis slått av. Da filnavnene ble
    # kollisjonsfrie (endring 2 i toppen av denne fila) sluttet de å matche
    # regexene i audit_dataset.py: "zapit_BAB_05b1b312.jpg" inneholder ikke
    # lenger jobb-ID-en, "report_0000_afc8f3ae.jpg" har en hale regexen ikke
    # ventet. Resultat: 3 935 av 5 309 bilder (74 %) havnet i "ugruppert:" —
    # én gruppe hver — og lekkasjesjekken kunne dermed aldri finne lekkasje.
    # Det var nettopp den sjekken som skulle fanget at én adresse lå i både
    # train og test.
    #
    # Ett sted som eier sannheten om grupper, og det er her de lages.
    grupper_ut = {}
    for navn, rader in (("train", train), ("val", splits["val"]), ("test", splits["test"])):
        for r in rader:
            nokkel = Path(r["images"][0]).name if r["images"] else f"taskb:{kort_hash(r['messages'][0]['content'])}"
            grupper_ut[nokkel] = {"gruppe": r["_gruppe"], "split": navn, "kilde": r["_kilde"]}
    (ut_dir / "grupper.json").write_text(
        json.dumps(grupper_ut, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSkrev gruppekart for {len(grupper_ut)} eksempler til {ut_dir / 'grupper.json'}")

    (ut_dir / "dataset_info.json").write_text(json.dumps({
        "vlm_sft": {
            "file_name": "vlm_sft.jsonl", "formatting": "sharegpt",
            "columns": {"messages": "messages", "images": "images"},
            "tags": {"role_tag": "role", "content_tag": "content",
                     "user_tag": "user", "assistant_tag": "assistant"},
        }
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- rapport ---
    print("\n" + "=" * 70)
    print("RESULTAT")
    print("=" * 70)
    print(f"{'split':<8}{'rader':>9}{'unike':>9}{'grupper':>10}{'taskA':>8}{'taskB':>8}")
    for navn, rader in (("train", train), ("val", splits["val"]), ("test", splits["test"])):
        unike = len({r["images"][0] for r in rader if r["images"]})
        grupper = len({r["_gruppe"] for r in rader})
        b = sum(1 for r in rader if not r["images"])
        print(f"{navn:<8}{len(rader):>9}{unike:>9}{grupper:>10}{len(rader) - b:>8}{b:>8}")

    print(f"\nTestadresser (helt utenfor trening og validering):")
    for a in test_adresser:
        n = sum(1 for r in alle if r["_gruppe"] == adressegruppe(a))
        print(f"  {a:<32} {n:>4} rader")

    print("\nKilder per split:")
    for navn, rader in (("train", train), ("val", splits["val"]), ("test", splits["test"])):
        c = Counter(r["_kilde"] for r in rader)
        print(f"  {navn:<6} " + "  ".join(f"{k}={v}" for k, v in sorted(c.items())))

    print("\nOversampling i trening (kun etter split, sterke og svake kilder hver for seg):")
    for (pool, kode), (unike, faktor) in sorted(faktorer.items(), key=lambda x: (x[0][0], -x[1][0])):
        print(f"  {pool:<6} {kode:<8} {unike:>4} unike x{faktor:<3} -> {unike * faktor}")

    # Hard selvkontroll: gruppene MÅ være disjunkte.
    g_tr = {r["_gruppe"] for r in train}
    g_va = {r["_gruppe"] for r in splits["val"]}
    g_te = {r["_gruppe"] for r in splits["test"]}
    lekkasje = (g_tr & g_va) | (g_tr & g_te) | (g_va & g_te)
    if lekkasje:
        raise SystemExit(f"FEIL: {len(lekkasje)} grupper i flere splitter: {sorted(lekkasje)[:5]}")

    f_tr = {r["images"][0] for r in train if r["images"]}
    f_te = {r["images"][0] for r in splits["test"] if r["images"]}
    f_va = {r["images"][0] for r in splits["val"] if r["images"]}
    if (f_tr & f_va) or (f_tr & f_te) or (f_va & f_te):
        raise SystemExit("FEIL: identiske bildefiler i flere splitter.")

    # Tredje kontroll, lagt til 17.08.2026: samme BILDEINNHOLD under to
    # forskjellige filnavn. De to sjekkene over sammenlikner gruppenavn og
    # filnavn, og begge gikk glatt gjennom mens train og test faktisk delte
    # byte-identiske bilder — fordi duplikatnedlastingen ga dem hvert sitt
    # navn. Et filnavn er ikke en identitet; innholdet er.
    def innholdshasher(rader):
        ut = {}
        for r in rader:
            if not r["images"]:
                continue
            sti = ut_dir / r["images"][0]
            if sti.exists():
                ut.setdefault(fil_hash(sti), r["images"][0])
        return ut

    h_tr, h_va, h_te = (innholdshasher(x) for x in (train, splits["val"], splits["test"]))
    for a, b, na, nb in ((h_tr, h_va, "train", "val"), (h_tr, h_te, "train", "test"),
                         (h_va, h_te, "val", "test")):
        felles = set(a) & set(b)
        if felles:
            eksempler = [f"{a[h]} == {b[h]}" for h in sorted(felles)[:5]]
            raise SystemExit(
                f"FEIL: {len(felles)} bilder med identisk INNHOLD i både {na} og {nb}, "
                f"under ulike filnavn. Eksempler: {eksempler}"
            )

    print("\nSelvkontroll OK: ingen grupper, filnavn eller bildeinnhold går igjen "
          "i flere splitter.")
    print(f"Skrevet til {ut_dir}")
    print("\nKjør nå:  python audit_dataset.py --data-dir "
          f"{ut_dir} --findings {args.reports_findings} --strict")


if __name__ == "__main__":
    main()
