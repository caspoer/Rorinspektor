# Rørinspektør

Web-/Android-app for rørinspeksjon av avløp/kloakk. Feltoperatør filmer inni
røret, appen trekker ut frames fra videoen, en AI-motor foreslår avvik iht.
**NS-EN 13508-2 / RIN T25:2012**-standarden (WRc-kodeverk: CRL, BAB, DEB, JAC
osv.), operatøren bekrefter/korrigerer funnene, og appen genererer en PDF-/
Excel-rapport.

## Arkitektur

```
src/            React 19 + Vite frontend (Capacitor → Android APK)
  pages/        Jobb → NewJob → Analyze → Review → Report, pluss Dataset/Settings
  lib/ai.js     Velger AI-motor basert på innstilling (claude | gemini | yolo)
  lib/anthropic.js, gemini.js   Lager AI-forespørselen; lib/aiApi.js sender den til app_server
  lib/yolo.js   Kaller egen FastAPI-server for lokal/egentrent deteksjon
  lib/storage.js  Jobber/innstillinger i localStorage, treningsdatasett i IndexedDB

server/         FastAPI + Ultralytics YOLOv8 — valgfri selvhostet inferens-/treningsserver
  main.py       /analyze (deteksjon), /train (+ /train-material), /health
  render.yaml   Render.com Blueprint-deploy (server/ som rootDir)

app_server/     Node.js-appserver for innlogging, SQLite, opplasting, review-kø,
                fryste datasettversjoner, modellregister og rapporthistorikk

training_run/, runs/, server/runs/   Lokale treningskjøringer (ikke i git, se .gitignore)
zapit_bilder/   ~9300 rå bilder sortert i mapper per skadekode (ikke i git)
colab_yolo_training.ipynb   Tren YOLOv8 på GPU i Google Colab fra app-eksportert datasett
```

**Tre AI-motorer, valgfritt per bruker** (Innstillinger → AI-motor):

1. **Claude** (Anthropic, standard) — sender frames via `app_server` til Anthropic sin API.
2. **Gemini** (Google) — samme mønster.
3. **YOLOv8** — kjører mot en selvhostet FastAPI-server (Render/Railway/Docker/egen VM).
   Serveren har også trenings-endepunkter: brukerens bekreftede funn i appen kan
   sendes til `/train` for å finetune en egen deteksjonsmodell, slik at man over
   tid kan gå bort fra betalte cloud-kall.

Nøklene til Claude og Gemini ligger bare på appserveren
(`APP_ANTHROPIC_API_KEY` og `APP_GEMINI_API_KEY`). Klienten kaller
`POST /api/ai/claude` eller `/api/ai/gemini`, som krever innlogging, og får bare
teksten tilbake. Modellen velges på serveren. URL til YOLO-serveren legges
fortsatt inn i Innstillinger.

## Kom i gang

```bash
npm install
npm run dev          # web, http://localhost:5173
```

Appen krever også at appserveren kjører (`npm run app-server`). Legg AI-nøklene i
`.env` i prosjektmappen, se `.env.example`. Bruk aldri `VITE_` foran en nøkkel,
for slike verdier bygges inn i klienten.

For Android-bygg, se [ANDROID_BYGG.md](ANDROID_BYGG.md).
For YOLO-serveren, se [server/README.md](server/README.md).

## Delt Node.js-appserver

Den delte arbeidsflyten for brukere, rapporthistorikk, Zapit-review og
reproduserbare datasettversjoner kjøres separat fra Vite-klienten:

```powershell
npm run app-server
```

Viktige servervariabler:

- `APP_DB_PATH`: SQLite-databasen. Standard er `app_data/rorinspektor.sqlite`.
- `APP_STORAGE_DIR`: opplastede videoer, bilder, modeller og rapporter.
- `APP_BACKUP_DIR`: varig mappe for databasebackuper. Standard er `backups`
  ved siden av `APP_DB_PATH`.
- `APP_OPERATIONAL_MODEL_DIR`: katalogen der en eksplisitt godkjent modell
  distribueres som `best.pt` og `model_contract.json`. Standard er `server/`.
- `APP_ALLOWED_ORIGINS`: kommaseparerte nettleser-origin som får bruke API-et.
- `APP_ANTHROPIC_API_KEY` og `APP_GEMINI_API_KEY`: AI-nøkler. Uten nøkkel er
  motoren slått av, og appen viser at den ikke er satt opp.
- `APP_ANTHROPIC_MODEL` og `APP_GEMINI_MODEL`: valgfri overstyring av modell.

`npm run app-server` leser `.env` hvis filen finnes (krever Node.js 22.16 eller nyere).

Ved import av en ny review-kø tar serveren automatisk én full databasebackup
før køen opprettes, og en ny backup rett før kontrollert cutover. Begge
registreres med SHA-256 og størrelse. Cutover blokkeres dersom backupen fra før
importen mangler eller ikke består integritetskontrollen.

