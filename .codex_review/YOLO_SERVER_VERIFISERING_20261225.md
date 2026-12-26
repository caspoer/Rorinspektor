# Verifisering av aktiv YOLO-server (issue #40)

Dato: 25.12.2026, målt ca. 20:42–20:50 UTC på Caspers PC, bare lesing og syntetiske forespørsler.
Ingen trening, modellaktivering, sammenslåing eller endring av originaldata. Ingen filer er endret på PC-en.

## Konklusjon

**#40 er blokkert. YOLO er ikke klar for pilotanalyse.**

1. Ingen YOLO-server kjørte. Ingenting lyttet på port 8000.
2. Serveren på port 8001 er **VLM-serveren**. Den svarte 422 på `dim` som tall og 200 på `dim` som tekst.
3. PR #38 retter `src/lib/yolo.js`, men ikke `src/lib/vlm.js`, som har samme feil på `main`.
4. Med serverkoden fra `main` og vektene i `server/best.pt` er modellporten stengt:
   `/analyze` gir 503, «modellkontrakt finnes ikke». Etter #38 går altså YOLO fra 422 til 503, ikke til funn.
5. Hovedmappen på PC-en har en eldre `server/main.py` **uten modellport**. Den må ikke brukes i piloten.

## Hva som kjørte

| Port | Tjeneste | Status |
|---|---|---|
| 8000 | YOLO-server | Kjører ikke |
| 8001 | VLM-server (Qwen2.5-VL-3B, to adaptere) | `/health` 200 |
| 8787 | App-API | `/api/health` 200 |
| 5173 | Vite, appen | Kjører |

Appen ble servert fra en egen utsjekking på commit `6b87f93` (PR #35) med **ukommitterte** endringer i
`yolo.js` og `vlm.js`, lagret kl. 20:55 lokal tid: `dim: String(jobInfo.dim ?? '150')`. Den kjørende appen
har derfor en annen rettelse enn PR #38. Den gjør også manglende dimensjon om til 150, mens #38 beholder `null`.

## Resultater

| Test | HTTP | Kontrakt | Inferens | Bilde/avstand |
|---|---|---|---|---|
| Aktiv VLM-server, syntetisk JPEG, `dim` = 150 (tall) | 422 | ikke aktuelt | nei | – |
| Aktiv VLM-server, samme JPEG, `dim` = "150" | 200 | ingen modellport i VLM | ja, 7 s, 0 funn | ikke verifisert, 0 funn |
| YOLO fra `main`-kode + `server/best.pt`, kjørt i prosess uten port | `operationalReady: false` | finnes ikke | nei | – |
| Samme, `analyze()` med tom bildeliste og `dim` = "150" | 503 | finnes ikke | nei | – |
| Samme skjema, `dim` = 150 (tall) | avvist: `dim`, `string_type` | – | nei | – |

- YOLO-koden var servermappen på commit `56cd85e`, som er lik `main` (`bed0212`) i `server/`.
- `server/best.pt` har SHA-256 `A14A47727903A7D0…`. Den er ikke godkjent og er uten evaluering på fast testsett (se #43).
- Søket i prosjektmappene som ble sjekket, fant ingen `model_contract*.json`.

## Årsak til 422

**Verifisert:** databasen gir `dimension_mm` som heltall, appserveren sender det videre som `dim`, og begge
serverne krever tekst. FastAPI avviser det før modellporten kontrolleres.

**Ikke verifisert:** hvilken server Caspers opprinnelige 422 kom fra. Meldingen starter med
«YOLO-server» eller «VLM-server» etter valgt leverandør. Server-URL ligger i nettleserens lagring og er ikke lest.

## Risiko: serverkode uten modellport

Hovedmappen på PC-en står på `claude/feltklar-gjennomgang-avstand`. `server/main.py` der:

- laster `best.pt` uten kontrakt eller godkjenning, og `yolov8n.pt` hvis filen mangler;
- bruker fast terskel 0,35 og sender ukjente klassenavn videre som funn;
- godtar `dim` som tall, så 422 ville ikke stoppet den.

Startes YOLO fra den mappen, får operatøren forslag fra en ikke godkjent modell. Dette er lest i koden, ikke kjørt.

VLM-serveren har heller ingen modellport: `vlm_server/main.py` laster adapterne direkte. Når `dim`-feilen rettes, kan
appen få VLM-forslag uten godkjent modell. Om VLM skal være tilgjengelig i piloten, må avgjøres av Casper.

## Tester

Kjørt i skymiljø på PR #38 (`6ac107e`), Node 22.24, Python 3.13:

| Test | Resultat |
|---|---|
| `node --test src/lib/yolo.test.mjs` | 11/11 bestått |
| `pytest server` | 32 bestått |
| `npm run build` (full Vite-build) | bestått |
| Faktisk JSON fra `yolo.js` mot YOLO-skjemaet: tall, tekst, null | 200, 200, 200 |
| Faktisk JSON fra `vlm.js` mot VLM-skjemaet: tall, tekst, null | **422**, 200, 200 |
| Samme med foreslått rettelse | 200, 200, 200 |

**Ikke kjørt:** appen med et lagret rørstrekk, ekte bilder eller video, YOLO-inferens og Android.
PC-en mistet forbindelsen kl. 20:50 UTC. En ekstra forespørsel (`frames: []`, `dim: 150`) for å lese feltnavnet
direkte fra VLM-serveren har ukjent utfall. Feltet er i stedet påvist ved at bare `dim` var ulikt mellom 422 og 200.

## Tall

TK, RE, RB, FS, negative, ekskluderte og uavklarte: 0 endret.

## Trenger Casper

1. Hvilken leverandør og server-URL står i Innstillinger, og sto det «YOLO-server» eller «VLM-server» i feilmeldingen?
2. Skal piloten bruke manuell registrering til en modell er godkjent? Anbefales, i tråd med #43.
3. Skal VLM være slått av i piloten? Anbefales til den har en egen godkjenning.

Forslag til Codex: `FORSLAG_TIL_CODEX_VLM_DIM_20261225.md`.

## Tillegg: kontroll i skymiljø på `claude/claude-p0-verifiser-aktiv-yolo-server` (commit `53797df`)

- Ingen YOLO-server nås fra skymiljøet (port 8000 uten svar). Server-URL fra appinnstillinger er ikke tilgjengelig her.
  `/health`, `inference.operationalReady`, kontrakt og `POST /analyze` er derfor **ikke verifisert** i dette miljøet.
- `src/lib/yolo.test.mjs` finnes ikke på denne grenen (rettelsen fra PR #38 er ikke integrert). `src/lib/yolo.js:85` sender fortsatt `dim: jobInfo.dim` uten tekstkonvertering.
- Python-tester (`unittest discover` i `server/`): 11 kjørt, 4 feil fordi `PIL` og `pytest` ikke er installert. Ikke en kodefeil.
- Konklusjonen over står uendret: #40 er blokkert, ingen omgåelse av modellporten.
- Ingen låste filer endret. TK, RE, RB, FS, negative, ekskluderte og uavklarte: 0 endret.
