# ML-009 – Final Validation: kjøreplan, porter og sporing (23.12.2026)

Status: verktøyene er klare. Ingen kjøring mot ekte data er gjort i denne
leveransen (videoene, PDF-ene og tesseract finnes bare på Caspers PC). Alle tall
nedenfor kommer fra syntetiske tester. Ingen modelltrening, ingen endring av
originaldata, ingen merging.

Bygger på `ML009_2_LOKAL_VALIDERING_20261217.md` (gren `claude/kind-allen-mhgaw9`).
Det som er nytt her, er ugyldiggjøringen av de 15 gamle kandidatene, sperren mot
gjenbruk, kontrollen av sporbarhet, porten for uavhengig stikkprøve, porten for
kontroll mot treningsbilder og telling per klasse og inspeksjonsgruppe.

## Fra krav til implementasjon

### Gjennomføring

| # | Krav | Hvor | Port / felt |
|---|---|---|---|
| 1 | Invalider de 15 gamle TK-kandidatene, behold dem separat | `training/ml009_ugyldige_kandidater.py registrer`: kopierer hele den gamle kømappen til et nytt arkiv utenfor repoet, kontrollerer kopien med SHA-256 og skriver `ugyldige_kandidater.json` og `UGYLDIG.md`. Den gamle mappen endres ikke. | `ugyldige_kandidater_registrert` |
| 1b | (Hvis køen ble importert i appen) markering i databasen | Codex: `scripts/invalidate_ml009_candidates.mjs` (gren `codex/ml009-2-video-split-integration`). Registeret har feltene skriptet leser: `sourceCsvSha256`, `items[].reviewId`, `items[].sourceImageSha256`. | manuelt, se trinn 2 |
| 2 | Ny rapport–video-kobling med rettet bildeparsing | `kjor`-stegene `parse_reports` og `match_videos` (rettingen 10186c3) | `steg` |
| 3 | Søk i alle relevante videoer | `match_videos.py` (d013672: alle videoene når adressen har flere) | `resultater.videokobling` |
| 4 | Obligatorisk OCR- og datokontroll | `build_report_tk_candidates.py` (±0,5 m, dato) | `ocr_obligatorisk`, `datokontroll` |
| 5 | Kontroll mot eksisterende treningsbilder | `--known-images` (SHA-256 utelates, pHash flagges) | **ny:** `kontroll_mot_treningsbilder` |
| 6 | Ny, uavhengig stikkprøve | `05_stikkprove_for_ocr` med `--forrige-stikkprove` | **ny:** `ny_uavhengig_stikkprove` |
| 7 | Sammenlign med 58,3 % | `evaluer --tidligere-treffprosent 58.3` | **ny:** `evaluering.sammenligning_med_tidligere` |

### Resultater som skal dokumenteres

Alle står i `valideringsrapport.json`/`.md` under `resultater`, med bare tall og pseudonyme ID-er.

| Resultat | Felt |
|---|---|
| Antall rapportfunn | `rapportfunn` (og `tk_re_funn`) |
| Antall tilgjengelige videoer | `tilgjengelige_videoer`, `videoer_utilgjengelige` |
| Antall vellykkede videokoblinger | `funn_med_videoframe`, `videokobling` (entydig/tvetydig/mangler), `videoer_koblet_til_rapport` |
| Antall OCR-godkjente kandidater | `ocr_godkjente_kandidater` |
| Antall avviste meterstander | `avviste_meterstander` |
| Antall datoavvik | `datoavvik` |
| Antall uleselige meterstander | `uleselige_meterstander_til_manuell_kontroll` |
| Antall duplikater | `duplikater` (eksakt mot kjente, eksakt i køen, nærduplikat flagget) |
| Kandidater per klasse og inspeksjonsgruppe | **ny:** `per_klasse_og_inspeksjonsgruppe` (TK, RE, manuell OCR per gruppe), `per_klasse` |
| Treffprosent før og etter OCR | `evaluering.treffprosent`, **ny:** `evaluering.sammenligning_med_tidligere` (prosentpoeng mot 58,3) |
| Behandlingstid | `behandlingstid_s` (hele kjøringen), `steg[].sekunder`, `behandlingstid_match_videos_s` |
| Ugyldige kandidater | **ny:** `ugyldige_ml009_kandidater` (blokkerte bilder, utelatte funn, nærduplikater), `gjenbruk` |

### Akseptansekriterier

| Kriterium | Port |
|---|---|
| Minst 24 nye manuelt vurderte funn | `stikkprove_minst_24_vurdert` (`evaluer`) |
| Minst 95 % korrekt kobling blant godkjente | `minst_95_prosent_riktig_blant_godkjente` (`evaluer`, full gjennomgang) |
| Ingen automatisk godkjente treningsetiketter | `ingen_automatisk_godkjenning` |
| Ingen gjenbruk av ugyldige kandidater | **ny:** `ingen_gjenbruk_av_ugyldige_kandidater` |
| Alle regresjonstester består | `regresjonstester` (nå `pytest training/tests scripts server`) |
| Full sporbarhet rapport–rørstrekk–video–meterstand–kandidat | **ny:** `full_sporbarhet` |
| Ingen trening, ingen endring av originaldata | `ingen_modelltrening`, `originaldata_uendret` (dekker nå også arkivet og forrige stikkprøve), `arbeidstre_uendret` |

