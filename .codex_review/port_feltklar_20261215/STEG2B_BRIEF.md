# Codex, steg 2b: sikre YOLO-serveren

Arbeidsmappe: `C:\Users\Casperer\Rorinspektor.worktrees\feltklar-port` (gren `claude/feltklar-port`).
Les:
- `AGENTS.md`, avsnittet «Midlertidig unntak»;
- hele `.codex_review/port_feltklar_20261215/FORSLAG_SIKKERHET_YOLO_SERVER.md`. Casper godkjente det, med A1–A4, 2026-12-15.

**Start først når steg 1 og steg 2 er gått gjennom og committet av Claude.** Alle tre stegene endrer `server/main.py`.

## Regler

- Endre BARE disse filene:
  - `server/main.py` (punkt S1–S8 i forslaget)
  - `src/lib/yolo.js` (punkt 4 i forslaget, delen om `yolo.js`)
  - ny fil `server/test_server_security.py`
- Ikke commit. Ikke bruk git-kommandoer som skriver. Claude går gjennom endringene og committer.
- Ikke rør `Settings.jsx`, `localVideoDecoder.js`, `frameExtractor.js`, `start_server.bat`, `render.yaml`, `docker-compose.yml`, `.gitignore`, `.dockerignore` eller `server/README.md`. Det er Claudes del.
- Ikke legg til nye pakker i `requirements.txt`.
- Ikke fjern eller endre oppførsel som ikke står i forslaget. Endepunktene og svarformatene skal være som før, bortsett fra:
  - `/health`, som strippes ned;
  - `/status`, som er nytt;
  - de nye feilkodene `401`, `403`, `413`, `422` og `503`.
- Svar på norsk bokmål.

## Hva som skal gjøres

1. **S1 Servernøkkel:**
   - `YOLO_SERVER_KEY`, eller filen i `YOLO_SERVER_KEY_FILE` (standard `SERVER_DIR / ".server_key"`). Minst 32 tegn.
   - HTTP-middleware som krever `Authorization: Bearer <nøkkel>` på alt unntatt `GET /health` og `OPTIONS`. Sammenlign med `hmac.compare_digest`.
   - Mangler nøkkel i forespørselen, eller er den feil: `401`. Mangler nøkkel på serveren: `503`. Bruk tekstene i forslaget.
   - Kravet gjelder også fra `127.0.0.1` (A1).
   - CORS-middleware skal ligge ytterst. Legg derfor nøkkel-middleware til før `CORSMiddleware`. Starlette 1.2.1 setter den sist lagt til ytterst (`user_middleware.insert(0, …)`).
   - Bare i `__main__`: lag nøkkelen med `secrets.token_urlsafe(32)` hvis den mangler, skriv den til `.server_key`, og skriv ut én linje med nøkkelen.
2. **S2 `/health`:**
   - Offentlig svar: bare `status`, `keyConfigured` og `operationalReady`.
   - Nytt `GET /status`, som krever nøkkel, har dagens fulle innhold. Stier skal filtreres bort som i `/training-status`.
3. **S3 CORS:**
   - Standard: `http://localhost:5173,https://localhost,capacitor://localhost`. `*` bare når den står eksplisitt i `ALLOWED_ORIGINS`.
   - `allow_methods=["GET","POST"]`, `allow_headers=["Authorization","Content-Type"]`.
4. **S4 Lytteadresse (A2):** `__main__` bruker `YOLO_SERVER_HOST` (standard `127.0.0.1`) og `YOLO_SERVER_PORT` (standard `8000`).
5. **S5 Grenser:**
   - `/extract-frames`:
     - strømmes til tempfil i biter på 1 MiB;
     - `413` over `YOLO_MAX_VIDEO_MB` (standard 4096);
     - `422` for ugyldige `interval_seconds` (0,1–600), `hastighet` (≥ 0, endelig) og `max_width` (64–3840).
   - `/analyze`:
     - høyst `YOLO_MAX_ANALYZE_FRAMES` bilder (standard 50) og høyst 15 MB base64 per bilde;
     - dekod alle bildene før modellen kjøres;
     - ødelagt bilde gir `422` med «Bilde N».
   - JSON-kropp:
     - `/analyze` høyst `YOLO_MAX_ANALYZE_MB` (standard 200);
     - `/train` og `/train-material` høyst `YOLO_MAX_TRAIN_MB` (standard 2048);
     - sjekk `Content-Length` først, og tell bytene når den mangler.
6. **S6 Lås:**
   - `threading.Lock` per treningstype.
   - Valider proveniens før låsen.
   - Sett `running`/`phase = "queued"` inne i låsen, før bakgrunnsjobben legges til.
7. **S7:** `/docs`, `/redoc` og `/openapi.json` er av, med mindre `YOLO_SERVER_DOCS=1`.
8. **S8 (A3):** `YOLO_ENABLE_VIDEO_DECODER=0` gir `403` på `/extract-frames`, med teksten i forslaget. Standard er `1`.
9. **`src/lib/yolo.js`:**
   - `serverHeaders(extra)` med `Authorization: Bearer <getSettings().yoloServerKey>` når nøkkelen finnes. Brukes i alle ni `fetch`-kall (linje 76, 168, 208, 223, 234, 247, 267, 285 og 297 i dag).
   - Ved `401`/`503`: vis serverens `detail`.
   - `getTrainingStatus`, `getMaterialTrainingStatus` og `exportMaterialClasses` skal kaste en feil med meldingen ved `401`, ikke returnere `null` eller standardverdier i stillhet.
10. **Ny test `server/test_server_security.py`** (`unittest`):
    - Dekk alle ni punktene i forslagets punkt 6.
    - `httpx` er ikke installert, så `TestClient` virker ikke. Kall ASGI-appen direkte med `asyncio.run` og egne `receive`/`send`.
    - Mock modell og kontrakt. Ingen ekte modell, GPU eller nettverk.
    - Sett og tilbakestill miljøvariabler og `main`-tilstand i hver test.
11. **Kjør testene** fra arbeidsmappa:
    `C:\Users\Casperer\Rorinspektor\server\venv\Scripts\python.exe -m unittest discover -s server -p "test_*.py"`
    - Før porten besto 29 av 29. Steg 1 og 2 legger til flere.
    - Alle tidligere tester skal fortsatt bestå.
    - Får du ikke kjørt denne Python-en i sandkassen, si det tydelig. Claude kjører da testene.

## Svar med

1. endrede filer, med en kort forklaring per fil;
2. testkommando og resultat (antall bestått og feilet);
3. hvilke miljøvariabler som finnes nå, og standardverdiene deres;
4. endepunkter som fortsatt kan nås uten nøkkel (skal bare være `GET /health` og `OPTIONS`);
5. antakelser, og avvik fra forslaget med begrunnelse.
