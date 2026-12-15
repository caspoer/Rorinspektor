# Forslag: sikre YOLO-serveren før feltbruk

Dato: 2026-12-15. Skrevet av Claude på oppdrag fra Casper («Rett sikkerhetsfunnene i server/main.py» → «Ja, skriv forslaget»).
Status: **godkjent av Casper 2026-12-15** («Ja, godkjenn A1–A4»). Gjennomføres som steg 2b i porten. Oppdraget til Codex står i `STEG2B_BRIEF.md`. Ingen kode er endret ennå.
Gjelder: `server/main.py` slik den er på `claude/feltklar-port` @ `31961475f`. Linjenumrene under gjelder den versjonen.

Hvorfor dette er et forslag: `server/main.py` og `src/lib/yolo.js` er låst for Claude (`CLAUDE.md`). Unntaket for porten gir bare Codex lov til å endre dem. Planen (`PLAN.md`, punkt 8 «Risiko») nevner CORS, `0.0.0.0` og manglende autentisering, men har ikke et steg som retter dem.

---

## 1. Kort fortalt

Serveren har ingen innlogging. Alle som når adressen, kan:

- starte trening (`/train`, `/train-material`), og materialmodellen tas i bruk automatisk etterpå;
- laste ned kandidatvekter og rapporter (`/training-candidate/artifacts/*`);
- sende inn video og bilder i ubegrenset størrelse;
- lese lokale filstier og interne feilmeldinger via `/health`.

Forslaget er en **servernøkkel** som kreves på alt unntatt en nedstrippet `/health`. I tillegg:
- strammere CORS;
- lytting på `127.0.0.1` som standard;
- størrelsesgrenser og bedre feilmeldinger;
- lås rundt start av trening.

Appen får et felt for nøkkelen og sender den med alle kall.

Den gamle feltklar-grenen hadde også `POST /model`, som tok imot en `.pt`-fil og lastet den med pickle (`torch.load(weights_only=False)` i ultralytics 8.4.60). Det ga mulighet for kodekjøring. **Det endepunktet finnes ikke på denne grenen og skal ikke flyttes over.**

---

## 2. Funn (kontrollert mot koden)

| # | Funn | Hvor | Konsekvens på jobben |
| --- | --- | --- | --- |
| F1 | Ingen autentisering på noen endepunkter | hele `main.py` (`server/README.md`, avsnittet «Sikkerhet», sier det selv) | Alle på samme nett, eller på internett ved Render, kan trene, laste ned vekter og bruke serveren. |
| F2 | `/train-material` tar i bruk ny `best_material.pt` uten kontroll | `main.py:903-906`, `:916-928` | Hvem som helst kan bytte materialmodellen som brukes i `/analyze` (`:413-438`). |
| F3 | `/health` viser hele `_training_state` | `main.py:296-297` | `artifact_dir` og `registration_manifest.files.*.path` er lokale filstier. `/training-status` skjuler dem med vilje (`:779-786`), men `/health` gjør det ikke. `/health` viser også `str(error)` fra kontrakten (`:290`). |
| F4 | CORS er `*` som standard, alle metoder og alle headere | `main.py:50-58` | En hvilken som helst nettside i nettleseren kan lese svarene. Dette er ikke hovedvernet (nøkkelen er det), men standarden bør være snever. |
| F5 | Lytter på alle nettverkskort | `main.py:947` (`0.0.0.0`), `start_server.bat` kjører `main.py` direkte | Serveren er synlig på hele nettet PC-en er koblet til, også på offentlig Wi-Fi. |
| F6 | Hele videoen leses inn i minnet | `main.py:315` (`await file.read()`) | Store filer kan ta all RAM og stoppe serveren. |
| F7 | Ingen kontroll av `interval_seconds` og `max_width` | `main.py:304-306`, `:325` | `interval_seconds=0` gir `step=1`, og da blir *hvert* bilde kodet og holdt i minnet. |
| F8 | `/analyze`: ingen grense på antall bilder, og ødelagt base64 eller bilde gir HTTP 500 | `main.py:372-374` | Én dårlig ramme krasjer hele kallet uten forståelig melding. |
| F9 | Kappløp ved start av trening | `main.py:735-741`, `:918-922` | To raske kall kan begge se `running == False` og starte to treninger samtidig, i samme mappe. |
| F10 | `/docs` og `/openapi.json` er åpne | FastAPI-standard | De viser hele API-et. Lav risiko, men unødvendig. |

