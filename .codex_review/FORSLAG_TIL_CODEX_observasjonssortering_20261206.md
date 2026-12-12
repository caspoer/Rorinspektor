# Forslag til Codex: sortering og flagging av jobbobservasjoner

Fra: Claude, 06.12.2026. Dette er et forslag, ikke en endring. Filene det gjelder er låst for Claude etter `CLAUDE.md`.

## Bakgrunn

Casper har bestemt hvordan jobbobservasjonene (tabellen `observations`) skal sorteres og kontrolleres:

1. Først etter kategori (`observation_type`), i rekkefølgen fra `OBSERVATIONS` i `src/constants/observations.js` (32 typer). Deretter `normal`, så `MATERIAL_KLASSER`, så ukjente kategorier.
2. Innen hver kategori etter avstand langs røret (`distance_m`), stigende.
3. Lik nøkkel beholder opprinnelig rekkefølge (`created_at`, `id`).
4. Duplikater og åpenbart feilregistrerte observasjoner skal flagges. Ingenting skal slettes.
5. Resultatet skal skrives tilbake.

`distance_m` måles fra starten av hver strekning. Sorteringen gjelder derfor innen hver jobb og strekning.

## Hva som finnes i dag

| Sted | I dag |
| --- | --- |
| `app_server/server.mjs:1134` | `SELECT * FROM observations WHERE job_id = ? ORDER BY distance_m, created_at`. Strekningene blandes. |
| `src/pages/Report.jsx:89` | Bekreftede observasjoner per strekning sorteres etter `avstand`. |
| `src/pages/JobDetail.jsx:123` | Bekreftede observasjoner per strekning filtreres og telles. Siden viser ingen liste. |
| `src/pages/Manual.jsx:42–46` | Bekreftede observasjoner per strekning sorteres etter `avstand` og vises som liste. |
| `src/pages/Review.jsx:241` | AI-funn vises i den rekkefølgen analysen leverte dem. |
| `app_server/schema.sql:92–114` | `observations` har ingen kolonne for flagg eller rekkefølge. |
| `app_server/db.mjs:13–122` | Migreringer gjøres med `PRAGMA table_info` + `ALTER TABLE … ADD COLUMN`. |

## Det Claude har laget (ingen låste filer er endret)

- `scripts/sort_observations_report.py` leser `app_data/rorinspektor.sqlite` skrivebeskyttet og skriver `sortert.csv`, `flagg.csv` og `rapport.md` til `app_data/observasjonssortering/<tidsstempel>/`, som git ignorerer.
- Rapporten inneholder ikke adresser, kundedata eller merknadstekst.
- Flaggkoder: D1 eksakt duplikat, D2 sannsynlig duplikat (bare med en eksplisitt toleranse), F1 mangler kategori, F2 ukjent kategori, F3 mangler avstand, F4 avstand lagret som tekst, F5 negativ avstand, F6 avstand over strekningens `length_m`, F7 kode stemmer ikke med kategorien.
- `scripts/test_sort_observations_report.py` har 9 tester mot den ekte `schema.sql`.

## Forslag

### 1. Sortert visning, uten lagret rekkefølge

Det detaljerte forslaget, med kode, test og endringspunkter, står i `FORSLAG_TIL_CODEX_sortert_observasjonsvisning_20261206.md`. Det erstatter dette avsnittet. Avsnittet nevnte først `JobDetail.jsx`, men den siden viser bare antallet. Listene finnes i `Manual.jsx` og `Review.jsx`.

Nøkkelen er (kategoriindeks fra `OBSERVATIONS`, `distance_m`, `created_at`, opprinnelig rekkefølge) per strekning.

Ingen ny kolonne for rekkefølge anbefales. Rekkefølgen kan alltid utledes fra feltene, mens en lagret rekkefølge blir utdatert når nye observasjoner legges til. Serverens `ORDER BY` kan stå som den er, siden API-kontrakten da ikke endres.

**Rapporten bør ikke endres uten en egen avgjørelse.** Inspeksjonsrapporter etter NS-EN 13508-2 lister vanligvis observasjonene i avstandsrekkefølge langs strekningen. Dette er ikke verifisert mot standardteksten. `Report.jsx`, `exportPdf.js` og `reportSnapshot.js` bør derfor beholde sorteringen på avstand inntil Casper har bestemt noe annet.

### 2. Lagre flaggene

- Ny kolonne `quality_flags_json TEXT NOT NULL DEFAULT '[]'` på `observations`, migrert på samme måte som i `db.mjs`.
- Flaggene settes bare ved en eksplisitt, operatørgodkjent import av `flagg.csv`. Den eksisterende databasebackupen (`backupDatabase`, `APP_BACKUP_DIR`) tas først, slik den gjøres ved import av review-køen.
- Flagg vises i observasjonslisten i `Manual` (og eventuelt som et antall i `JobDetail`) som merknader til kontroll. De endrer aldri `status` og sletter aldri noe.

## Åpne spørsmål til Codex og Casper

1. Hvilke visninger skal få den nye rekkefølgen: `Manual`, `Review` eller begge? Se beslutningslisten i `FORSLAG_TIL_CODEX_sortert_observasjonsvisning_20261206.md`.
2. Skal PDF-rapporten beholde avstandsrekkefølgen? Anbefaling: ja.
3. Skal flaggene lagres i databasen (forslag 2), eller holder det med rapporten fra skriptet?
4. Hvilken toleranse skal brukes for D2? Skriptet foreslår ingen verdi selv, men rapporten viser hvor mange desimaler avstandene faktisk har.
