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
  lib/anthropic.js, gemini.js   Kaller Anthropic/Google direkte fra klienten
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

1. **Claude** (Anthropic, standard) — sender frames direkte fra enheten til Anthropic sin API.
2. **Gemini** (Google) — samme mønster, gratis kvote.
3. **YOLOv8** — kjører mot en selvhostet FastAPI-server (Render/Railway/Docker/egen VM).
   Serveren har også trenings-endepunkter: brukerens bekreftede funn i appen kan
   sendes til `/train` for å finetune en egen deteksjonsmodell, slik at man over
   tid kan gå bort fra betalte cloud-kall.

Alle tre er **bring-your-own-key** — nøkler/URL legges inn i Innstillinger og
lagres kun lokalt på enheten (`localStorage`), ikke i et delt backend.
Se [ANDROID_BYGG.md](ANDROID_BYGG.md) for hvorfor en delt nøkkel aldri bør
bakes inn i en distribuert APK.

## Kom i gang

```bash
npm install
npm run dev          # web, http://localhost:5173
```

Legg Anthropic-nøkkel i `.env` (kun for lokal utvikling, se `.env.example`)
eller under Innstillinger i appen.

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
- `APP_ALLOWED_ORIGINS`: kommaseparerte nettleser-origin som får bruke API-et.

Ved import av en ny review-kø tar serveren automatisk én full databasebackup
før køen opprettes, og en ny backup rett før kontrollert cutover. Begge
registreres med SHA-256 og størrelse. Cutover blokkeres dersom backupen fra før
importen mangler eller ikke består integritetskontrollen.

Datasett-API-et bruker versjonerte taksonomier fra den autoritative filen
`server/dataset_taxonomies.json`. Node-serveren og Python-treningen leser den
samme filen. `GET /api/dataset-taxonomies` viser klassekart, evalueringsnøkler,
frysekrav og om treningspipelinen støtter hver versjon:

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

## Status på egentrent YOLO-modell

Repoet inneholder flere treningskjøringer med svært ulikt resultat:

| Kjøring | Datasett | Epoker | mAP50 | mAP50-95 | Precision | Recall |
|---|---|---|---|---|---|---|
| `runs/detect/training_run/run` | App-eksportert (korrekt taksonomi, 32 klasser) | 50 | **0,68** | 0,59 | 0,88 | 0,58 |
| `runs/detect/train`, `train-2` | `zapit_bilder`-lignende eksport fra `Downloads/yolo_dataset` | 50 | 0,30 | 0,30 | 0,56 | 0,31 |

Den svake kjøringen brukte data eksportert fra `zapit_bilder/` — en mappe med
~9300 bilder sortert på en **annen kodetaksonomi** (2-bokstavskoder som `TK`,
`RE`, `IF`, `UB`, `VN` …) enn den appen faktisk trener og predikerer mot
(`CLASS_MAP` i `server/main.py`, 3-bokstavs WRc-koder som `CRL`, `BAB`, `DEB`).
Fordelingen i `zapit_bilder/` er dessuten svært skjev (TK: 2450 bilder, flere
klasser med kun 1–5 bilder), noe som forklarer den lave presisjonen/recall.

**Konsekvens:** `zapit_bilder/` er per i dag et ubrukt datasett — det matcher
ikke klasseskjemaet appen bruker, og bør enten (a) mappes om til
WRc-kodene i `observations.js`/`CLASS_MAP` før det brukes til trening, eller
(b) la det ligge og heller vokse det appgenererte datasettet (Dataset-fanen),
som er det som faktisk ga den brukbare modellen (mAP50 0,68).

## Sikkerhet

- API-nøkler er bring-your-own-key og lagres kun lokalt — se over.
- `server/main.py` har **ingen autentisering**. `ALLOWED_ORIGINS`
  (kommaseparert) kan settes som miljøvariabel for å begrense hvilke
  nettsteder som kan lese svar fra serveren via nettleser; dette stopper ikke
  direkte kall (curl o.l.) siden serveren ikke krever nøkkel. Server er ment
  for privat, selvhostet bruk (én bruker/firma per instans).