---

## 3. Endringer i `server/main.py` (Codex, låst fil)

### S1. Servernøkkel

- Les nøkkelen i denne rekkefølgen:
  1. miljøvariabelen `YOLO_SERVER_KEY`;
  2. filen i `YOLO_SERVER_KEY_FILE`, med `SERVER_DIR / ".server_key"` som standard.
- Nøkkelen må være minst 32 tegn. Kortere eller manglende nøkkel betyr at serveren **ikke** er konfigurert.
- Kravet gjelder **alle** forespørsler unntatt `GET /health` og CORS-forhåndsforespørsler (`OPTIONS`).
  - Appen sender `Authorization: Bearer <nøkkel>`.
  - Sammenlign med `hmac.compare_digest`, ikke med `==`.
- Mangler nøkkel i forespørselen, eller er den feil, svar `401` med `{"detail": "Mangler eller feil servernøkkel. Legg den inn i Innstillinger."}`.
- Er serveren ikke konfigurert, svar `503` med `{"detail": "Serveren mangler servernøkkel (YOLO_SERVER_KEY). Se server/README.md."}`. Serveren skal aldri åpne seg fordi nøkkelen mangler.
- Gjør det som HTTP-middleware, ikke som en dependency på hvert endepunkt. Da blir nye endepunkter beskyttet automatisk.
- Rekkefølge: CORS-middleware må ligge **ytterst**, slik at `401`/`503` også får CORS-headere og appen kan vise meldingen. I Starlette legger `add_middleware` den sist lagt til ytterst. Legg derfor nøkkel-middleware til før CORS.
- Kravet gjelder også fra `127.0.0.1`. Grunnen: en nettside i nettleseren på samme PC kan sende en «enkel» multipart-POST til `http://localhost:8000/extract-frames` uten CORS-forhåndsforespørsel. CORS hindrer bare at siden leser svaret, ikke at kallet utføres.
- Bare i `if __name__ == "__main__":`: finnes ingen nøkkel, lag en med `secrets.token_urlsafe(32)`, skriv den til `.server_key`, og skriv ut én linje: «Servernøkkel: … (lim inn i Innstillinger i appen)».
  - Filen skal kunne leses bare av brukeren, så langt Windows tillater det.
  - Under `uvicorn main:app` (Render, Docker) lages ingen nøkkel. Der gjelder `503` til nøkkelen er satt.

### S2. Nedstrippet `/health`

- Offentlig svar: `{"status": "ok", "keyConfigured": bool, "operationalReady": bool}`. Ingen stier, ingen feiltekst og ingen treningsstatus.
- Flytt dagens fulle innhold til et nytt endepunkt, `GET /status`, som krever nøkkel. Bruk samme filtrering som `/training-status` (`artifact_dir: None`, manifest uten `path`). Bruk gjerne `_public_candidate_manifest` (`:789-793`).
- `render.yaml` bruker `healthCheckPath: /health`, så `/health` må fortsatt svare `200` uten nøkkel.

### S3. CORS

- Les `ALLOWED_ORIGINS` som i dag, men endre standarden fra `*` til `http://localhost:5173,https://localhost,capacitor://localhost`:
  - `http://localhost:5173` er Vite-utvikling, som også er standarden i `app_server/server.mjs:2163`;
  - `https://localhost` er Android-appen, fordi `capacitor.config.json` har `androidScheme: "https"`;
  - `capacitor://localhost` er iOS.
