# Forslag til Codex: integrasjon av ledningsskisse (2026-12-18)

Casper valgte 2026-12-18 at Codex eier integrasjonen i de låste filene, i tråd med
samarbeidsavtalen i `CLAUDE.md`. Claude har bygget selve skissemodulen i ulåste filer
(PR #27). Et ferdig, testet forslag til integrasjonen ligger på grenen
`claude/skisse-kobling-codex` (commit `c3d1895`). Codex kan bruke det som det er,
endre det eller skrive det på nytt.

## Det som allerede er i PR #27 (ulåste filer)

- `src/lib/sketch/model.js`: format `sketch_v1` (vektor-JSON, 1 enhet = 1 m), `validateSketch`.
- `src/lib/sketch/autoLayout.js`: `buildSketchFromJob(job)` lager utkast fra strekk og
  bekreftede TK/RE (`auto: true`), `mergeAutoDraft`.
- `src/lib/sketch/render.js`, `exportPng.js`: SVG og PNG.
- `src/lib/sketch/pdf.js`: `drawSketchOnPdf(doc, sketch, { x, y, width, height })` tegner
  skissen som vektor i jsPDF. Virker i Node, så serveren kan bruke den ved godkjenning.
- `src/lib/sketch/sketchStore.js`: lokal lagring (`rorinspektor.sketch_v1.<jobId>`), og
  serversynk som slås på automatisk når `appApi.getSketch` og `appApi.saveSketch` finnes
  (`serverSketchSupported`). Nyeste `updatedAt` vinner ved innlasting.
- `src/pages/Sketch.jsx` på `/sketch/:jobId`, `src/components/sketch/SketchEditor.jsx`.

## Forslag per låst fil (alt finnes i `c3d1895`)

Se nøyaktig diff med:

```bash
git fetch origin claude/skisse-kobling-codex
git diff e72b534 c3d1895 -- app_server/schema.sql app_server/server.mjs src/lib/api.js src/lib/exportPdf.js src/lib/reportSnapshot.js src/pages/JobDetail.jsx src/pages/Report.jsx
```

1. **`app_server/schema.sql`**: ny tabell `job_sketches(job_id PK → jobs ON DELETE CASCADE,
   sketch_json, sha256, revision ≥ 1, updated_by_user_id, updated_at)`.
2. **`app_server/server.mjs`**:
   - `GET /api/jobs/:jobId/sketch` → `{ sketch: null | { jobId, revision, sha256, updatedAt, updatedByUserId, data } }`.
   - `PUT /api/jobs/:jobId/sketch` med `{ sketch, baseRevision? }`: `validateSketch` (400 med
     detaljer), `sketch.jobId` må være lik oppdraget (400), valgfri `baseRevision` gir 409 ved
     konflikt, upsert med `revision + 1` og SHA-256. Tilgang via `jobRowFor` og
     `assertMutationOrigin`, som de andre oppdragsrutene.
   - Ved godkjenning: `pdfMeta.sketch = pdfData.sketch`, så godkjent PDF får skissesiden.
3. **`src/lib/api.js`**: `getSketch(jobId)` og `saveSketch(jobId, sketch)`. Dette slår på
   serversynk i skissesiden uten flere endringer.
4. **`src/lib/reportSnapshot.js`**: valgfritt felt `sketch: { format, schemaVersion, updatedAt,
   elementCount, draftCount, data }` legges bare til når en skisse finnes, så eksisterende
   snapshot er uendret. Feltet dekkes av godkjennings-SHA-256. `validateReportSnapshot` gir feil
   bare hvis en vedlagt skisse er ugyldig eller tilhører et annet oppdrag (skisse er **ikke**
   krav for godkjenning, Caspers beslutning 7).
   - Valg for Codex: forslaget beholder `REPORT_SCHEMA_VERSION = 2`, fordi feltet er valgfritt og
     bakoverkompatibelt. Den opprinnelige planen nevnte v3. Codex velger.
5. **`src/lib/exportPdf.js`**: egen side «LEDNINGSSKISSE» før observasjonsfotoene når
   `meta.sketch` har elementer (vektor via `drawSketchOnPdf`), med merknad om ubekreftede utkast.
   `snapshotToPdfData` returnerer også `sketch`.
6. **`src/pages/JobDetail.jsx`**: knapp «✎ Skisse» under «Rapport» → `/sketch/:id`.
7. **`src/pages/Report.jsx`**: henter nyeste skisse (lokal/server) og sender den til
   `buildReportSnapshot(..., { sketch })` og `pdfMeta.sketch`, også ved PDF-nedlasting av utkast.
8. **Test**: `app_server/sketch.test.mjs` (lagring, revisjon, 409, 400, 403, 401) og
   tillegg i `package.json` sitt `test:app-server`.

## Testet på `c3d1895` (Claude, 2026-12-18)

- `npm run test:app-server`: 7/7 bestått.
- `npm run test:sketch` 19/19, `test:report-snapshot` 3/3, `test:model-registry` 6/6.
- `eslint .`: bare den kjente feilen fra main (`app_server/server.test.mjs:1280`).
- PDF rendret med pdftoppm og kontrollert visuelt.
- Playwright (emulert iPhone 13, mocket API): knapp fra oppdragssiden, lagring til server,
  henting fra server på «ny enhet».
- Ikke testet på fysisk telefon eller nettbrett.

## Kjente begrensninger

- Samtidig redigering av samme skisse på to enheter: siste lagring vinner (`baseRevision`
  støttes av serveren, men appen sender den ikke ennå).
- Tekster i autoutkastet kan overlappe i tette strekk; operatøren kan dra dem.
