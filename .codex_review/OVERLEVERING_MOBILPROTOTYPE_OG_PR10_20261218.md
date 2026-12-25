# Overlevering 2026-12-18: mobilprototype, PR #10 og åpne punkter

Fra: Claude, branch `claude/clever-tesla-ehs0eh`. Til: Codex og Casper.
Grunnlag: `main` på `e72b534`. Ingen app-kode i `src/` eller `app_server/` er
endret. Tillegg samme dag: funn 1–3 i avsnitt 3.1 er rettet i
`training/review_app.py`.

## 1. Mål

Hovedmål fra 2026-12-18: Rørinspektør v1.0 som salgbart produkt, ikke bare
et utviklingsprosjekt. Første milepæl er pilotporten i issue #7 (PILOT-001):
testet, operatørgodkjent pilot for én kunde, modellporten stengt og manuell
registrering.

## 2. Mobilprototype for pilotflyten

- Lenke: https://claude.ai/artifact/F24te9ZaDafvViszW2eNiJ. Den er privat for
  Casper til han deler den.
- Seks klikkbare skjermer i 390 px bredde: innlogging, oppdragsliste, nytt
  oppdrag og strekning, strekning med observasjoner sortert etter avstand,
  registrering og korrigering av observasjon, og kontroll, godkjenning og
  eksport.
- Fargene er hentet fra `src/theme.js`. Alle data er eksempeldata fra appens
  egne plassholdere.
- Prototypen er ikke prøvd på en fysisk telefon.

### 2.1 Funn i dagens kode som prototypen løser

Verifisert ved lesing av koden, ikke på telefon.

| # | Fil | Funn | Forslag |
| --- | --- | --- | --- |
| 1 | `src/pages/Home.jsx:121`, `:151` | Kolonnene `1fr 100px 90px 90px 36px`. På 390 px bredde med 20 px sidemarg blir adressekolonnen omtrent 2 px (350 − 316 − 4 × 8). | Kortliste på smal skjerm. |
| 2 | `src/components/BottomNav.jsx:40`, `:53` | Inaktiv farge `T.darkMuted` (`#565B66`) på `#0A0C12` gir kontrast på omtrent 2,9:1. WCAG AA krever 4,5:1. Etikettene er 9 px. | `#969AA6` (omtrent 7:1) og 12 px. |
| 3 | `src/components/Header.jsx:7` | Mangler `env(safe-area-inset-top)`. `Home.jsx:90` har det. | Legg til samme toppmarg. |
| 4 | `src/pages/JobDetail.jsx:162`, `:204` (låst) | Blå gradient `#1D4ED8`/`#2563EB` i stedet for `T.accent`, og emoji i knapper. `src/index.css` bruker `#2563EB` som fokusfarge. | Bruk `T.accent` og strekikoner. |
| 5 | `src/pages/NewJob.jsx:438` (låst) | «Start AI-analyse» er hovedknappen. I piloten er modellporten stengt. | Manuell registrering som hovedvalg. Vis AI som stengt når modellporten er stengt. |

Arbeidsdeling: `NewJob.jsx`, `JobDetail.jsx` og `Report.jsx` er låst i
`CLAUDE.md`. `Home.jsx`, `BottomNav.jsx`, `Header.jsx` og `index.css` er ikke
låst, men app-UI hører til Codex i arbeidsdelingen. Casper avgjør hvem som tar
dem.

### 2.2 Prototypen følger regler som allerede finnes i koden

- Kontrollisten er de fem punktene i `REPORT_REVIEW_CHECKLIST`
  (`src/lib/reportSnapshot.js:5–11`).
- Godkjenning krever faglig sammendrag (`reportSnapshot.js:158`) og komplett
  kontrolliste. `Report.jsx:534` krever i tillegg lagret PDF.
- LCA, BDB og BCA er info-typer uten alvorlighetsgrad (`isInfoType` i
  `src/constants/observations.js`). `OBSERVATIONS` har 32 koder.
- Avstand per bilde regnes som videotid × kamerahastighet
  (`src/lib/frameExtractor.js:65`). Prototypen viser den som et forslag som
  operatøren kontrollerer.