- `*` brukes bare hvis den står eksplisitt i miljøet.
- `allow_methods=["GET", "POST"]`, `allow_headers=["Authorization", "Content-Type"]` og `allow_credentials=False`.
- Merk: `CapacitorHttp` er slått på i `capacitor.config.json`. Da går kallene fra mobilappen via native HTTP, og CORS gjelder ikke. Det er nøkkelen som verner, ikke CORS.

### S4. Lytteadresse

- `__main__`: `host = os.environ.get("YOLO_SERVER_HOST", "127.0.0.1")` og `port = int(os.environ.get("YOLO_SERVER_PORT", "8000"))`.
- For telefon på samme nett må `YOLO_SERVER_HOST=0.0.0.0` (eller PC-ens lokale IP) settes eksplisitt. Se S8 for `start_server.bat`.
- Render og Docker bruker `uvicorn ... --host 0.0.0.0` på kommandolinjen og påvirkes ikke. Der verner nøkkelen.

### S5. Størrelsesgrenser og inndata

- `/extract-frames`:
  - Skriv opplastingen til tempfilen i biter på 1 MiB (`await file.read(1024 * 1024)` i løkke), ikke alt på én gang.
  - Stopp med `413` når `YOLO_MAX_VIDEO_MB` er nådd. Standard: 4096.
  - Slett tempfilen også ved avbrudd. Dagens `finally` gjør det, og det skal beholdes.
- `/extract-frames`: avvis med `422` når:
  - `interval_seconds` ikke er endelig eller ligger utenfor `0.1 ≤ x ≤ 600`;
  - `hastighet` er negativ eller ikke endelig;
  - `max_width` ligger utenfor `64 ≤ x ≤ 3840`.
- `/analyze`:
  - Høyst `YOLO_MAX_ANALYZE_FRAMES` bilder per kall. Standard: 50. Appen sender 10 (`yolo.js` `BATCH_SIZE = 10`).
  - Høyst 15 MB base64 per bilde.
  - Ødelagt base64 eller bilde gir `422` med bildets nummer, ikke `500`. Dekod alle bildene før modellen kjøres, slik at det ikke blir delvise resultater. Den gamle feltklar-grenen gjorde det slik.
- Grense på kroppen i JSON-kall, sjekket mot `Content-Length` før parsing:
  - `/analyze`: `YOLO_MAX_ANALYZE_MB`, standard 200;
  - `/train` og `/train-material`: `YOLO_MAX_TRAIN_MB`, standard 2048. Hele datasettet sendes som base64 i ett kall.
  - Over grensen gir `413`.
  - Mangler `Content-Length` på en POST, tell bytene mens kroppen leses, og avbryt med `413` når grensen er passert. Nettleser og `CapacitorHttp` sender alltid `Content-Length`, så dette rammer ikke appen.

### S6. Lås rundt start av trening

- Én `threading.Lock` per treningstype.
- Inne i låsen: sjekk `running`, sett `running = True` og `phase = "queued"`, og legg først deretter til bakgrunnsjobben.
- Hvis `_validate_training_provenance` feiler, må `running` ikke bli stående som `True`. Valider før låsen tas, eller tilbakestill i `except`.

### S7. `/docs` og `/openapi.json`

- `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)` som standard.
- `YOLO_SERVER_DOCS=1` slår dem på igjen. De krever da nøkkel, via S1.
- README (`/docs` i API-tabellen) oppdateres tilsvarende.

### S8. Ingen videodekoding i skyen (følger av B3)

- Ny miljøvariabel `YOLO_ENABLE_VIDEO_DECODER`, standard `1`.
- Er den `0`, svarer `/extract-frames` med `403` og meldingen «Videodekoding er slått av på denne serveren. Originalvideo skal ikke forlate det lokale nettet.»
- `render.yaml` setter `0`. Da kan ikke en skytjeneste ta imot råvideo, selv om appens adressekontroll skulle svikte.

---

## 4. Endringer i appen

