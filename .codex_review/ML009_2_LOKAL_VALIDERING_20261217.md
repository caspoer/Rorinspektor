# ML-009.2 – lokal validering: OCR, rapportkobling og kildelekkasje (17.12.2026)

Status: verktøyene er implementert og testet med syntetiske data i skymiljøet.
**Ingen kjøring mot ekte data er gjort.** Videoene, PDF-rapportene og tesseract
finnes bare på Caspers PC, og ingen PC var koblet til økten. Ingen modelltrening.
Ikke merget.

## Hva som er nytt

| Fil | Hva |
|---|---|
| `training/ml009_2_lokal_validering.py` | Ny. Én kommando (`kjor`) kjører alle stegene og skriver en delbar rapport. `evaluer` avgjør stikkprøvekravene etter manuell vurdering. |
| `training/kildelekkasje.py` | Ny. Finner samme video eller inspeksjon i flere splitter **på tvers av datakilder**. |
| `training/ml009_stikkprove.py` | `report_finding_index`, `ocr_utfall` og `ocr_kandidat_rang` per rad (`--ocr-ko`), ny `lag-godkjent`, treffprosent før og etter OCR, og kravet om 95 % i `evaluer`. |
| `training/tests/test_kildelekkasje.py` | Ny, 17 tester |
| `training/tests/test_ml009_ocr_utvalg.py` | Ny, 13 tester |
| `training/tests/test_ml009_2_lokal_validering.py` | Ny, 9 tester (ende til ende med falsk OCR) |

Ingen låste filer er endret.

## Kontroll mot datalekkasje på tvers av datakilder

**Hvorfor:** serveren splitter etter gruppenavnet (`group_id`, så
`inspection_group`, så `source_file`). Kildene bruker ulike gruppenavn for samme
inspeksjon. Dette er kontrollert i koden:

| Kilde | Gruppenavn | Hvor |
|---|---|---|
| Eldre datasett / Zapit-kø / frosset gruppesplitt | inspeksjonskoden (to bokstaver + fire siffer) | `build_zapit_review_queue.py`, `.codex_review/tk_re_group_split_v3_20260819.csv` |
| Videovurderingsbatcher | `G-<16 heks>` | `scripts/pseudonymize_zapit_media.py` (gren `feature/review-app-vurdering`) |
| Rapportkøen | `RPT-xxxx` | `build_report_tk_candidates.py` |

Hver kilde kan være lekkasjefri for seg og likevel lekke samlet.
`kildelekkasje.py` kobler gruppene med union-find:

- gruppe – video: `video_sha256`, `video_id`, `media_id`, `candidate_video_ids` (VideoID slås opp til SHA-256)
- gruppe – inspeksjon: gruppenavnet er en inspeksjonskode, eller kolonnen `inspeksjonskode`/`original_group`
- video – inspeksjon: koden i originalnavnet i koblingstabellen
- gruppe – bilde: `image_sha256`, `source_image_sha256` eller `sha256` (som i serverens `split_manifest.csv`)

Split per gruppe er enten **faktisk** (kolonnen `split`) eller **forventet**
(`--fro`, samme formel som serveren; testen sammenligner med serverfunksjonen
for 900 gruppenavn og 3 frø). Uten split konkluderer kontrollen ikke.

## Stikkprøvene: før og etter OCR

To utvalg, slik at ML-009-kravene kan avgjøres:

| Utvalg | Trekkes fra | Bildet som vurderes | Brukes til |
|---|---|---|---|
| `05_stikkprove_for_ocr` | alle funn med videoframe (som forrige ML-009-stikkprøve) | beste score fra `match_videos` | treffprosent før OCR, sammenlignbar med 58,3 %; kravet om minst 24 nye vurderte funn |
| `06_stikkprove_etter_ocr` | OCR-godkjente rader i køen | videoframen køen valgte | kravet om minst 95 % riktig blant godkjente (minst 24 vurderte) |

