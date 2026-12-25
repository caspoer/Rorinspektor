# Samarbeidsavtale for rørinspektørprosjektet

## Felles mål og ufravikelige dataregler

- Sluttproduktet rapporterer `FP = TK ∪ RE`, men TK og RE er separate interne klasser.
- Én selvstendig sidegren er TK. To reelle sidegrener er to TK.
- To åpninger som representerer hovedløpets fortsettelse og retningsendring er RE.
- Uklart bilde skal være `EXCLUDE`, aldri automatisk negativt.
- Umerket bilde er aldri automatisk negativt.
- TK-boksen dekker bare tilkoblingspunktet. RE-boksen dekker bare den lokale overgangen.
- Ingen slutt-trening før datasettets frysegater er bestått.
- Aktiv intern taksonomiversjon er `fp-tk-re-v1` med klassekartet `0 = stikkledning`, `1 = retningsendring`.

## Aktiv arbeidsdeling

Claude kan arbeide med:

- datasettanalyse, duplikatkontroll og mistenkelige bokser;
- vurderingskøer, kontaktark og forslag til TK/RE/RB/FS-kandidater;
- annoteringsregler og utvidbar taksonomi;
- klassebalanse og inspeksjonsbasert splitt;
- analyse- og treningsskripter som ikke starter en slutt-trening.

Codex arbeider med Node.js-app, database, rapportflyt, PDF, operatørgodkjenning og ende-til-ende-tester.

## Filer Claude ikke skal redigere mens denne avtalen er aktiv

- `src/lib/reportSnapshot.js`
- `src/lib/reportSnapshot.test.mjs`
- `src/lib/exportPdf.js`
- `src/lib/api.js`
- `src/lib/storage.js`
- `src/lib/yolo.js`
- `src/constants/observations.js`
- `src/components/BBoxDrawer.jsx`
- `src/pages/Dataset.jsx`
- `src/pages/ReviewQueue.jsx`
- `src/pages/Report.jsx`
- `src/pages/NewJob.jsx`
- `src/pages/JobDetail.jsx`
- `app_server/server.mjs`
- `app_server/server.test.mjs`
- `app_server/db.mjs`
- `app_server/schema.sql`
- `scripts/import_review_queue_manifest.mjs`
- `scripts/import_review_queue_manifest.test.mjs`
- `server/main.py`
- `server/dataset_preparation.py`

Hvis en nødvendig endring berører en låst fil, dokumenter forslaget i en ny fil under `.codex_review/` i stedet for å endre den låste filen.

### Unntak: skissemodulen (godkjent av Casper 2026-12-18)

Casper har opphevet låsen for disse filene, bare for integrasjon av ledningsskissen
(`src/lib/sketch/`): `src/pages/JobDetail.jsx` (knapp «Skisse»), `src/pages/Report.jsx`
(skisse i rapportutkast og PDF), `src/lib/exportPdf.js` (skisseside), `src/lib/reportSnapshot.js`
(valgfritt `sketch`-felt), `src/lib/api.js` (`getSketch`/`saveSketch`), `app_server/schema.sql`
(`job_sketches`) og `app_server/server.mjs` (`GET/PUT /api/jobs/:id/sketch`, skisse i godkjent PDF).

### Unntak: AI-nøkler ut av klienten (godkjent av Casper 2026-12-25)

Casper har opphevet låsen for disse filene, bare for å flytte AI-kallene til appserveren:
`app_server/server.mjs` (ruten `/api/ai/` og miljøvariablene), `src/lib/storage.js` (fjernet
nøkkellesing, sletting av lagrede nøkler) og `src/pages/NewJob.jsx` (varsel om AI-oppsett).
Alle andre endringer i disse filene følger fortsatt låsen over.

## Leveranseformat fra Claude

Oppgi alltid:

1. endrede filer;
2. tester og resultater;
3. antall TK, RE, RB, FS, negative, ekskluderte og uavklarte;
4. alle antakelser og bilder som trenger brukeravgjørelse;
5. commit-ID dersom arbeidet ligger i egen branch/worktree.

Ikke bruk destruktive Git-kommandoer og ikke overskriv eksisterende, urelaterte endringer i det skitne arbeidstreet.