**`src/lib/yolo.js` (Codex, låst fil)**
- Ny hjelpefunksjon `serverHeaders(extra)`. Den gir `Authorization: Bearer <getSettings().yoloServerKey>` når nøkkelen finnes.
- Brukes i alle ni kall: `/analyze` (`:76`), `/train` (`:168`), `/extract-frames` (`:208`), `/training-status` (`:223`), `/training-candidate/manifest` (`:234`), `/training-candidate/artifacts/*` (`:247`), `/train-material` (`:267`), `/training-status-material` (`:285`) og `/export-material-classes` (`:297`).
- Ved `401` eller `503`: vis serverens `detail` («Mangler eller feil servernøkkel …») i stedet for den generelle meldingen.
- `getTrainingStatus` og de to andre statusfunksjonene returnerer i dag `null` ved feil. Ved `401` skal de kaste en feil med meldingen, ellers ser det ut som om serveren ikke svarer.

**`src/pages/Settings.jsx` (Claude, ikke låst)**
- Nytt felt «SERVERNØKKEL» (`type="password"`, `autoComplete="off"`) under YOLO-serveradressen. Det lagres som `yoloServerKey` i den lokale innstillingen (`ri_settings`, bare på enheten), med `saveSection([... 'yoloServerKey'])`.
- Hjelpetekst: «Vises i vinduet når serveren startes på PC-en, og ligger i server/.server_key.»
- Samme nøkkel brukes for den lokale videodekoderen. Det er samme serverprogram.

**`src/lib/localVideoDecoder.js` / `frameExtractor.js` (Claude, ikke låst)**
- `/extract-frames` mot `localDecoderUrl` må sende samme header.
- **Merk:** Disse filene, og `Settings.jsx`, `Analyze.jsx` og `server/README.md`, har ucommittede endringer fra steg 6 i arbeidstreet. Denne delen tas etter at steg 6 er gått gjennom og committet, for å unngå kollisjon.

**Ikke endret:** `storage.js`. Innstillingene ligger bare i `localStorage` (`storage.js:214-224`) og synkes ikke til appserveren. Nøkkelen lagres på samme måte som Anthropic-nøkkelen i dag, i klartekst på enheten.

---

## 5. Andre filer (Claude, ikke låst)

- `server/start_server.bat`:
  - Standard er bare denne PC-en.
  - `start_server.bat lan` setter `YOLO_SERVER_HOST=0.0.0.0` og skriver ut PC-ens lokale IP-adresse og nøkkelen.
- `.gitignore` og `server/.dockerignore`: legg til `server/.server_key` og `.server_key`.
- `render.yaml`, under `envVars`:
  - `YOLO_SERVER_KEY` med `generateValue: true`;
  - `ALLOWED_ORIGINS` med `sync: false`;
  - `YOLO_ENABLE_VIDEO_DECODER: "0"`.
- `server/docker-compose.yml`: `environment: YOLO_SERVER_KEY: ${YOLO_SERVER_KEY:?Sett YOLO_SERVER_KEY}`. Da stopper `docker compose up` uten nøkkel.
- `server/README.md`: skriv om avsnittet «Sikkerhet» (nøkkel, CORS, lytteadresse, grenser og miljøvariabler) og API-tabellen (`/status` og `/docs`). README har ucommittede endringer fra steg 6 («Lokal videodekoder»). Bygg på dem, ikke skriv over dem.

---

## 6. Tester (`server/test_server_security.py`, `unittest`)

`httpx` er ikke installert i `server/venv` i hovedmappen (`C:\Users\Casperer\Rorinspektor\server\venv`, samme Python som i utgangspunktet i endringsloggen), så `fastapi.testclient.TestClient` virker ikke. Kontrollert 2026-12-15: fastapi 0.136.3, starlette 1.2.1, ingen httpx. Testene bør kalle ASGI-appen direkte med en liten hjelpefunksjon (`asyncio.run` + `scope`/`receive`/`send`), uten ny avhengighet. Alternativet er en egen `server/requirements-dev.txt` med `httpx`.

Testene skal vise:
1. Uten nøkkel konfigurert: `/analyze`, `/train`, `/status`, `/extract-frames` og `/training-candidate/manifest` gir `503`. `/health` gir `200` med `keyConfigured: false`.
2. Med nøkkel konfigurert:
   - uten header gir `401`;
   - feil nøkkel gir `401`;
   - en nøkkel som bare er riktig i begynnelsen, gir `401`;
   - riktig nøkkel slipper gjennom.