Forrige stikkprøve (`--forrige-stikkprove`) og utvalg 05 utelates fra 06, slik at
ingen rad vurderes to ganger. Utvalg 05 får `ocr_utfall` per rad, og `evaluer`
viser hvor mange riktige og gale koblinger OCR-filteret fjernet. `evaluer` gir
også nedre grense i et 95 %-konfidensintervall (Wilson): 24 av 24 riktige gir
nedre grense 0,862. Et utvalg på 24 kan derfor ikke alene vise at den sanne
andelen er minst 95 %.

## Kjøreplan på Caspers PC

```bat
cd C:\rorinspektor-pr15
git fetch origin claude/kind-allen-mhgaw9
git switch claude/kind-allen-mhgaw9
git pull
```

Fase 1 (automatisk; `--ut` må være en ny mappe **utenfor** repoet):

```bat
python training\ml009_2_lokal_validering.py kjor ^
  --koblingstabell C:\rorinspektor-training\video_mapping.local.csv ^
  --inventar C:\rorinspektor-training\video_inventory_sha256.csv ^
  --unikt-inventar C:\rorinspektor-training\video_inventory_unique.csv ^
  --rapporter "<mappen med PDF-rapportene>" ^
  --pseudonym-map C:\rorinspektor-training\report_pseudonyms.local.json ^
  --known-images "<mappen med eksisterende treningsbilder>" ^
  --forrige-stikkprove "<forrige stikkprove.csv>" ^
  --kilde frosset=.codex_review\tk_re_group_split_v3_20260819.csv ^
  --kilde videobatch="<zapit_review_inventory_*.csv>" ^
  --kilde zapit="<zapit_tk_re_review_queue.csv>" ^
  --split-fro <splitSeed fra det frosne splitmanifestet> ^
  --kjor-tester ^
  --ut C:\rorinspektor-training\ml009_2_validering_20261218
```

`--kilde` gjentas for hver datakilde som kan havne i samme treningssett. Enhver
CSV med en gruppekolonne (`group_id`, `inspection_group`, `group`, `gruppe` eller
`source_file`) kan brukes, også serverens `split_manifest.csv`.

Manuell vurdering: åpne `05_stikkprove_for_ocr\stikkprove.csv` og
`06_stikkprove_etter_ocr\stikkprove.csv` med kontaktarkene, og fyll ut
`riktig_sted` (ja / nei / uklart) og eventuelt `meterstand_i_bildet`. Ingen
adresser i `kommentar`.

Fase 2:

```bat
python training\ml009_2_lokal_validering.py evaluer ^
  --ut C:\rorinspektor-training\ml009_2_validering_20261218 --tidligere-treffprosent 58.3
```

