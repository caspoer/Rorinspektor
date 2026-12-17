# Status og veien videre — 2026-12-17

Fra: Claude. Samlet gjennomgang av repoet på branch
`claude/beautiful-ritchie-1o89jj` (HEAD `e7f7bf2`). Kun kategorier og antall,
ingen stier, adresser eller sitert begrunnelsestekst.

Ingen trening, modellaktivering, databaseimport, fasitendring eller endring
av låste filer er gjort. Kandidatmappen `training_run/` og kildemappene på
D:/F: finnes ikke i dette miljøet; tall som bare finnes der er hentet fra
lagrede rapporter og merket slik.

## 1. Konklusjon

1. **Fasiten står stille siden 06.09.** Ingen operatøravgjørelser er
   registrert: 0 av 20 i TK-forslagene fra 13.09, 0 av 30 i
   kandidatnegativ-batchen og 0 av 180 i USER_REVIEW-køen. Det er nå den
   eneste reelle blokkeringen for TK/RE-datasettet.
2. **Fryseporten feiler fortsatt** (frø 42 og 0/1000 frø, sist kjørt
   05.09). Underlaget er ikke endret i repoet siden.
3. **Selv i beste fall løser dagens kandidater ikke TK alene.** Om alle 14
   USER_REVIEW-forslagene fra 13.09 blir godkjent som TK, blir det 3 + 14 =
   17 TK-bokser, fortsatt under kravet på 20. Det trengs ny TK-data.
4. **`yolo_trainer/` (lagt til 18.11) er riktig verktøy for ny data**, og
   testene er grønne. Men to regler avviker fra prosjektets dataregler og bør
   rettes *før* noen merker med den (punkt 5A og 5B).
5. **Appen har en kjent brudd etter at bootstrap-ruten ble fjernet**
   (punkt 5C). Det tilhører Codex; forslag ligger i
   `FORSLAG_TIL_CODEX_BOOTSTRAP_20261217.md`.

## 2. Verifiserte tall

Kilde i parentes. «Kontrollert» betyr at tallet er regnet ut på nytt i dag fra
sporede filer. «Rapport» betyr at tallet er lest fra en lagret rapport fordi
underlaget ikke finnes i dette miljøet.

| Kategori | Bokser | Bilder | Inspeksjonsgrupper | Kilde |
|---|---:|---:|---:|---|
| TK, treningsklar (KEEP+ADJUST) | 3 | — | 3 | kontrollert, `reverify_20260905/_all_rows_121.json` |
| RE, treningsklar (KEEP+ADJUST) | 48 | 51 bilder totalt TK+RE | 34 | kontrollert (bokser, grupper); bilder fra rapport |
| USER_REVIEW etter etterkontroll | 180 (TK 63, RE 117) | — | TK 48, RE 82 | kontrollert, `tk_re_postcheck_user_review_20260905.csv` |
| — derav TEMPORAL_CONTEXT_NEEDED | 64 | — | — | rapport, `tk_re_postcheck_queue_summary_20260905.json` |
| — videokobling for de 64 | KANDIDAT 51, MANGLENDE 13, VERIFISERT 0 | — | — | kontrollert, `casper_review_package_20260906/video_link_status.csv` |
| CANDIDATE_NEGATIVE | — | 117 (TK 113, RE 4) | 72 | kontrollert |
| UNVERIFIED_NEGATIVE_CANDIDATE | — | 837 | — | rapport, `reviewed_candidate_v2_freeze_gate_result_20260905.json` |
| CONFIRMED_NEGATIVE | — | **0** | — | rapport + kontrollert at ingen operatørfelt er utfylt |
| EXCLUDE (kandidat-v2) | — | 166 stems | — | rapport |
| RB / FS | ikke talt | — | — | utenfor aktiv `fp-tk-re-v1`; 9 reklassifiseringsforslag ifølge `OVERSIKT.md`, ikke kontrollert. Ukjent er ikke null. |
| Reverifisering | 121/121 unike `(run, review_id)` | — | — | kontrollert |

Fryseport `fp-tk-re-v1` (rapport, 05.09): TK 3 < 20, forhold 16:1 > 3:1,
0 bekreftede negative < 20, val og test mangler TK og negative.

**SHA-256-merknad:** `integrity_report.json` oppgir `56901aaf…` for
`_all_rows_121.json`, mens filen i checkout gir `5c56e93d…`. Jeg har
reprodusert `56901aaf…` ved å serialisere det samme innholdet med CRLF og uten
avsluttende linjeskift. Avviket skyldes linjeskift, ikke endrede data. De to
kildefilene `_all_rows.json` og `batch_06_supplement.json` stemmer eksakt med
de dokumenterte hashene. Fremtidige integritetshasher bør beregnes over
kanonisk JSON med LF.

## 3. Hva som har skjedd

