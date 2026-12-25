# CLAUDE P0 – Verifiser aktiv YOLO-server etter PR #38

GitHub-oppgave: [#40](https://github.com/caspoer/Rorinspektor/issues/40)
Overlevering fra Codex 2026-12-25. Les gjeldende CLAUDE.md før arbeid. Svar med ny statusfil etter prosjektets mal.

## Mål
Bekreft hvorfor brukerens aktive YOLO-server svarte 422 og om den er klar for operasjonell pilotanalyse. Kodefeilen er isolert og rettet i PR #38 (11/11 JS-regresjoner, syntetisk FastAPI 422 → 200). Det er ikke bevis på at den aktive serveren fungerer.

## Arbeid (Claude på Caspers PC)
- [ ] Les CLAUDE.md på aktuell gren, sjekk git status/commit og hvilken klient/server som faktisk kjøres.
- [ ] Bruk server-URL fra appinnstillinger. Bekreft GET /health, status, og inference.operationalReady. Registrer serverversjon, modellidentitet/taksonomi og om kontrakten lastes, uten å dele rå lokal filsti eller hemmeligheter.
- [ ] Hvis serveren er operasjonell, test én syntetisk JPEG og gyldig POST /analyze med dim som tekst. Sammenlign HTTP-status med syntetisk numerisk dim; del kun valideringsfeltnavn og kategori, aldri FastAPI input/base64. Test appen med et lagret rørstrekk etter godkjent integrasjon/deploy av #38.
- [ ] Dokumenter resultat for HTTP, kontrakt, inferens og bilde/avstand i en pseudonymisert tabell. Ved 503 eller stengt modellport: stopp, dokumenter presis årsak. Ved fortsatt 422: dokumenter feltet som avvises.
- [ ] Kjør relevante eksisterende Python-tester og `node --test src/lib/yolo.test.mjs` på fixgrenen. Ikke endre låste filer. Send konkret forslag til Codex dersom app/server-integrasjon må endres.

## Akseptanse
Faktiske serverresultater med tid/commit, nøyaktig status og hva som er eller ikke er verifisert. En grønn health-rute bekrefter ikke inferens alene. Hvis en modell ikke er godkjent er dette en pilotblokkering, ikke en grunn til å omgå porten.

Ingen trening, modellaktivering, merging, originaldataendring eller kundedata til eksterne tjenester. Relatert #38 og PILOT-001 #7.

## Leveranseformat
Endrede filer/gren/commit, testkommandoer og faktiske resultater, TK/RE/RB/FS/negative/ekskluderte/uavklarte (ellers ukjent), manuelle avgjørelser, åpne porter og neste steg. Hold opprinnelig overleveringsfil uendret.
