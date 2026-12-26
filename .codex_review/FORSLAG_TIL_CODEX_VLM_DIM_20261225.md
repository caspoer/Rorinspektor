# Forslag til Codex: rett `dim` også i VLM-adapteren

Dato: 25.12.2026. Grunnlag: `YOLO_SERVER_VERIFISERING_20261225.md` (issue #40, PR #38).

`src/lib/vlm.js` er ikke låst, men appkoden er Codex sitt ansvar. Endringen er derfor bare foreslått.

## 1. `src/lib/vlm.js` (P0)

`analyzeFrames` sender `dim: jobInfo.dim` uendret. Tall gir 422 fra VLM-serveren. Samme regel som i #38:

```js
dim: typeof jobInfo.dim === 'number' && Number.isFinite(jobInfo.dim)
  ? String(jobInfo.dim)
  : jobInfo.dim,
```

Prøvd på en midlertidig kopi mot `AnalyzeRequest` fra `vlm_server/main.py`: tall 422 → 200, tekst og `null` fortsatt 200.

Legg til en regresjonstest for `vlm.js` med tall, tekst og `null`. Ta gjerne endringen inn i #38, siden årsaken er den samme.

## 2. Lokale endringer i kjørende app

Appen på PC-en kjører fra en utsjekking med ukommitterte endringer i `yolo.js` og `vlm.js`:
`String(jobInfo.dim ?? '150')`. Ikke ta med den varianten: den sender 150 når dimensjonen mangler, og skjuler
dermed at verdien er ukjent. Avklar med Casper før de lokale endringene fjernes.

## 3. YOLO-server uten modellport

`server/main.py` på `claude/feltklar-gjennomgang-avstand` mangler `inference_contract`. Porten på `main` må
beholdes når den grenen integreres. Avvis også `/health`-svar uten `inference.operationalReady === true` i
klienten, så en eldre server ikke kan gi forslag i piloten.
