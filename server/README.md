# Rørinspektør YOLO Server

FastAPI-server som kjører YOLOv8 inference + auto-trening for rørinspeksjonsappen.

---

## Velg en deploy-metode

### A. Render.com (anbefalt — gratis tier funker)

1. Push dette repoet til GitHub (allerede gjort hvis du har lest dette)
2. Gå til https://render.com → **New → Blueprint**
3. Koble repoet — Render leser automatisk `render.yaml` fra rotmappen og setter opp tjenesten
4. Vent ~5 min på første build
5. Kopier URL-en (f.eks. `https://rorinspektor-yolo.onrender.com`)
6. I appen: **Innstillinger → AI-motor → YOLOv8 → lim inn URL → Lagre**

> Gratis-tieren sovner etter 15 min inaktivitet og bruker ~30s på å våkne. For produksjon: oppgrader til Starter ($7/mnd).

### B. Docker lokalt (test på egen maskin)

```bash
cd server
docker compose up --build
# Server tilgjengelig på http://localhost:8000
```

Sett URL i appen til `http://<din-pc-ip>:8000` (telefonen må være på samme nettverk).

### C. Railway.app

1. https://railway.app → New Project → Deploy from GitHub
2. Sett Root Directory: `server`
3. Railway plukker opp Dockerfile automatisk
4. Klikk Generate Domain — bruk den URL-en i appen

### D. Manuelt på egen Linux-server

```bash
cd server
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

---

## Bruk fra appen

1. Sett server-URL i Innstillinger
2. Bygg datasett ved å analysere video med Claude/Gemini og bekrefte funn
3. Gå til Datasett-fanen → **🚀 Tren YOLO** — datasettet sendes til serveren
4. Server trener i bakgrunnen (1–3 timer på CPU, ~10 min på GPU)
5. Når treningen er ferdig ligger vektene som en kandidat i den versjonerte
   kjøringsmappen. Serveren velger den offisielle terskelen utelukkende på
   valideringssettet, fryser den og kjører deretter subtype-evaluering på det
   urørte testsettet. Testsettet brukes aldri til terskelvalg.
6. Datasett-siden kan hente den ferdige kandidatpakken, kontrollere SHA-256 og
   registrere den i Node-modellregisteret. Registrering aktiverer ikke modellen.
7. Kandidaten aktiveres først etter visuell miss-gjennomgang og eksplisitt
   administratorgodkjenning av alle fire kontrollpunktene.

---

## API

| Endepunkt | Beskrivelse |
|-----------|-------------|
| `GET /health` | Status + valgt modell |
| `POST /analyze` | Send frames, få tilbake observasjoner |
| `POST /train` | Start trening med datasett |
| `GET /training-status` | Live status (phase, epoch, errors) |
| `GET /training-candidate/manifest` | Offentlig kandidatmanifest uten lokale filbaner |
| `GET /training-candidate/artifacts/{artifact_key}` | Hent allow-listet `weights`, `subtypeReport` eller `visualMissReport` |
| `GET /docs` | Swagger UI |

## Versjonert treningskontrakt

`dataset_taxonomies.json` er felles kontrakt med Node-appserveren. Den låser
YOLO-ID, klassenavn, evalueringsnøkler, operasjonelle aggregater og frysekrav
per taksonomiversjon. `FP` er eksplisitt definert som nøyaktig TK ∪ RE; RB og
FS er egne interne funn og blir ikke stille lagt inn i FP. Treningsserveren
avviser et kall dersom klassekart, aggregater, seed, frysepolicy eller
taksonomiversjon avviker fra det fryste manifestet.

Støttede kontrakter:

- `fp-tk-re-v1`: TK og RE.
- `pipe-findings-v2-draft`: TK, RE, RB (`rorbrudd`) og FS (`skjot_forsk`).

V2-koden er treningsklar, men navnet `draft` er bevisst: ingen slutt-trening
skal kjøres før det konkrete fireklassedatasettet passerer hele fryseporten.

## Sikkerhet

Serveren har ingen autentisering — alle med URL-en kan kalle `/analyze` og
`/train`. Sett miljøvariabelen `ALLOWED_ORIGINS` (kommaseparert liste, f.eks.
`https://din-app.example.com,capacitor://localhost`) for å begrense hvilke
nettsteder nettlesere lar lese svar fra serveren. Standard er åpent (`*`).

## Modell

- Operasjonell analyse krever både `YOLO_MODEL_PATH` og
  `YOLO_MODEL_CONTRACT_PATH`. Standardbanene er henholdsvis `server/best.pt`
  og `server/model_contract.json`.
- Kontrakten må være godkjent, inneholde modellfilens eksakte SHA-256,
  taksonomi og klassekart, samt en frossen terskel valgt på valideringssettet.
- Den svært lave terskelen (for eksempel `0.001`) er kun diagnostisk og kan
  ikke brukes som offisiell terskel.
- Serveren avviser analyse dersom filene mangler, SHA-256 eller klassekart
  avviker, eller kontrakten ikke har status `approved`. Det finnes ingen
  generell COCO-fallback i operasjonell modus.
- `/train` produserer kandidatvekter i `server/training_runs/<run_id>/`, men
  overskriver aldri den aktive modellen og laster aldri kandidaten automatisk.
- Etter trening kjøres én lavterskelprediksjon på valideringssettet. Den
  offisielle terskelen velges deterministisk etter makro-F1, deretter recall,
  precision og høyeste terskel ved likhet. Først etter at denne terskelen er
  fryst, åpnes testsettet og subtype-/missrapportene produseres.
- Kandidatpakken inneholder `best.pt`, `threshold_selection.json`,
  `subtype_report.json`, `visual_miss_report.json`, en operatørlesbar
  `visual_miss_report.pdf`, overlays og `candidate_registration.json` med seed,
  datasettfingeravtrykk, klassekart, miljøversjoner og SHA-256.
- En modellkontrakt skal først opprettes etter at subtype-evaluering og visuell
  missrapport er godkjent. Missrapporten har ett strukturert case per utekket
  fasitfunn med overlay, prediksjoner ved begge terskler, nærmeste confidence og
  IoU, samt årsakskategori. Uløste evaluator- og fasitproblemer blokkerer
  aktivering. Den dokumenterte baselinen med TK-kollaps er derfor ikke
  kvalifisert for operasjonell aktivering.
- Node-appserveren kan utføre den kontrollerte aktiveringen gjennom
  `POST /api/models/:id/activate`. Sett `APP_OPERATIONAL_MODEL_DIR` til samme
  katalog som `YOLO_MODEL_PATH` og `YOLO_MODEL_CONTRACT_PATH` peker inn i.
  Aktivering krever administrator og fire eksplisitte kontrollbekreftelser,
  blokkerer subtype-kollaps og `draft`-taksonomier, og tar vare på forrige
  modell/kontrakt i `model_backups/`. Start Python-serveren på nytt etter en
  godkjent aktivering; den laster aldri den nye modellen automatisk.