**Send tilbake:** `valideringsrapport.md` og `valideringsrapport_endelig.md`. De
har bare tall og pseudonyme ID-er og er skannet mot adressene, originalnavnene,
inspeksjonskodene og hjemmemappen. Finnes et treff, skrives rapporten bare som
`.local.md`, og porten `ingen_kundeopplysninger_i_rapporten` blir ikke bestått.
Send aldri `*.local.*`-filer eller `logger\`.

## Porter i rapporten

| Port | Bestått når |
|---|---|
| `inventar_unike_videoer` | `verifiser` er ok og har 768 unike videoer |
| `ocr_obligatorisk` | køen er bygget med tesseract (kjøringen stopper uten) |
| `datokontroll` | datokontrollen var aktiv |
| `videoidentitet_i_koen` | `--krev-videoidentitet`, 0 rader uten video_id |
| `avstemming_ko` | kø + utelatt + manuell = alle TK/RE-funn |
| `ingen_automatisk_godkjenning` | alle manifestposter er `PENDING`, ingen bokser |
| `ingen_lekkasje_mellom_splitter` | ingen komponent (video/inspeksjon/bilde) står i flere splitter; alle grupper har split |
| `originaldata_uendret` | størrelse og endringstid er like før og etter for PDF-er, videoer, inventar, koblingstabell, kjente bilder og kildene |
| `arbeidstre_uendret` | `git status --porcelain` er lik før og etter |
| `regresjonstester` | `pytest training/tests` består (`--kjor-tester`) |
| `ingen_kundeopplysninger_i_rapporten` | skanningen gir 0 treff |
| `ingen_modelltrening` | skriptet har ikke noe treningssteg |
| `stikkprove_minst_24_vurdert` | (`evaluer`) minst 24 gyldige vurderinger i utvalget før OCR |
| `minst_95_prosent_riktig_blant_godkjente` | (`evaluer`) minst 24 vurderte og minst 95 % `ja` i utvalget etter OCR |

`kjor` avslutter med 0 bare når alle automatiske porter er bestått. `evaluer`
avslutter med 0 bare når alle porter er bestått.

## Tester (skymiljøet, 17.12.2026)

| Kommando | Resultat |
|---|---|
| `python -m pytest training/tests scripts -q` | 192 passed, 2 skipped (før: 153 passed, 2 skipped; +39 nye) |
| `python -m pytest server -q` | 29 passed |
| `ruff check --select E,F,W --line-length 120` på nye og endrede filer | ingen funn |
| Mutasjonskontroll: koblingen inspeksjonskode → gruppe slått av | 2 tester feiler, som de skal |
| Røyktest av forhåndssjekken her (uten PyMuPDF og tesseract) | exit 2, ingenting kjørt, mangler listet |

Ikke kjørt: npm-testene. Ingen JavaScript er endret i denne leveransen.

## Antakelser

1. Mønsteret for RB- og FS-koder er det samme som for TK og RE i
   `build_report_tk_candidates.py` (`^RB\d?(-|$)`). Rapporten teller dem bare som
   rapportfunn. De er ikke med i `fp-tk-re-v1`.
2. Splitten forutsetter at serveren får gruppenavnet uendret som
   `group_id`/`inspection_group`. Setter appen et annet `group_id`, må serverens
   `split_manifest.csv` gis som `--kilde` (faktisk split) i stedet.
3. VideoID-ene i `review_inventory.csv` fra `pseudonymize_zapit_media.py` antas å
   være de samme som i `video_mapping.local.csv`. Er de ikke det, teller
   rapporten dem i `videoid_ukjent_i_koblingstabell`, og koblingen via video
   mangler for de radene.

## Beslutninger som trenger Casper

1. **Split-frø.** `server/main.py` krever `split_seed` uten standardverdi. Den står
   i det frosne splitmanifestet (`splitSeed`). Finnes det ikke noe frosset manifest
   ennå, må frøet velges før lekkasjeporten kan konkludere. *Anbefaling:* bruk
   frøet fra det frosne manifestet. Finnes det ikke, velg ett frø nå og frys det.
2. **Hva som skjer ved lekkasje.** Står en komponent i flere splitter, må hele
   komponenten få én split. Det kan flytte grupper i en frosset splitt.
   *Anbefaling:* behold den frosne splitten for gruppene som allerede er frosset.
   Gi nye grupper i samme komponent den samme splitten. Codex kan bruke
   `komponent` i `komponenter.local.csv` som felles `group_id`.
3. **Størrelsen på utvalget etter OCR.** Med 24 rader er nedre grense 0,862 selv
   om alle er riktige. *Anbefaling:* behold 24 som krav. Bruk `--antall 48` hvis
   køen er stor nok og du vil ha et sikrere tall.

## Gjenstående blokkeringer

1. Kjøringen mot ekte data (alle tall) krever Caspers PC.
2. Serveren slår fortsatt ikke sammen grupper på tvers av kilder før splitten
   (låst fil). `kildelekkasje.py` stopper lekkasjen før trening, men retter den
   ikke. Forslaget til Codex står i `FORSLAG_CODEX_VIDEOIDENTITET_20261217.md`.
3. Punktene 3–7 i `ML009_2_VIDEOIDENTITET_20261217.md` gjelder fortsatt.