## Nye porter

| Port | Bestått når | Ellers |
|---|---|---|
| `ugyldige_kandidater_registrert` | registeret har 15 kandidater, arkivet stemmer med hashene, og købyggingen brukte samme register (samme SHA-256) | uten `--ugyldige-kandidater`: `ikke_konkludert`; endret arkiv: forhåndssjekken stopper (exit 2) |
| `ingen_gjenbruk_av_ugyldige_kandidater` | 0 bildefiler i `02_ko/images`, `02_ko/manual_ocr_check` og `06_alle_ocr_godkjente/bilder` er byte-like en ugyldig kandidat | treff: `ikke_bestatt` |
| `kontroll_mot_treningsbilder` | minst ett kjent bilde er indeksert (`--known-images`) | `ikke_konkludert` |
| `ny_uavhengig_stikkprove` | 0 funn fra forrige stikkprøve i den nye, og **alle** tidligere funn er gjenfunnet i rapportdataene (ellers virker ikke utelatelsen) | overlapp: `ikke_bestatt`; ikke gjenfunnet eller ingen `--forrige-stikkprove`: `ikke_konkludert` |
| `full_sporbarhet` | hver rad i køen har RPT-gruppe, funnindeks, kode, posisjon, strekk (S-etikett), VideoID, video-SHA-256, videotid, OCR-meterstand, review_id og bildefil, **og** stemmer med kilden: kode, posisjon og strekk mot `findings_with_video.json`, VideoID blant funnets kandidater, SHA-256 mot koblingstabellen, OCR innen ±0,5 m | `ikke_bestatt` med telling per felt og avvik; detaljer i `07_sporbarhet/sporbarhet.csv` |

### Hvordan sperren mot gjenbruk virker

- Gjenbruk avgjøres på bildets SHA-256. Ny kø nummererer radene på nytt
  (`RTK-0001` …), så samme review_id i to køer betyr ingenting.
- `build_report_tk_candidates.py --ugyldige-kandidater`: en kandidatframe som er
  byte-lik en ugyldig kandidat hoppes over. Neste kandidat for funnet prøves.
  Finnes ingen, utelates funnet med årsak `hoppet_over_ugyldig_ml009_kandidat`
  (teller i avstemmingen). Bildet vises heller ikke i manuell OCR-kontroll.
  Nærduplikater flagges i `near_duplicate_of` som `ugyldig_ml009/RTK-xxxx`.
- Valideringen kontrollerer resultatet uavhengig av builderen, ved å regne
  SHA-256 for alle bildefiler i køen, manuell OCR-kontroll og gjennomgangen.
- Stikkprøven før OCR (05) filtreres **ikke**. Den måler koblingen for
  tilfeldige funn. Å fjerne kjente feil derfra ville gitt for høy treffprosent.
  Treff der telles og vises i grunnlaget.

## Kjøreplan på Caspers PC

```bat
cd C:\rorinspektor-pr15
git fetch origin claude/hopeful-brahmagupta-g99ofj
git switch claude/hopeful-brahmagupta-g99ofj
git pull
```

