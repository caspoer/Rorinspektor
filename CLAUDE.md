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

## Midlertidig unntak: port av feltklar (avgjort av Casper 2026-12-15)

Gjelder bare grenen `claude/feltklar-port`. Grenen er stablet på PR #10. Unntaket opphører når PR-en for porten er merget eller lukket.
Planen står i `.codex_review/port_feltklar_20261215/PLAN.md`.

- Codex kan endre disse låste filene, men bare for stegene i planen:
  - `server/main.py`
  - `app_server/schema.sql`, `app_server/db.mjs`, `app_server/server.mjs`, `app_server/server.test.mjs`
  - `src/lib/storage.js`, `src/lib/yolo.js`, `src/lib/reportSnapshot.js`, `src/lib/reportSnapshot.test.mjs`, `src/lib/exportPdf.js`
  - `src/pages/Report.jsx`, `src/pages/NewJob.jsx`
- Claude endrer de ulåste filene i planen:
  - `src/pages/Review.jsx`, `src/pages/Analyze.jsx`, `src/pages/Settings.jsx`
  - `src/lib/frameExtractor.js`, `src/lib/aviParser.js`, `src/index.css`
  - nye moduler og tester
- Claude går gjennom, tester og committer alt Codex skriver i porten. Codex committer ikke selv.

Beslutninger som gjelder alt arbeid:

- Originalvideo forlater aldri PC-en eller det lokale nettet. Råvideo sendes bare til en egen adresse for lokal videodekoding, aldri til analyseadressen.
- For skadekoder setter inspektøren alltid skadegraden selv. Modellsikkerhet blir aldri skadegrad.
- Avstand lagres med opprinnelig estimat og kilde (`estimat`/`inspector`). Observasjoner uten kilde vises uten «(est.)».
- Juni-historikken flyttes ikke: Zapit-nedlasting, gammelt datasett og gammel trening.

## Leveranseformat fra Claude

Oppgi alltid:

1. endrede filer;
2. tester og resultater;
3. antall TK, RE, RB, FS, negative, ekskluderte og uavklarte;
4. alle antakelser og bilder som trenger brukeravgjørelse;
5. commit-ID dersom arbeidet ligger i egen branch/worktree.

Ikke bruk destruktive Git-kommandoer og ikke overskriv eksisterende, urelaterte endringer i det skitne arbeidstreet.
