# ML-009.2 – lokal validering: OCR, rapportkobling og kildelekkasje (17.12.2026)

Status: første kjøring mot ekte data er gjort på Caspers PC (17.12.2026 14:10,
commit `e94d4e5`). Alle 12 automatiske porter var bestått; de to manuelle porter
venter på vurdering. Kjøringen avdekket tre svakheter i verktøyene, som er rettet
i avsnittet *Endringer etter første kjøring*. Ingen modelltrening. Ikke merget.

Oppfølging 23.12.2026: ML-009 Final Validation (ugyldige kandidater, gjenbruk,
sporbarhet, uavhengig stikkprøve) har egen kjøreplan i
`ML009_FINAL_VALIDERING_20261223.md`. Den erstatter kjøreplanen nedenfor.

## Endringer etter første kjøring (17.12.2026)

Første kjøring ga 12 OCR-godkjente rader i køen. Utvalget etter OCR fikk bare 3
av dem, fordi resten var med i stikkprøven før OCR eller i forrige stikkprøve.
Porten for 95 % krevde minst 24 vurderte rader i det utvalget og kunne derfor
ikke bestås med disse dataene, uansett hvor godt koblingen traff.

| Svakhet | Retting |
|---|---|
| Porten for 95 % krevde 24 rader i et utvalg som bare kunne få 3 | **Beslutning (Casper, 17.12.2026): full gjennomgang av alle OCR-godkjente rader.** `lag-godkjent --alle` tar med hver rad i køen. Porten krever at gjennomgangen dekker køen (samme `review_id`-er), at hver rad er vurdert, og at høyst 5 % har `nei` eller `uklart` (med 12 rader: ingen). Får samme funn ulikt svar i 05 og 06, konkluderer porten ikke. |
| `datokontroll` var bestått bare fordi kontrollen var slått på; «0 datoavvik» viste ikke at datoen var sammenlignet | Køen har ny kolonne `ocr_date_check` (`sammenlignet`, `mangler_rapportfoto`, `mangler_videoframe`, `av`), og `summary.json` teller dem. Porten er bestått bare når datoen er sammenlignet for hver rad, ellers `ikke_konkludert` med tallene. |
| 18 av 33 rapporter fant ingen video, uten at noe viste hvorfor | Nytt steg `rapporter_uten_video` (`training/rapporter_uten_video.py`), se under. |

Statistisk forbehold: Wilsons nedre 95 %-grense når 0,95 først ved 73 rader uten
feil. 12 av 12 riktige gir 0,757. Full gjennomgang viser om det finnes feil blant
de godkjente radene, men dokumenterer ikke statistisk at feilraten er under 5 %.
Rapporten viser begge deler (`statistisk_dokumentert_95_prosent`).

### Rapporter uten video

`match_videos.py` kobler rapport og video når den normaliserte adressen
(PDF-filnavnet) er lik, eller en delstreng av, et normalisert originalnavn.
Diagnosen prøver svakere regler for hver rapport uten treff og rapporterer den
første som finner video:

| Nivå | Regel | Tyder på |
|---|---|---|
| `translitterert` | æ/ø/å som ae/o/a eller ae/oe/aa, på begge sider | ulik skrivemåte; normaliseringen fjerner ø og æ helt |
| `inspeksjonskode` | kode XX0000 i rapportnavnet finnes blant videoenes koder | rapportnavnet har kode, ikke adresse |
| `gate_og_nummer` | gatenavn og husnummer (12 treffer ikke 120) | ulik skrivemåte, f.eks. postnummer i rapportnavnet |
| `bare_gatenavn` | gatenavnet alene | kan være nabohus; må sjekkes |
| `ingen_kandidat` | ingen video med gatenavnet | videoen finnes trolig ikke i inventaret |

Diagnosen kobler ingenting. Oppsummeringen har bare tall; adresser og
originalnavn står bare i `03_rapporter_uten_video\rapporter_uten_video.local.csv`.

## Hva som er nytt

| Fil | Hva |
|---|---|
| `training/ml009_2_lokal_validering.py` | Ny. Én kommando (`kjor`) kjører alle stegene og skriver en delbar rapport. `evaluer` avgjør stikkprøvekravene etter manuell vurdering. |
| `training/kildelekkasje.py` | Ny. Finner samme video eller inspeksjon i flere splitter **på tvers av datakilder**. |
| `training/ml009_stikkprove.py` | `report_finding_index`, `ocr_utfall` og `ocr_kandidat_rang` per rad (`--ocr-ko`), ny `lag-godkjent`, treffprosent før og etter OCR, og kravet om 95 % i `evaluer`. |
| `training/tests/test_kildelekkasje.py` | Ny, 17 tester |
| `training/tests/test_ml009_ocr_utvalg.py` | Ny, 22 tester |
| `training/tests/test_ml009_2_lokal_validering.py` | Ny, 18 tester (ende til ende med falsk OCR) |
| `training/rapporter_uten_video.py` | Ny (etter første kjøring). Diagnose av rapporter uten video. |
| `training/build_report_tk_candidates.py` | Kolonnen `ocr_date_check` og telling av datosammenligning (etter første kjøring). |
| `training/tests/test_rapporter_uten_video.py` | Ny, 8 tester |

