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

Codex kan arbeide med:

- datasettanalyse, duplikatkontroll og mistenkelige bokser;
- vurderingskøer, kontaktark og forslag til TK/RE/RB/FS-kandidater;
- annoteringsregler og utvidbar taksonomi;
- klassebalanse og inspeksjonsbasert splitt;
- analyse- og treningsskripter som ikke starter en slutt-trening.

Codex arbeider med Node.js-app, database, rapportflyt, PDF, operatørgodkjenning og ende-til-ende-tester.

## Filer Codex ikke skal redigere mens denne avtalen er aktiv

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

## Tidsavgrenset unntak: ML-009.2 (godkjent av Casper 17.12.2026)

Codex kan redigere disse låste filene, bare for ML-009.2 og bare til ML-009.2 er merget til main:

- `scripts/import_review_queue_manifest.mjs` og `scripts/import_review_queue_manifest.test.mjs`: valgfrie felt `videoId`, `videoSha256`, `videoLinkStatus` og `reportGroup` per post.
- `app_server/schema.sql` og `app_server/db.mjs`: nye kolonner som kan være tomme for feltene over, og en markering av de 15 gamle TK-kandidatene fra ML-009 som ugyldige. De markeres; de slettes ikke.
- `src/pages/ReviewQueue.jsx`: vis tvetydig videokobling med årsak. En tvetydig rad kan ikke godkjennes uten at vurdereren bekrefter at bildet hører til rapportens rørstrekk.
- `server/dataset_preparation.py`: slå sammen grupper som deler video (`videoSha256`) før splitten, og stopp byggingen hvis samme video står i mer enn én split.
- `app_server/server.mjs` og `app_server/server.test.mjs`: bare hvis API-et må sende feltene over videre. Begrunn det i leveransen.

Vilkår:

- Arbeidet gjøres på en egen gren basert på `claude/kind-allen-mhgaw9`.
- Ingen merging uten Caspers gjennomgang. Ingen modelltrening.
- Alle eksisterende tester og nye regresjonstester skal bestå.
- Databaseendringer skal bare legge til. Ingen eksisterende data slettes eller skrives over.
- Alle andre filer i listen over er fortsatt låst.
- Forslaget står i `.codex_review/FORSLAG_CODEX_VIDEOIDENTITET_20261217.md`.

Hvis en nødvendig endring berører en låst fil, dokumenter forslaget i en ny fil under `.codex_review/` i stedet for å endre den låste filen.

## Leveranseformat fra Codex

Oppgi alltid:

1. endrede filer;
2. tester og resultater;
3. antall TK, RE, RB, FS, negative, ekskluderte og uavklarte;
4. alle antakelser og bilder som trenger brukeravgjørelse;
5. commit-ID dersom arbeidet ligger i egen branch/worktree.

Ikke bruk destruktive Git-kommandoer og ikke overskriv eksisterende, urelaterte endringer i det skitne arbeidstreet.
