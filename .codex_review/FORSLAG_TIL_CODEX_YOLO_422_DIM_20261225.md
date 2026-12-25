# P0 – YOLO 422 ved numerisk rørdiameter

## Verifisert rotårsakskandidat på main `bed02122938c`

- `app_server/schema.sql`: `dimension_mm INTEGER`.
- `app_server/server.mjs` returnerer `dim: row.dimension_mm` til klienten. Et lagret rørstrekk kan derfor ha `dim: 150` (tall).
- `src/lib/yolo.js` sender `dim: jobInfo.dim` uten normalisering til POST /analyze.
- `server/main.py` krever `dim: Optional[str] = "150"` i AnalyzeRequest.

### Reproduksjon
Kjørte de faktiske Frame/AnalyzeRequest-klassene fra main i et isolert syntetisk FastAPI-endepunkt med Pydantic 2.13.4 og TestClient:
- dim: 150 → 422, body.dim, string_type.
- dim: "150" → 200.
- dim: null → 200.

Dette verifiserer valideringsfeilen, ikke at brukerens konkrete forespørsel inneholdt numerisk dim eller at aktiv modell fungerer. Original video/bilder og ekte inferens er ikke brukt.

## Avgrenset rettelse
`src/lib/yolo.js` er låst. Be eier om engangsavgrenset godkjenning. Normaliser numerisk, endelig dimensjon til streng ved API-grensen, behold eksisterende tekst og null/undefined. Eksempel:

```js
dim: typeof jobInfo.dim === 'number' && Number.isFinite(jobInfo.dim)
  ? String(jobInfo.dim)
  : jobInfo.dim,
```

Unngå å gjette diameter. Ved 422 bør klienten vise batch og relevante, allow-listede feltnavn/feiltyper fra FastAPI; aldri gjengi rå `input`, bildebase64 eller hele forespørselen. Skille HTTP 422, nettverksfeil og 503 (modell ikke operasjonell).

## Akseptanse
- Regresjon: lagret numerisk dimension_mm, tekst, null/manglende dim. POST /analyze skal ha riktig kontrakt.
- En faktisk 422 med body.dim/string_type skal gis presis feilmelding. Ikke skjul feil eller returner tomme funn.
- Sjekk /health (inference.operationalReady) og én godkjent, syntetisk JPEG mot brukerens server før konklusjon om inferens. Ikke start trening eller aktiver modell.
- Kjør relevant JS-test, app-build og Python-serverregresjon når miljøet har avhengigheter.

Ingen låst fil endret. Ingen trening, merging, modellaktivering eller datasettendring. TK/RE/RB/FS/negative/ekskluderte/uavklarte: 0 endret.