Ingen låste filer er endret.

## Kontroll mot datalekkasje på tvers av datakilder

**Hvorfor:** serveren splitter etter gruppenavnet (`group_id`, så
`inspection_group`, så `source_file`). Kildene bruker ulike gruppenavn for samme
inspeksjon. Dette er kontrollert i koden:

| Kilde | Gruppenavn | Hvor |
|---|---|---|
| Eldre datasett / frosset gruppesplitt | inspeksjonskoden (to bokstaver + fire siffer) | `.codex_review/tk_re_group_split_v3_20260819.csv` |
| Zapit-kø | `#` + inspeksjonskoden, første del av bildenavnet (104 av 115 rader i køen fra 20.08) | `build_zapit_review_queue.py::inspection_group` |
| Videovurderingsbatcher | `G-<16 heks>` | `scripts/pseudonymize_zapit_media.py` (gren `feature/review-app-vurdering`) |
| Rapportkøen | `RPT-xxxx` | `build_report_tk_candidates.py` |

Hver kilde kan være lekkasjefri for seg og likevel lekke samlet.
`kildelekkasje.py` kobler gruppene med union-find:

- gruppe – video: `video_sha256`, `video_id`, `media_id`, `candidate_video_ids` (VideoID slås opp til SHA-256)
- gruppe – inspeksjon: gruppenavnet er en inspeksjonskode, med eller uten `#` foran, eller kolonnen `inspeksjonskode`/`original_group`
- video – inspeksjon: koden i originalnavnet i koblingstabellen
- gruppe – bilde: `image_sha256`, `source_image_sha256` eller `sha256` (som i serverens `split_manifest.csv`)

Split per gruppe er enten **faktisk** (kolonnen `split`) eller **forventet**
(`--fro`, samme formel som serveren; testen sammenligner med serverfunksjonen
for 900 gruppenavn og 3 frø). Uten split konkluderer kontrollen ikke.

**Rettet i fase 1 (gren `claude/fase1-fundament`):**

- **`#`-koder.** Før rettingen godtok koden bare koder uten `#`. Grupper fra Zapit-køen ble derfor ikke koblet til samme inspeksjon i andre kilder, og en lekkasje mellom dem ville ikke blitt funnet. Kjøringen 17.12 hadde ikke Zapit-køen med (kildene var `rapportko`, `manuell_ocr` og `frosset`), så resultatet der er ikke påvirket.
- **Krevde kilder.** `--krev-kilde NAVN` gjør at porten ikke består når en kilde som skal være med, mangler eller er uten grupper. Kontrollen er bare så god som kildene den får.

## Stikkprøvene: før og etter OCR

To utvalg, slik at ML-009-kravene kan avgjøres:

| Utvalg | Trekkes fra | Bildet som vurderes | Brukes til |
|---|---|---|---|
| `05_stikkprove_for_ocr` | alle funn med videoframe (som forrige ML-009-stikkprøve) | beste score fra `match_videos` | treffprosent før OCR, sammenlignbar med 58,3 %; kravet om minst 24 nye vurderte funn |
| `06_alle_ocr_godkjente` | **alle** OCR-godkjente rader i køen (full gjennomgang) | videoframen køen valgte | kravet om minst 95 % riktig blant godkjente |

Ingen rad utelates fra 06. Rader som var med i forrige stikkprøve, er merket i
`var_i_tidligere_stikkprove`; de teller ikke som nye funn. Rader som også er i
05, vurderes i begge filene, og `evaluer` sjekker at svarene er like når bildet
er det samme (OCR godkjente kandidat 1). Utvalg 05 får `ocr_utfall` per rad, og
`evaluer` viser hvor mange riktige og gale koblinger OCR-filteret fjernet.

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
  --kilde server="<serverens split_manifest.csv, hvis et datasett er bygd>" ^
  --krev-kilde frosset --krev-kilde videobatch --krev-kilde zapit ^
  --split-fro <splitSeed fra det frosne splitmanifestet> ^
  --kjor-tester ^
  --ut C:\rorinspektor-training\ml009_2_validering_20261218