### 2.3 Forslag som ikke finnes i koden og trenger Caspers avgjørelse

1. **Excel-eksport.** `exceljs` står i `package.json`, men ingen kode i `src/`,
   `app_server/` eller `scripts/` bruker den. Issue #7 nevner PDF og Excel.
2. **Eksport først etter godkjenning.**
3. **Pilotmodus uten eksterne AI-tjenester.** README sier at Claude og Gemini
   sender bilder direkte fra enheten. Valget skjer i `src/lib/ai.js:8`
   (standard `claude`). Issue #7 krever at kundevideo ikke sendes til eksterne
   AI-tjenester uten avklart behandlingsgrunnlag.
4. **Korrigeringshistorikk per observasjon:** hvem, når og forrige kode.
5. **Skjule Datasett-fanen for operatørrollen.**

## 3. PR #10 er merget

- Casper merget den 2026-12-18 kl. 01:37 UTC som squash (`e72b534`).
- Claude gjennomgikk `c8a8703`. Etterpå la Casper til `cd1f24e`, som bytter
  brukerspesifikk sti i `KJOR_VURDERINGSAPP.bat` med `%LOCALAPPDATA%`.
- Gjennomgangen fant:
  - Ingen låste filer er endret.
  - `.gitignore`: ingen mønstre er fjernet og 8 er lagt til. Resten er
    endrede linjeskift.
  - Vurderingsappen lytter bare på `127.0.0.1`.
  - Eksporten hopper over `G-UNKNOWN`-grupper, ukontrollert kontekst og
    uavklarte bilder, uten å gjøre dem negative.
  - `training/start_frozen_training.py` krever et fryst
    `fp-tk-re-v1`-datasett.
- Tester Claude kjørte på `c8a8703` (Linux, Python 3.13,
  opencv-python-headless): `training/tests/test_review_app.py` og
  `server/test_candidate_evaluation.py`, 11/11 bestått. Ikke kjørt på
  `e72b534`.

### 3.1 Funn fra gjennomgangen av PR #10

Linjenumrene viser til `e72b534`.

1. **Rettet.** `training/review_app.py:39`: inventarstier ble slått opp under
   hardkodet `D:/zapit_videoer`. Ligger videoene et annet sted, får bildene
   `G-UNKNOWN-…` og holdes utenfor eksporten uten varsel.
   Rettelse: nytt argument `--video-root` (alias `--videos`, samme navn som i
   `build_next_video_review_batch.py`). Standard er fortsatt
   `D:/zapit_videoer`, så `KJOR_VURDERINGSAPP.bat` virker uendret. Ved oppstart
   varsler appen hvis videomappen mangler, og den teller bilder med tom eller
   `G-UNKNOWN`-gruppe. Svaret fra `/api/add` har nå `unknown_group`, og
   meldingen i appen viser tallet.
2. **Rettet.** `training/review_app.py:224` (`do_POST`): det fantes ingen sjekk
   av `Host`, `Origin` eller `Content-Type`.
   Rettelse: alle GET- og POST-forespørsler avvises med 403 når `Host` ikke er
   `127.0.0.1:<port>` eller `localhost:<port>`, eller når en `Origin` peker et
   annet sted (også `null`). POST uten `Content-Type: application/json` gir
   415. Fetch-kallet i `review_app.html` sendte allerede JSON-header.
   I samme funksjon gir nå negativ `Content-Length`, en JSON-kropp som ikke er
   et objekt, feil datatype og en boks som ikke er et objekt 400 i stedet for
   et ufanget unntak.
3. **Rettet.** `training/review_app.py:101`: `st_file_attributes` finnes bare
   på Windows, så `/api/add` med video krasjet på Linux og macOS.
   Rettelse: hjelpefunksjonen `is_offline()` bruker
   `getattr(..., "st_file_attributes", 0)`.
4. **Åpent.** Rotfilen `Rørinspektør git-status, sensitive data og neste
   steg.md` hører hjemme i `.codex_review/`.