| Dato | Hendelse |
|---|---|
| 19.08 | Tre treningsforsøk (flerklasse, FP, intern TK/RE). TK fikk 0 treff i alle. |
| 21.08 | Offline fryseport-simulering. Porten passerte på antall, men stikkprøven viste at TK-fasiten var feil (0 av 6). |
| 03.09–05.09 | Full gjennomgang av 361 TK og 229 RE, skeptisk reverifisering av 121 og kandidat-v2 med 3 TK og 48 RE. Porten feilet. |
| 06.09 | Vurderingspakke til Casper (20 TK, 30 kandidatnegative, videokobling for 64). |
| 13.09 | Claude-forslag på de 20 TK-ene: 14 USER_REVIEW (5 med ny boks), 6 EXCLUDE, 0 KEEP. Ikke fasit. |
| 10.10 | ESP32-kamerakontroller og reviewfiler committet. |
| 18.11 | `yolo_trainer/`: video → frames → merking → frosset datasett → port → trening. `create-admin` erstatter bootstrap-ruten. |
| 03.12 | `package-lock.json` oppdatert. |

## 4. Tester kjørt 2026-12-17

Miljø: Linux-sky, Python 3.13 i egen venv med pytest, fastapi, httpx,
opencv-python-headless, numpy, pillow og pyyaml. Uten ultralytics og torch,
uten GPU og uten prosjektets Windows-venv. Node 22 med `npm ci`.

| Testsett | Resultat |
|---|---|
| `yolo_trainer/tests` (pytest) | 36 bestått |
| `training/tests` (pytest) | 48 bestått. `test_split.py` kan ikke samles: den importerer `training/prepare_dataset.py`, som ble fjernet i `ba8f7a0`. Feilen fantes før denne gjennomgangen. |
| `server/` (pytest) | 29 bestått, 4 subtester bestått |
| `scripts.test_build_review_queue_manifest` | 4 OK |
| `app_server/server.test.mjs` | 3/3 |
| `src/lib/reportSnapshot.test.mjs` | 3/3 |
| `src/lib/modelRegistry.test.mjs` | 6/6 |
| `scripts/import_review_queue_manifest.test.mjs` | **1/2.** Testen kaller `/api/auth/bootstrap`, som ble fjernet i `05da2db`. |
| `npm run build` | OK |
| ESLint på `src`, `app_server`, `scripts` og konfigurasjonsfilene | **1 feil:** ubrukt `t` i `app_server/server.test.mjs:1280` |

Ikke kjørt: full `npm run lint` over hele repoet, `esp32_camera_controller/tests`,
noe på fysisk ESP32-maskinvare, `yolo_trainer` mot ekte video og trening.

## 5. Funn som krever handling

### A. `yolo_trainer` splitter per videofil, ikke per inspeksjon — verifisert i kode

`video_ingest.video_id()` lager ID fra filnavn og en hash av relativ sti, og
`dataset._split_groups()` splitter på denne ID-en. I videoindeksen
(`f_drive_video_index_20260906.json`) har **251 av 617 AM-grupper to eller
flere videoer**, og den største gruppen har 79 (1287 videoer totalt). Frames
fra samme inspeksjon kan derfor havne i både train og test. Det bryter
CLAUDE.md-kravet om inspeksjonsbasert splitt. Duplikatsjekken fanger det ikke,
fordi den bare ser etter byte-identiske bilder.

*Antakelse:* at `yolo_trainer` skal brukes på de samme videokildene som
indeksen beskriver.

**Forslag:** grupper på AM-kode fra filnavn eller sti. Faller ID-en tilbake
til video-ID, skal det telles og rapporteres i `gate_report.json`. Legg til en
test med to videoer fra samme AM-kode som skal havne i samme split.
`yolo_trainer/` er ikke låst og ligger innenfor Claudes arbeidsdeling.

### B. `yolo_trainer` regner tom labelfil som bekreftet negativ — regelkonflikt

`dataset.build_dataset()` gjør en tom `.txt` om til `negative=True`. Den
offline simulatoren fra 21.08 gjør det motsatte med vilje: tomme labelfiler
teller ikke uten et eget flagg. Hvis merkeverktøyet YOLO Trainer lager tomme
labelfiler når et bilde åpnes eller hoppes over, blir uvurderte frames til
bekreftede negative. Det bryter regelen «Umerket bilde er aldri automatisk
negativt».

*Ikke verifisert:* hvordan YOLO Trainer faktisk håndterer tomme labelfiler.

**Forslag:** bare `annotations/confirmed_negatives.txt` gir et bekreftet
negativt bilde. En tom labelfil uten markering regnes som umerket og telles
separat. Oppdater README og tester tilsvarende.

### C. Bootstrap-ruten er fjernet, men frontend og en test bruker den — verifisert i kode

`05da2db` fjernet `POST /api/auth/bootstrap`, men `/api/health` returnerer
fortsatt `requiresBootstrap`. `src/pages/Login.jsx`, `src/lib/AuthContext.jsx`
og `src/lib/api.js` kaller fortsatt ruten. På en tom database viser
innloggingssiden derfor et opprettelsesskjema som får 404. Dette er ikke
testet i nettleser. Det tilhører Codex; se
`FORSLAG_TIL_CODEX_BOOTSTRAP_20261217.md`.

### D. Personvern: adressebærende filer er committet — verifisert, kun antall