**Trinn 1 – registrer de 15 ugyldige kandidatene** (`--gammel-ko` er mappen fra
kjøringen 17.12.2026 med `report_tk_review_queue.csv` og `images\`):

```bat
python training\ml009_ugyldige_kandidater.py registrer ^
  --gammel-ko "<mappen med den gamle TK-køen fra 17.12.2026>" ^
  --arkiv C:\rorinspektor-training\ml009_ugyldige_kandidater_20261217
python training\ml009_ugyldige_kandidater.py kontroller ^
  --register C:\rorinspektor-training\ml009_ugyldige_kandidater_20261217\ugyldige_kandidater.json
```

Skriptet nekter hvis køen ikke har nøyaktig 15 rader, hvis en rad ikke er TK,
hvis et bilde mangler, eller hvis arkivmappen ikke er tom eller ligger i repoet.

**Trinn 2 – bare hvis den gamle køen ble importert i appen:** ta
databasebackup, stopp appserveren og kjør Codex-skriptet fra grenen
`codex/ml009-2-video-split-integration`, først uten `--commit` (bare lesing):

```bat
node scripts\invalidate_ml009_candidates.mjs "<db>" "<kø-ID>" ^
  C:\rorinspektor-training\ml009_ugyldige_kandidater_20261217\ugyldige_kandidater.json
```

`--commit` kjøres først når utskriften viser `matched: 15`.

**Trinn 3 – automatisk validering** (`--ut` er en ny mappe utenfor repoet):

```bat
python training\ml009_2_lokal_validering.py kjor ^
  --koblingstabell C:\rorinspektor-training\video_mapping.local.csv ^
  --inventar C:\rorinspektor-training\video_inventory_sha256.csv ^
  --unikt-inventar C:\rorinspektor-training\video_inventory_unique.csv ^
  --rapporter "<mappen med PDF-rapportene>" ^
  --pseudonym-map C:\rorinspektor-training\report_pseudonyms.local.json ^
  --known-images "<mappen med eksisterende treningsbilder>" ^
  --forrige-stikkprove "<forrige stikkprove.csv (58,3 %)>" ^
  --ugyldige-kandidater C:\rorinspektor-training\ml009_ugyldige_kandidater_20261217\ugyldige_kandidater.json ^
  --kilde frosset=.codex_review\tk_re_group_split_v3_20260819.csv ^
  --split-fro <splitSeed fra det frosne splitmanifestet> ^
  --kjor-tester ^
  --ut C:\rorinspektor-training\ml009_final_20261223
```

`--kjor-tester` kjører nå `pytest training/tests scripts server`. Serverens tester
krever pakkene i `server/requirements.txt`.

**Trinn 4 – manuell vurdering:** fyll ut `riktig_sted` (ja / nei / uklart) i
`05_stikkprove_for_ocr\stikkprove.csv` og `06_alle_ocr_godkjente\stikkprove.csv`.
Se også `07_sporbarhet\sporbarhet.csv` for rader som ikke er sporbare.

**Trinn 5 – evaluering:**

```bat
python training\ml009_2_lokal_validering.py evaluer ^
  --ut C:\rorinspektor-training\ml009_final_20261223 --tidligere-treffprosent 58.3
```

**Send tilbake:** `valideringsrapport.md` og `valideringsrapport_endelig.md`.
Send aldri `*.local.*`, `logger\`, arkivet eller bildemappene.

## Antakelser

1. De 15 gamle TK-kandidatene er køen fra Caspers kjøring 17.12.2026 av PR #12
   (83 TK-funn: 15 i køen, 68 uten video, ifølge PR-teksten). Hvor mappen ligger
   på PC-en, vet jeg ikke; den oppgis med `--gammel-ko`.
2. Gjenbruk betyr byte-likt bilde (SHA-256). Et funn som hadde en ugyldig
   kandidat, kan få en ny kandidat med et annet bilde, kontrollert med OCR og
   dato. Det regnes ikke som gjenbruk.
3. Sporbarhet til rørstrekk krever at rapporten har en «Foto fra …»-overskrift
   (`strekk_overskrift`). Uten den får raden ingen S-etikett, og porten blir
   ikke bestått. Om rapporter med ett strekk mangler overskriften, er ikke
   kontrollert mot ekte PDF-er.
4. Forrige stikkprøve er laget med samme `--pseudonym-map`. Hvis ikke, finnes
   ikke RPT-numrene igjen, og porten for uavhengighet konkluderer ikke.
5. Registeret er laget fra den gamle køens format (`RTK-xxxx`, uten
   `report_class`). Klassen avgjøres da av `report_code` (TK-mønsteret fra
   `build_report_tk_candidates.py`).

## Beslutninger som trenger Casper

1. **Nærduplikater av ugyldige kandidater.** De flagges i dag (`near_duplicate_of`)
   og blokkeres ikke. *Anbefaling:* behold flagging. Bildet kan vise riktig sted
   når det nå er OCR-kontrollert mot riktig funn, og en person ser flagget i
   vurderingen.
2. **Rader uten strekkoverskrift.** *Anbefaling:* hold porten streng. Er det
   mange slike rader, avgjør per rapport om den har bare ett strekk, og registrer
   det manuelt før trening. Rader skal ikke merkes som sporbare automatisk.
3. **Markering i appdatabasen (trinn 2).** *Anbefaling:* kjør Codex-skriptet bare
   hvis den gamle køen faktisk ble importert, og først uten `--commit`.

## Tester (skymiljøet, 23.12.2026)

| Kommando | Resultat |
|---|---|
| `python -m pytest training/tests scripts server -q` | 283 passed, 2 skipped, 4 subtests passed (før: 251 passed, 2 skipped) |
| `python -m pytest training/tests/test_ml009_ugyldige_kandidater.py` | 16 passed (ny fil) |
| `python -m pytest training/tests/test_ml009_2_lokal_validering.py` | 34 passed (18 før, 16 nye) |
| Mutasjonskontroll: sperren i builderen, filteret for manuell OCR-kontroll, flagging av nærduplikater, strekkontrollen, gjenbruksporten, gjenfinningskravet og toleransekontrollen slått av én om gangen | alle 7 fanget av minst én test |
| `ruff check --select E,F,W --line-length 120` på nye og endrede filer | 2 E501 i `build_report_tk_candidates.py`, begge i linjer som fantes fra før |
| CLI-røyktest av `registrer` og `kontroller` på syntetisk kø | exit 0; ny `registrer` mot samme arkiv: exit 2 |

Ikke kjørt: ekte PDF-er, videoer og tesseract, Codex-skriptet mot en ekte database
og npm-testene. Ingen JavaScript er endret.

## Tall i denne leveransen

Ingen kandidater er laget fra ekte data. TK 0, RE 0, RB 0, FS 0, negative 0,
ekskluderte 0, uavklarte 0. Tallene kommer fra trinn 3 på Caspers PC.