Datasett-API-et bruker versjonerte taksonomier fra den autoritative filen
`server/dataset_taxonomies.json`. Node-serveren og Python-treningen leser den
samme filen. `GET /api/dataset-taxonomies` viser klassekart, evalueringsnøkler,
operasjonelle aggregater, frysekrav og om treningspipelinen støtter hver
versjon. `FP` er versjonert som nøyaktig TK ∪ RE; RB og FS forblir separate
interne funn:

- `fp-tk-re-v1` er dagens aktive og trenbare TK/RE-kontrakt.
- `pipe-findings-v2-draft` gjør datasettlagring og kontrollport klar for TK, RE,
  rørbrudd (`rorbrudd`) og forskjøvet skjøt (`skjot_forsk`). Python-byggeren,
  treningskontrakten, modellevalueringen og klienteksporten bruker samme
  klasse-ID-er. `draft` betyr at taksonomien fortsatt kan utvides i en ny
  versjon; den skal ikke brukes til slutt-trening før et faktisk datasett
  tilfredsstiller fryseporten.

Fryseporten beregner klassefordelingen fra valgt taksonomi, krever minst 20
bokser per klasse, maksimalt 3:1 klasseubalanse, minst 20 eksplisitt bekreftede
normalbilder og representasjon av alle klasser samt normalbilder i train, val
og test. Review-køen for Zapit er fortsatt en separat, låst TK/RE-arbeidsflyt.

En registrert modell er bare en kandidat. `POST /api/models/:id/activate`
krever administratorrolle og eksplisitt operatørgodkjenning av subtype-rapport,
visuell missrapport, valideringsterskel og utrulling. Aktiveringen blokkeres ved
null treff for en intern klasse, endrede artefaktbytes, avvikende datasettbevis
eller en taksonomi som fortsatt har `draft`-status. Ved godkjenning skrives en
SHA-256-verifisert modellkontrakt atomisk; forrige modell og kontrakt bevares i
`model_backups/`. Python-serveren må startes på nytt før den nye modellen tas i
bruk. `GET /api/models/active` viser den registrerte operasjonelle modellen.

Modellregistreringen krever også en maskinlesbar visuell missanalyse ved både
den frosne offisielle terskelen og en lav diagnostisk terskel. Hvert udekket
fasitfunn må vise inspeksjonsgruppe, overlay-referanse, prediksjonstellinger,
nærmeste confidence/IoU og én av kategoriene `no_response`, `low_confidence`,
`localization_error`, `wrong_structure`, `evaluator_error` eller
`ground_truth_problem`. Antallet caser må være nøyaktig likt rapportert antall
miss per valgt internklasse. Lavterskelresultatet kan forklare et miss, men kan
aldri endre den offisielle terskelen. Kandidater med uløst evaluatorfeil eller
fasitproblem kan registreres for sporbarhet, men kan ikke aktiveres før fasit
eller evaluator er rettet og evalueringen er kjørt på nytt.

## Status på egentrent YOLO-modell

Den dokumenterte TK/RE-baselinen ligger under
`runs/fp_internal_tk_re/yolo26n_tk_re_internal_v3_640_e80_20260819/` med
reproduksjonspakke og `best.pt` fra epoke 38. Den offisielle terskelen ble valgt
på valideringssettet og fryst til `0.1578405499458313`. Subtype-resultatet
`TK: 0/6` på fire inspeksjonsgrupper viser TK-kollaps. Baselinevektene bevares
som sammenligningsgrunnlag, men modellen er ikke kvalifisert for operasjonell
aktivering.

En fil som tilfeldigvis heter `server/best.pt` regnes aldri som baselinen eller
som godkjent modell. Python-serveren krever at filens eksakte SHA-256,
klassekart, taksonomi og frosne terskel samsvarer med en godkjent
`model_contract.json`. Zapit-bilder kan først inngå etter eksplisitt visuell
gjennomgang, standardiserte TK/RE-bokser, duplikatkontroll og inspeksjonsbasert
frysing. Bare bilder som operatøren uttrykkelig godkjenner som `NEGATIVE` brukes
som harde negativer; umerkede, ventende eller uklare bilder blir aldri automatisk
negative. Zapit-køens vurderinger er bundet til `fp-tk-re-v1` og kan ikke
promoteres til flerklassedatasett, fordi «ingen TK/RE» ikke betyr «ingen RB/FS».

## Sikkerhet

- AI-nøkler ligger bare i miljøet til `app_server`, aldri i klienten — se over.
- `server/main.py` har **ingen autentisering**. `ALLOWED_ORIGINS`
  (kommaseparert) kan settes som miljøvariabel for å begrense hvilke
  nettsteder som kan lese svar fra serveren via nettleser; dette stopper ikke
  direkte kall (curl o.l.) siden serveren ikke krever nøkkel. Server er ment
  for privat, selvhostet bruk (én bruker/firma per instans).