Repoet er privat (kontrollert via GitHub-API i dag). Commit `beac805` (10.10)
la likevel inn filer som prosjektets egne regler sa skulle forbli lokale:

| Fil (under `.codex_review/`) | Linjer med gate/vei + nummer |
|---|---:|
| `f_drive_video_index_20260906.json` | 998 |
| `casper_review_package_20260906/video_link_status.csv` | 35 |
| `sanitized_delivery_20260905/tk_re_postcheck_user_review_20260905.csv` | 2 |
| `casper_review_package_20260906/priority_tk_batch.csv` | 1 |

`casper_review_package_20260906/OVERSIKT.md` sier uttrykkelig at CSV-ene
«skal IKKE committes». Treffene er mønstertreff og er ikke vurdert manuelt
enkeltvis.

### E. ESP32: Wi-Fi-passord i klartekst i dokumentasjonen

`secrets.h` er riktig gitignorert, og `secrets.h.example` har plassholder.
Men `esp32_camera_controller/README.md` og `KABEL_LES_MEG.md` inneholder et
konkret passord. Erstatt det med en henvisning til `secrets.h`, og bytt
passordet på enhetene hvis det er i bruk.

### F. Mindre

- `.mcp.json` starter `chrome-devtools` via `cmd`, som bare finnes på Windows.
  Serveren feiler derfor i Linux-sky.
- `training/tests/test_split.py` er foreldet (se punkt 4).
- F:-disken rapporterte «Full Repair Needed» 06.09. Det er ukjent om dette er
  fulgt opp.

## 6. Rett spor — anbefalt rekkefølge

Problemet er datagrunnlaget for TK, ikke modellen og ikke koden.

**Tallkrav for `fp-tk-re-v1` med uendret RE (48):** TK ≥ 20 bokser (≥ 16 for
forholdet 3:1, så 20 er bindende) og ≥ 20 bekreftede negative, med TK og
negative i alle tre splitter.

**Gruppekrav — det som faktisk avgjør:** serverens splitt plasserer hver
inspeksjonsgruppe uavhengig i test med 15 % og i val med 15 %
(`sha256(seed:gruppe) % 100`). Sannsynligheten for at TK havner i både val og
test ved fast frø 42 er:

| Uavhengige TK-grupper | P(TK i både val og test) |
|---:|---:|
| 5 | 0,28 |
| 10 | 0,63 |
| 15 | 0,83 |
| 20 | 0,92 |
| 25 | 0,97 |

Dette er en sannsynlighetsvurdering før splitten er kjent, ikke en garanti.
Frøet skal ikke byttes for å få porten til å passere. **Praktisk mål: minst
20 nye, sikre TK-bokser fra minst 15–20 ulike inspeksjoner**, og tilsvarende
spredning for negative bilder.

### Steg

1. **Casper, kort økt (stillbilder):** fyll ut
   `casper_review_package_20260906/vurdering_claude_tk_20260913.csv` (20 TK) og
   `candidate_negative_batch.csv` (30 helbilder, TK og RE). Med ≥ 20
   bekreftede negative fra nok grupper er negativkravet sannsynligvis dekket.
   TK-kravet blir det ikke.
2. **Casper, ett svar:** er `YOLO_normaler_godkjent` (837 bilder) eksplisitt
   gjennomgått for både TK og RE? Et ja kan løse negativkravet helt.
3. **Claude:** rett 5A og 5B i `yolo_trainer/` med tester, før noen merker
   med verktøyet.
4. **Ny TK-innsamling med `yolo_trainer`:** velg videoer fra inspeksjoner med
   kjente stikkledninger, trekk ut frames og merk TK tett rundt
   tilkoblingspunktet. Mål: minst 15–20 inspeksjoner.
5. **Codex:** bootstrap/innlogging, importtesten og lintfeilen (5C).
6. **Når data finnes:** bygg kandidat-v3 i ny mappe, kontroller proveniens,
   geometri, duplikater og gruppesplitt, og kjør porten med frø 42. Trening er
   et senere, separat vedtak etter bestått port.

## 7. Beslutninger som trenger Casper

| # | Beslutning | Anbefaling |
|---|---|---|
| 1 | Skal Claude rette 5A (inspeksjonssplitt) og 5B (negativregel) i `yolo_trainer` nå? | Ja, før noen merker med verktøyet. |
| 2 | Er `YOLO_normaler_godkjent` eksplisitt gjennomgått for TK og RE? | Bekreft skriftlig, eller kontroller først et utvalg på 30. |
| 3 | Adressebærende filer i repoet (5D) | Fjern dem fra HEAD i en ny commit og legg dem i `.gitignore`. Vurder historikkrensing senere, koordinert med Codex. |
| 4 | Wi-Fi-passord i ESP32-dokumentasjonen (5E) | Fjern det fra dokumentasjonen og bytt passordet. |
| 5 | Hvor skal ny TK-data komme fra? | Inspeksjoner med kjente stikkledninger, via `yolo_trainer`. Minst 15–20 inspeksjoner. |
| 6 | Status for F:-disken | Sikkerhetskopier før videre uttrekk fra den. |