```

`--kilde` gjentas for hver datakilde som kan havne i samme treningssett. Enhver
CSV med en gruppekolonne (`group_id`, `inspection_group`, `group`, `gruppe` eller
`source_file`) kan brukes, også serverens `split_manifest.csv`. Ta med
`--krev-kilde` for hver kilde som skal være med, også `server` når den er gitt.
Da stopper forhåndssjekken hvis en krevd kilde ikke er gitt. Er den gitt, men
uten grupper, består ikke lekkasjeporten.

Manuell vurdering: åpne `05_stikkprove_for_ocr\stikkprove.csv` og
`06_alle_ocr_godkjente\stikkprove.csv` med kontaktarkene, og fyll ut
`riktig_sted` (ja / nei / uklart) og eventuelt `meterstand_i_bildet`. Ingen
adresser i `kommentar`. `uklart` teller som ikke riktig i kravet om 95 %.

### Kjøringen fra 17.12.2026 (laget før endringene)

Den har `06_stikkprove_etter_ocr` (3 rader), ingen datotelling og ingen
diagnose av rapporter uten video. *Anbefalt:* hent koden (`git pull`) og kjør
`kjor` på nytt til en **ny** `--ut`-mappe, før den manuelle vurderingen starter.
Det tar om lag ti minutter og gir alle tre rettingene. Alternativt kan den
eksisterende mappen få gjennomgangen og diagnosen, men ikke datotellingen (den
krever at køen bygges på nytt):

```bat
python training\ml009_2_lokal_validering.py godkjente ^
  --ut <mappen fra kjøringen> --forrige-stikkprove "<forrige stikkprove.csv>"
python training\rapporter_uten_video.py ^
  --parsed-dir <mappen fra kjøringen>\01_rapporter ^
  --koblingstabell C:\rorinspektor-training\video_mapping.local.csv ^
  --ut <mappen fra kjøringen>\03_rapporter_uten_video
```

`06_stikkprove_etter_ocr` brukes ikke lenger og kan ignoreres.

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
| `datokontroll` | datoen er sammenlignet (lesbar i både rapportfoto og videoframe) for hver rad i køen; ellers `ikke_konkludert` med antall per årsak |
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
| `minst_95_prosent_riktig_blant_godkjente` | (`evaluer`) gjennomgangen i 06 dekker alle rader i køen, hver rad er vurdert, høyst 5 % `nei`/`uklart`, og samme funn har samme svar i 05 og 06 (ellers `ikke_konkludert`) |

`kjor` avslutter med 0 bare når alle automatiske porter er bestått. `evaluer`
avslutter med 0 bare når alle porter er bestått.

## Tester (skymiljøet, 17.12.2026)

| Kommando | Resultat |
|---|---|
| `python -m pytest training/tests scripts -q` | 222 passed, 2 skipped (første leveranse: 192 passed; +30 nye etter første kjøring) |
| `python -m pytest server -q` | 29 passed |
| `ruff check --select E,F,W --line-length 120` på nye og endrede filer | ingen nye funn (3 linjer over 120 tegn i `build_report_tk_candidates.py` og testen fantes fra før) |
| Mutasjonskontroll: koblingen inspeksjonskode → gruppe slått av | 2 tester feiler, som de skal |
| Mutasjonskontroll: dekningssjekken, samsvarssjekken, translitterering på begge sider og husnummerregelen slått av | én test feiler for hver, som den skal |
| Røyktest av forhåndssjekken her (uten PyMuPDF og tesseract) | exit 2, ingenting kjørt, mangler listet |

De 2 hoppede testfilene krever PyMuPDF og pytesseract. På Caspers PC kjørte
de (186 passed, 0 skipped i første kjøring).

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
   mangler for de radene. Fra 24.12.2026 gjør det også at
   `ingen_lekkasje_mellom_splitter` ikke er bestått, og at `kildelekkasje.py`
   svarer ikke ok, fordi samme video eller inspeksjon i andre kilder da ikke kan
   oppdages.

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
3. ~~Størrelsen på utvalget etter OCR.~~ Avgjort 17.12.2026: full gjennomgang av
   alle OCR-godkjente rader (se *Endringer etter første kjøring*).

## Gjenstående blokkeringer

1. Kjøringen mot ekte data (alle tall) krever Caspers PC.
2. Serveren slår fortsatt ikke sammen grupper på tvers av kilder før splitten
   (låst fil). `kildelekkasje.py` stopper lekkasjen før trening, men retter den
   ikke. Forslaget til Codex står i `FORSLAG_CODEX_VIDEOIDENTITET_20261217.md`.
3. Punktene 3–7 i `ML009_2_VIDEOIDENTITET_20261217.md` gjelder fortsatt.
