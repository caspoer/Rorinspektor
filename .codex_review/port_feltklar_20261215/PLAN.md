# Plan: flytte feltklar-arbeidet inn på samlet hovedlinje

Dato: 2026-12-15. Laget av Claude og Codex sammen, på oppdrag fra Casper.
Status: **godkjent av Casper 2026-12-15** («ja til anbefalingene, bygg på PR #10 nå»). Arbeidet skjer på grenen `claude/feltklar-port`.
Hva som faktisk er gjort, står i `ENDRINGSLOGG_PORT_FELTKLAR_2026-12-15.md` i rotmappa.

Beslutninger (se punkt 5):
- **B1:** Codex får et tidsbegrenset unntak for de låste filene. Det er skrevet inn i `AGENTS.md` og `CLAUDE.md`.
- **B2:** Grenen bygges oppå PR #10 nå.
- **B3:** Originalvideo forlater aldri PC-en eller det lokale nettet.
- **B4, B5, B7, B8:** Som anbefalt.
- **B6 (sikkerhetskopi):** Ikke avgjort og ikke med i denne porten.
- **B9 (passord):** Casper bytter passordet hos Zapit. Skriptet finnes ikke på denne grenen.

- KILDE = `claude/feltklar-gjennomgang-avstand` @ `beeae75` (arbeidet fra 12.12)
- MÅL = `claude/project-thread-qukrqy` @ `2f9291f` (= PR #9 + PR #10, samlingen som skal bli `main`)
- Codex-økt: `01a27760-5804-72c3-bfaa-2e23c6d52152` (gpt-5.6-terra, read-only). Fullt Codex-svar: `CODEX_SVAR.md`. Oppdraget: `BRIEF.md`.

---

## 1. Kort fortalt

1. **Ikke merge feltklar-grenen.** MÅL er bygd om siden juni: innlogging, SQLite-server, rapport-snapshot og nye sider. En merge drar inn 31 eldre commits (29 fra juni og 2 ML-commits som allerede er flyttet) og gir konflikter i det meste av appen. Funksjonene må bygges inn på nytt i MÅL sin struktur, i små steg.
2. **MÅL er ikke feltklar i dag.** Både Claude og Codex har bekreftet at seks viktige ting mangler (punkt 3).
3. **Tre ting må du avgjøre før noe kode skrives:** hvem som får endre de låste filene, om vi bygger nå eller venter på #9, og om originalvideo noen gang får forlate maskinen eller det lokale nettet (punkt 5).
4. **Sikkerhet, gjelder uansett:** `scripts/last_ned_bilder.py` har Zapit-passordet skrevet rett i koden (commit `32cb1bf`). Commiten ligger på tre grener på GitHub. Repoet er privat, men **passordet bør byttes**.

---

## 2. Rettelser til det vi trodde før

| Hva | Før | Nå (kontrollert) |
| --- | --- | --- |
| Felles historikk (notat 13.12) | «ingen felles commit» | Feil. Felles commit `d6260a7` (2026-06-01), felles rot `f9dfd38`. Konklusjonen (ikke merge) står. |
| Hva som mangler (notat 13.12) | «bare de to commitene gjenstår» | Ufullstendig. 29 juni-commits var ikke vurdert. Se punkt 4. |
| ML-002/ML-004 | flyttet i #9/#10 | Bekreftet. Filene er like, bortsett fra én ny `ENDRINGSLOGG.md`. |
| **Claudes eget arbeid på KILDE: lokal server-fallback** | «virker» | **Bare delvis.** Fallbacken virker fra **Analyser** (`Analyze.jsx:61-63` sender `serverUrl`). **Nytt oppdrag** sender ikke `serverUrl` (`NewJob.jsx:146`), så der virker den ikke. Funnet av Codex, kontrollert av Claude. |
| **Claudes eget arbeid på KILDE: «hang på 0/0»** | «gir nå tydelig feil» | **Bare delvis.** KILDE fanger opp video med bildestørrelse 0×0. Den har ingen ekte tidsvakt hvis `loadedmetadata` eller `seeked` aldri kommer (`frameExtractor.js:180` har bare en pause på 30 ms). |

Disse to svakhetene på KILDE skal ikke flyttes over. De må løses ordentlig i MÅL (steg 6).

---

## 3. Feltkritiske mangler i MÅL (bekreftet av både Claude og Codex)

| # | Problem | Bevis i MÅL | Hvorfor det betyr noe på jobben |
| --- | --- | --- | --- |
| K1 | Skadegrad settes ut fra hvor sikker modellen er | `server/main.py:220-224`, brukt på `:406`, lagres i `severity` | Rapporten kan vise feil skadegrad. Modellsikkerhet er ikke skadegrad. |
| K2 | Avstand kan bare ha én verdi. Det er ingen kilde og ikke noe opprinnelig estimat. Nye felt forsvinner ved synk og innlogging. | `app_server/schema.sql:103`, `server.mjs:145-153` (`mapObservation`), `storage.js:357` (lokale rader erstattes med serverens), `storage.js:542-570` (cachen overskrives ved innlogging) | Avstandsfeltet kan ikke legges bare i skjermbildet. Det må gjennom database, server, snapshot og PDF, ellers blir det borte. |
| K3 | Bildet i gjennomgangen er et utsnitt på 110×110 piksler. Avstand vises bare som tekst. | `src/pages/Review.jsx:29` (`objectFit: 'cover'`), `:38` | Inspektøren får ikke lest meterverdien fra kameraet og kan ikke rette avstanden. |
| K4 | Analysefunn ligger i `sessionStorage`, med hele bildet per boks | `NewJob.jsx:162` (ingen reserveløsning: analysen går tapt), `Analyze.jsx:77-83` (reserveløsningen fjerner alle bilder uten å si fra), `server/main.py:408` | En lang video med mange falske positive går over lagringsgrensen. Da mister du hele analysen eller alle bildene. |
| K5 | Video: ingen sjekk for 0×0 og ingen tidsvakt. AVI sendes til hvilken som helst serveradresse. | `frameExtractor.js:23-107`, `:8-20`. `yolo.js:203-208` sender hele filen. `Settings.jsx:102` foreslår `onrender.com`. | 15 MPEG-4 Part 2-filer kan henge. Kundevideo kan bli lastet opp til en skytjeneste. |
| K6 | 27 ødelagte norske tegn i serveren | `server/main.py` (fra `c315eac`, 2026-08-16), blant annet `:33`, `:62-88`, `:320` | Feilmeldinger og klassenavn vises med tegn som «Ã¥» i stedet for «å». |

**Mindre feil (også bekreftet):**
- `NewJob.jsx:95` viser «API-nøkkel mangler» selv når YOLO er valgt.
- PDF-en skriver `12.5 m`, ikke `12,5 m` (`exportPdf.js:174`).
- Videohopp i rapporten regner tid som avstand ÷ hastighet (`Report.jsx:443`). Det blir feil når inspektøren har rettet avstanden. Funksjonen må bruke `frameTime`.
- Serveren tar første bilde i hvert intervall, ikke det skarpeste (`main.py:322-346`).
- Tailwind mangler `source()` (`src/index.css:1`). Risikoen er mindre i MÅL fordi `.gitignore` utelater det meste, men det er ikke testet i den ekte mappa.

---

## 4. Juni-commitene: hva som skal med og hva som ikke skal med

**Skal ikke flyttes** (erstattet, ikke lenger relevant eller uønsket):
- Gammelt YOLO-datasett, tilfeldig splitt og nedlastings- og byggeskript (`1736e05`, `f970649`, `9a33b03`). MÅL har kontrollerte datasett.
- Zapit-nedlasting (`32cb1bf`, `171c4dc`). Inneholder passord. Skal ikke flyttes.
- Gammel treningsherding, `best.pt`-oppslag og deploy (`b50e7b6`, `4356b72`), `dist/` (`eb5f9fe`), heuristiske bokser (`8909c76`).
- Rund klokkevelger (`db8d629`) og kompakt Analyze-side (`5c75a39`). MÅL har egne løsninger.

**Finnes allerede i MÅL, med en annen løsning:**
- Feilen der klokke og merknad ble kopiert til neste funn. MÅL har ett kort per funn, så den kan ikke oppstå.
- Retningsendring som informasjonsfunn uten grad (`observations.js:49`, `BDB` med `info: true`).
- Hvit side etter siste funn. MÅL har en annen lagringsflyt, men den må testes.
- DHT, `createImageBitmap`, `strf`-header og rå-JPEG-skanning finnes delvis (`aviParser.js:33-320`). Testes med ekte AVI-filer. Ikke kopier gammel kode.

**Mangler og trengs:** velge skarpeste bilde (`0f0f380`, `87d9ace`) og varig lagring av analysefunn (`2674ae0`, `7b94771`). Begge ligger i stegene under.

---

## 5. Beslutninger du må ta før kode skrives

| # | Spørsmål | Anbefaling |
| --- | --- | --- |
| **B1** | **Låste filer.** `CLAUDE.md` og `AGENTS.md` låser *de samme* 21 filene for både Claude og Codex. Ingen kan da endre `storage.js`, `Report.jsx`, `NewJob.jsx`, `exportPdf.js`, `reportSnapshot.js`, `app_server/*` eller `server/main.py`. Planen trenger alle disse. | Gi Codex en tydelig og tidsbegrenset rett til å endre filene som er nevnt i stegene under, for denne flyttingen. Skriv det inn i `AGENTS.md`. Claude kan ta de ulåste filene: `Review.jsx`, `frameExtractor.js`, `aviParser.js`, `Analyze.jsx`, `Settings.jsx`, `index.css` og nye moduler. |
| **B2** | **Grenstrategi.** Bygge nå, stablet oppå PR #10, eller vente til #9 er merget? | Hvis jobben er nær: stable oppå #10 nå, og la én agent eie rebasen. Ellers: merge #9 først (GitHub sier den er MERGEABLE), og bygg på `main`. |
| **B3** | **Video og personvern.** Skal originalvideo noen gang forlate maskinen eller det lokale nettet? | Nei. Lag egne felt for *analyseadresse* og *lokal videodekoder*. Råvideo sendes bare til den lokale dekoderen. |
| B4 | Gamle observasjoner uten avstandskilde | Vis avstanden uten «(est.)». Ikke gjett at den var et estimat. |
| B5 | Skadegrad | Alltid et valg inspektøren tar for skadekoder. Informasjonskoder har ingen grad. Et eventuelt forslag fra modellen lagres separat. |
| B6 | Sikkerhetskopi av jobber og bilder | Avgjør om dette må være klart før første feltbruk eller kan komme rett etter. |
| B7 | Juni-ting som droppes (punkt 4) | Godkjenn listen. |
| B8 | Skarpeste bilde | Bruk et lite vindu med kandidatbilder per intervall, og lagre tidspunktet til bildet som faktisk ble valgt. |
| **B9** | **Zapit-passordet** | **Bytt det.** Fjern det fra koden, og bruk en miljøvariabel hvis skriptet fortsatt trengs. Rensing av git-historikken er en egen sak (force-push). |

---

## 6. Stegene

Hvert steg er én PR eller commit som kan testes for seg. «Låst» betyr låst etter dagens avtale (B1).

| Steg | Hva | Filer (låst?) | Avhenger av | Ferdig når |
| --- | --- | --- | --- | --- |
| **0** | Avklar B1, B2, B3 og B9 | — | — | Avklaringene er skrevet inn i `AGENTS.md`/`CLAUDE.md` |
| **1** | **Skadegrad ≠ modellsikkerhet** (K1) | `server/main.py` (låst), `Review.jsx` (ikke låst) | 0 | Et funn med 98 % sikkerhet gir `confidence: 98`, `grad: null`, `status: pending`. Gjennomgangen krever at inspektøren velger grad for skadekoder. |
| **2** | **Norske tegn i serveren** (K6) | `server/main.py` (låst) + liten test | 0 | 0 treff på `Ã`/`â€` i `server/main.py`. Testen stopper nye feil av samme type. |
| **2b** | **Sikre YOLO-serveren** (lagt til 2026-12-15, A1–A4 godkjent av Casper) | `server/main.py`, `src/lib/yolo.js` (låst, Codex), ny `server/test_server_security.py`. Claude: `Settings.jsx`, `localVideoDecoder.js`, `start_server.bat`, `render.yaml`, `docker-compose.yml`, `.gitignore`, `.dockerignore`, `server/README.md` | 2 (og 6 for Claudes del) | Alt unntatt `GET /health` og `OPTIONS` krever servernøkkel, også fra localhost. CORS er snever som standard, og serveren lytter på `127.0.0.1` med mindre LAN velges. Grenser på video og JSON, og lås rundt start av trening. Videodekoding er av på Render. Appen har nøkkelfelt og sender nøkkelen i alle kall. Se `FORSLAG_SIKKERHET_YOLO_SERVER.md` og `STEG2B_BRIEF.md`. |
| **3** | **Avstand i datalaget** (K2) | `app_server/schema.sql`, `db.mjs`, `server.mjs` (alle låst) | 0 | Nye kolonner `estimated_distance_m` og `distance_source` legges til i eksisterende databaser via `PRAGMA table_info` + `ALTER TABLE` (samme mønster som `db.mjs:13-28`). Feltene overlever lagring, henting og ny innlogging. Gamle rader er uendret. |
| **4** | **Avstandsfelt og lesbart bilde i gjennomgangen** (K3) | `Review.jsx`, ny `src/lib/reviewValidation.js` (ikke låst) | 3 | Hvert kort har feltet «AVSTAND (M)», forhåndsutfylt med estimatet. Feltet godtar komma, punktum og «m», og avviser tom verdi, negative tall og tekst. En uendret verdi lagres som `estimat`, en endret som `inspector`, og estimatet beholdes. Bildet vises helt (`contain`), slik at meterverdien kan leses. *Claudes tillegg:* `Analyze.jsx:81` skal vise en tydelig feil i stedet for å fjerne bildene uten å si fra (midlertidig, til steg 8). |
| **5** | **Rapport, snapshot og PDF** | `reportSnapshot.js` (+test), `Report.jsx`, `exportPdf.js`, `server.mjs` (alle låst) | 3, 4 | Desimalkomma. «(est.)» bare når kilden er `estimat`. Stabil sortering på avstand innen hver strekning. Gamle snapshots er fortsatt gyldige (feltene er valgfrie, skjemaversjon 2 beholdes). Videohopp bruker `frameTime` (`Report.jsx:443`). Gjelder både utkast-PDF og godkjent server-PDF. |
| **6** | **Video i nettleseren** (K5) | `frameExtractor.js`, `aviParser.js`, `Analyze.jsx`, `Settings.jsx` (ikke låst), `NewJob.jsx` (låst) | 0 (B3) | `UNDECODABLE_VIDEO`, sjekk for 0×0 og *ekte* tidsvakter for `loadedmetadata` og `seeked`. Eksplisitt liste over lokale adresser som er lov, og `redirect: 'error'`. **Begge innganger** (Nytt oppdrag og Analyser) bruker den lokale dekoderadressen. H.264 sendes aldri til serveren. `onrender`-forslaget fjernes. API-nøkkelvarselet i NewJob tar hensyn til valgt leverandør. |
| **7** | **Bedre bildeuttrekk på serveren** | `server/main.py` (låst) | 6 | Skarpeste bilde i et lite vindu. Tidspunktet til bildet som ble valgt. Tydelig feil når ingen bilder kan dekodes. Midlertidige filer ryddes alltid. `dim` som tall gir ikke 422. |
| **8** | **Varig lagring av analysefunn og bilder** (K4) | `NewJob.jsx`, `storage.js` (låst), `Analyze.jsx`, `Review.jsx` | 3 | Funn og bilder lagres i IndexedDB, ikke i `sessionStorage`. Ett bilde per videobilde, ikke ett per boks. Ingen fjerning av bilder uten beskjed. Køen tåler nye forsøk uten duplikater. **Må være ferdig før lange, ekte videoer analyseres.** |
| 9 | Lav risiko | `index.css` (ikke låst), hjelpetekst for AVI, parserdetaljer | — | `source("../src")` testet med `npm run build` i en ren kopi. |
| **10** | **Feltaksept** | — | 1–8 | Alle automatiske tester er grønne, og sjekklisten i punkt 7 er gått gjennom med ekte video. |

Rekkefølgen er Codex' forslag. Claude har lagt til to ting: midlertidig feilmelding i steg 4, og at API-nøkkelvarselet tas i steg 6 fordi `NewJob.jsx` uansett endres der.
Steg 1, 2, 2b og 7 endrer alle `server/main.py` og må tas etter hverandre, i den rekkefølgen. Steg 2b må være ferdig før steg 10 (feltaksept). Steg 6 kan gå samtidig med dem. Steg 3 må være ferdig før 4, 5 og 8.

---

## 7. Tester

**Automatisk, i MÅL (kjør for hvert steg som berører området):**
- `npm run test:app-server` (steg 3, 4, 5, 8), `npm run test:report-snapshot` (steg 5), `npm run lint`, `npm run build` (i ren kopi, skriver `dist/`)
- `python -m unittest discover -s server -p "test_*.py"` (steg 1, 2, 7)
- Kjente feil som finnes fra før på `main`, og som ikke er regresjoner: `scripts/import_review_queue_manifest.test.mjs` (1 av 2 består), lint `app_server/server.test.mjs:1280`.

**Tester fra KILDE som skal tilpasses (ikke kopieres rett over):**
`scripts/test_video_frame_selection.mjs` (+ tidsvakt), `server/test_extract_frames_fmp4.py`, `server/test_yolo_severity_not_confidence.py`, `scripts/test_review_validation.mjs`, `scripts/test_report_pdf_segments.mjs` (til snapshot-PDF).

**Nye tester:** databasemigrering fra gammel database, lagring og ny innlogging med avstandsfeltene, snapshot med og uten de nye feltene, liste over lokale adresser (localhost, privat IP, `.local`, `::1` er lov; onrender, ngrok, devtunnel, offentlig IP og redirect avvises).

**Manuell sjekkliste med ekte video** (fra `D:\zapit_videoer`, bare lest, aldri endret):
1. H.264 MP4 i både Nytt oppdrag og Analyser: ingen kall til `/extract-frames`.
2. MPEG-4 Part 2 MP4: uten lokal server gir den en tydelig feil og henger ikke på 0/0. Med lokal server dekodes den, i begge innganger.
3. MP4 med navnet `.avi`: behandles som MP4.
4. AVI/MJPEG: dekodes i nettleseren. Reserveløsningen via lokal server virker. Skarpeste bilde velges.
5. Sky- eller tunneladresse satt opp: ingen POST med video (sjekk nettverksfanen).
6. Avstand hele veien: hvert kort har sitt eget estimat. La ett stå uendret og rett ett annet til `3,90`. `abc`, tom verdi og negative tall avvises. Velg grad. Lukk appen, åpne den igjen og logg inn på nytt: verdiene er der. Lag utkast-PDF og godkjent PDF: desimalkomma, sortering og «(est.)» bare på den uendrede.
7. Lang video med mange funn: analysen fullføres og bildene finnes i rapporten (steg 8).

---

## 8. Risiko

- **Feltdata går tapt:** Hvis bare skjermbildet endres, blir avstandsfeltene borte ved synk og innlogging. Steg 3 må komme før steg 4.
- **Regresjon:** Å kopiere hele filer fra KILDE (`storage.js`, `findingsStore.js`, `Report.jsx`, `exportPdf.js`) ødelegger innlogging, SQLite-synk og snapshots. Flytt funksjonen, ikke filen.
- **Personvern:** En liste over lovlige adresser i appen er ikke nok alene. Serveren i MÅL har tre svakheter:
  - CORS står som standard til `*` (`server/main.py:50-51`).
  - Den lytter på alle nettverkskort (`0.0.0.0`, `main.py:947`, `server/README.md:42`).
  - Den har ingen autentisering (`server/README.md:95`).

  Serveren bør bare lytte på `127.0.0.1` eller et kjent lokalt nett, og ha `ALLOWED_ORIGINS` satt.
- **Telefon:** Skarphetsberegning, base64-bilder og mange bilder gir minnepress, og uttrekket stopper når skjermen låses (åpent punkt fra før).
- **Passordet** i `scripts/last_ned_bilder.py` (B9).

---

## 9. Ikke verifisert

- Ingen tester, `build`, `lint` eller PDF-generering er kjørt. Begge agentene bare leste.
- Ingen ekte video er åpnet. Støtte for MPEG-4 Part 2, ulike AVI-varianter og ytelse på telefon er ikke prøvd i praksis.
- Byggetid med Tailwind i den ekte mappa på MÅL er ikke målt. Mappene som ikke er utelatt er ca. 158 MB (målt av Claude), men det er ikke testet om bygget henger.
- Eksisterende SQLite-databaser, gamle snapshots og lokale jobbcacher er ikke prøvd mot en migrering.
- Koden starter serveren på `0.0.0.0`. Om brannmuren på PC-en faktisk slipper den ut på nettet, er ikke kontrollert.