3. `OPTIONS`-forhåndsforespørsel fra en tillatt origin gir `200` med CORS-headere. Fra en annen origin kommer det ingen `access-control-allow-origin`.
4. `401`-svaret til en tillatt origin har `access-control-allow-origin`, slik at appen kan lese meldingen.
5. `/health` inneholder ikke `artifact_dir`, `path`, `training` eller feiltekst, selv når `_training_state` har filstier.
6. `/extract-frames`:
   - over `YOLO_MAX_VIDEO_MB` (sett grensen til 1 i testen) gir `413`, og tempfilen er slettet;
   - `interval_seconds=0` gir `422`;
   - `YOLO_ENABLE_VIDEO_DECODER=0` gir `403`.
7. `/analyze`:
   - 51 bilder gir `422`;
   - ødelagt base64 i bilde 3 gir `422` med «Bilde 3», og modellen kalles ikke. Bruk en falsk modell, som `test_training_candidate_api.py` gjør med `_training_state`.
8. To samtidige `/train`-kall der valideringen er stubbet: bare ett får `started`.
9. Kontroll i kildekoden: `hmac.compare_digest` brukes, og `main.py` inneholder ikke `allow_origins=["*"]` som standard.

Eksisterende tester skal fortsatt passere. Utgangspunktet er 29/29 i `ENDRINGSLOGG_PORT_FELTKLAR_2026-12-15.md`. `test_training_candidate_api.py` kaller funksjonene direkte og påvirkes ikke av middleware.

**Manuelt:**
- `start_server.bat` uten `.server_key`: nøkkel lages og skrives ut.
- Appen uten nøkkel får en tydelig melding.
- Med nøkkel virker analyse, treningsstatus og lokal videodekoding.
- `start_server.bat lan` med telefonen på samme nett virker.
- Uten `lan` når telefonen ikke serveren.

---

## 7. Rekkefølge i porten

- Anbefaling: **eget steg 2b**, etter steg 2 (norske tegn) og før steg 7 (bildeuttrekk).
  - Alle endringer i `main.py` skjer da etter hverandre, uten konflikter.
  - Steg 7 bygger på den nye, strømmede opplastingen.
- Det må være ferdig før steg 10 (feltaksept). Serveren skal ikke brukes på en ekte jobb uten det.
- App-delen (`yolo.js` + `Settings.jsx`) må komme i samme commit som serverdelen. Ellers slutter appen å virke mot en server med nøkkel.

---

## 8. Avgjørelser (tatt av Casper 2026-12-15)

| # | Spørsmål | Avgjørelse |
| --- | --- | --- |
| A1 | Skal nøkkelen kreves også fra `localhost`? | **Ja** (se S1). |
| A2 | Skal serveren som standard bare lytte på denne PC-en, med LAN som eget valg (`start_server.bat lan`)? | **Ja.** |
| A3 | Skal videodekoding slås av på Render (S8)? | **Ja.** Det følger av B3. |
| A4 | Plassering i porten | **Eget steg 2b**, etter steg 2 og før steg 7. |

---

## 9. Ikke dekket av dette forslaget

- **F2 er bare delvis løst.** Nøkkelen hindrer fremmede i å trene, men `/train-material` tar fortsatt i bruk den nye materialmodellen uten validering eller godkjenning. YOLO-sporet har kandidat og godkjenning (`candidate_ready`). Materialsporet bør få det samme. Det er et eget steg.
- Nøkkelen sendes i klartekst over `http://` på lokalt nett. Den som avlytter samme Wi-Fi, kan lese den. HTTPS lokalt (eget sertifikat) er en større sak og ikke tatt med.
- Ingen hastighetsbegrensning (rate limiting). Med nøkkel er det lav risiko.
- Ikke verifisert: brannmurregler på PC-en, og om Render faktisk brukes i dag.