5. **Rettet etter Caspers avgjørelse.** `training/export_review_candidate_dataset.py:39`
   holdt bare `G-UNKNOWN…` og `context_checked = false` utenfor. Et bilde med
   tom gruppe (`""` eller bare mellomrom) ble eksportert, og alle slike bilder
   havnet i én felles gruppe i splitten. En manglende eller `null`-gruppe ga
   `AttributeError`. Appen lar deg lagre tom gruppe.
   Rettelse: hjelpefunksjonen `source_verified()` behandler tom, manglende og
   `G-UNKNOWN`-gruppe som ukjent. Bildet telles som `SOURCE_UNVERIFIED` i
   manifestet og holdes utenfor.

Tester: `training/tests/test_review_app.py` har 10 nye tester for punkt 1–3,
13 totalt. Sju av de nye feiler mot koden på `e72b534` og består etter
rettelsen. Den nye `training/tests/test_export_review_candidate_dataset.py`
har 3 tester for punkt 5. En av dem kjører hele eksporten med 180 syntetiske
bilder og fire bilder uten kjent gruppe. Mot koden på `e72b534` krasjer den på
`null`-gruppen. Uten det tilfellet eksporteres 182 bilder i stedet for 180.

Dette er treningsverktøy, som Claude kan arbeide med etter `CLAUDE.md`.

## 4. Personlige stier i sporede filer

Rettelse: Tidligere i økten skrev Claude «rundt 13 filer med brukernavnet».
Riktig tall er 8. Disse filene på main inneholder det samme
Windows-brukernavnet som `.bat`-filen hadde:

- `.codex_review/HISTORIKKRENSKING_PLAN_20261116.md`
- `.codex_review/STATUS_CLAUDE_20261113.md`
- `.codex_review/VIDEOTRENING_KLARHET_20261113.md`
- `.codex_review/casper_review_package_20260906/bbox_check_20260913/draw_check.py`
- `.github/instructions/Instruks for ai.instructions.md`
- `Untitled-1.txt`
- `training/REVIEW_APP.md`
- `training/update_rorrapport_video_paths.py`

Seks andre filer har `C:\Users\…`-stier uten dette brukernavnet, blant annet
`prepare_dataset.py:370` og `training/kjor_trening.bat:45`. Repoet er privat.
Historikken inneholder stiene uansett. Historikkrensking er en egen oppgave
(`.codex_review/HISTORIKKRENSKING_PLAN_20261116.md`).

## 5. `chore/line-endings`

Grenen ligger på GitHub på `532668e` (2026-11-16) og har 0 commits som main
mangler. Main har `.gitattributes` med `* text=auto`. Den lokale grenen på
Caspers PC er ikke kontrollert.

## 6. Åpne beslutninger for Casper

| # | Beslutning | Anbefaling |
| --- | --- | --- |
| 1 | Hvem implementerer 2.1, og i hvilken rekkefølge | Punkt 1–3 først, fordi filene er små og ikke låst. Deretter pilotmodus (2.3 punkt 3), som er et krav i issue #7. |
| 2 | Excel-eksport i piloten eller senere | Avklar med pilotkunden om Excel trengs. |
| 3 | Rette funnene i 3.1 | Punkt 1–3 og 5 er rettet i PR #26. Gjenstår: punkt 4. |
| 4 | Flytte rotfilen til `.codex_review/` | Ja. |
| 5 | Fjerne personlige stier fra de 8 filene med en vanlig commit uten historikkrensking | Ja, som egen PR. |
| 6 | Tom inspeksjonsgruppe i kandidateksporten (3.1 punkt 5) | Avgjort 2026-12-18: tom gruppe behandles som ukjent. Rettet. |

## 7. Ikke verifisert

- Prototypen er ikke prøvd på en fysisk telefon.
- Ingen app-kode i `src/` eller `app_server/` er bygget eller testet i denne runden.
- Rettelsene i `review_app.py` er testet på Linux med Python 3.13 og
  opencv-python-headless, ikke på Windows. Offline-sjekken for skyfiler er
  bare testet med en simulert stat-verdi.
- Den endelige versjonen av PR #10 (`e72b534`) er ikke testet av Claude.
- Om `D:/zapit_videoer` finnes på Caspers PC.
