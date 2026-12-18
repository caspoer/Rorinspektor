## Plan for å få feltklar-funksjonene inn i samlet målgren

**Anbefalt retning:** Ikke merge, cherry-pick eller rebase feltklar-grenen direkte inn i målet. KILDE og MÅL har felles historikk, men MÅL er omskrevet rundt innlogging, SQLite, rapportsnapshot og nye review-/datasettflyter. En direkte merge vil trekke med hele juni-historikken og er ikke en trygg integrasjon.

Portér i stedet de nødvendige funksjonene som små, måltilpassede endringer på `origin/claude/project-thread-qukrqy` (`2f9291f`), etter at låsekonflikten er avklart.

Jeg har kun lest KILDE-arbeidsmappen og MÅL via den oppgitte git-refen. Ingen filer, Git-refs, tester eller feltvideoer er endret eller kjørt. `D:\zapit_videoer` er ikke berørt.

**Feltklar release-gate:** MÅL bør ikke brukes med AVI eller annen nettleser-udekodbar feltvideo mens en sky-/tunneladresse kan være konfigurert som YOLO-server. Dagens MÅL kan sende hele videofilen til den adressen.

### A. Funksjonskart

| Funksjon | Kilde-commit(s) | Status i MÅL | Bevis i MÅL | Trengs på jobben? |
|---|---|---|---|---|
| Gammel YOLO-datasettstruktur, rådataoppsett og nedlastings-/byggeskript | `1736e05`, `f970649`, `9a33b03` | **Erstattet av annen løsning** | MÅL har kontrollert, versjonert datasettlogikk i `server/dataset_preparation.py:1-6`, taksonomivalidering i `:45-86` og en separat trainerflyt i `yolo_trainer/README.md:3-20`. | **Nei, ikke for denne feltjobben.** Gammel tilfeldig splitt og gamle datasettartefakter må ikke porteres. |
| Zapit-bildenedlasting og cookie-håndtering | `32cb1bf`, `171c4dc` | **Ikke lenger relevant** | MÅL har manifest-/vurderingskøimport, ikke en offisiell Zapit-nedlaster; se blant annet `scripts/import_review_queue_manifest.mjs` og MÅLs kontrollerte datasettflyt. | **Nei.** Kildehistorikken inneholder hardkodet hemmelighetsmateriale. Det må ikke flyttes; eventuell ny innhenting krever separat, autorisert og hemmelighetshåndtert design. |
| AI-feilhåndtering, flersegment-/notatbevaring og eldre rapportduplikatrettelser | `8909c76` | **Erstattet av annen løsning** | MÅL har annen review-/lagringsarkitektur i `src/lib/reviewObservations.js:20-54` og `src/lib/reportSnapshot.js:73-113`. | **Ja, som egenskap, ikke som kodeport.** MÅL må testes for bevaring av eksisterende observasjoner ved ny analyse. |
| Gammel heuristisk treningsboks/fullbilde-boks | `8909c76` | **Ikke lenger relevant** | MÅL krever eksplisitte bokser og validerer dem i `server/dataset_preparation.py:135-154`. | **Nei.** MÅL må ikke tilbakeføre heuristiske bokser. |
| Lokal backup/gjenoppretting og YOLO-modellpersistens | `615850c` | **Delvis** | MÅL bruker IndexedDB for datasett i `src/lib/storage.js:29-76`, localStorage-cache for jobber i `:290-322`, og server-/snapshotflyt for rapporter. | **Ja, men som egen feltdata-/backupoppgave.** Ikke kopier gammel localStorage-arkitektur. |
| Gammel treningshardening, deployregel og robust `best.pt`-oppslag | `b50e7b6`, `4356b72` | **Erstattet av annen løsning** | MÅL har frosne datasettregler i `src/lib/yolo.js:102-192`, treningskontrakter og egne modellartefakter. | **Nei, ikke i feltklar-porten.** Vurder separat hvis en konkret modellartefaktfeil finnes. |
| Fjerning av generert `dist/` fra Git | `eb5f9fe` | **Ikke lenger relevant** | MÅL ignorerer `dist` i `.gitignore:10-13`. | **Nei.** |
| SessionStorage-kvotefeil under analyse | `7b94771` | **Delvis** | MÅL forsøker fallback i `src/pages/Analyze.jsx:76-83`, men fallbacken striper `frameBase64` og kan dermed fjerne rapportbilder. | **Ja.** Feltflyten skal ikke lykkes ved å miste bevisbildene. |
| Hopp over / håndter ulesbare bilder før analyse | `786f1c7` | **Delvis** | MÅLs analysebane går direkte gjennom bildekoding i `server/main.py:356-411`; den har ikke KILDES samlede forhåndsvalidering. | **Ja.** Ugyldige data må gi tydelig, kontrollert feil uten modellkjøring eller delvis uklar tilstand. |
| Durabel findings-/reviewkø i IndexedDB i stedet for bare sessionStorage | `2674ae0` | **Mangler** | MÅLs IndexedDB brukes for datasett, ikke reviewfunn: `src/lib/storage.js:29-76`. Analysefunn ligger fortsatt i sessionStorage i `src/pages/NewJob.jsx:162` og `src/pages/Analyze.jsx:76-83`. | **Ja.** Nødvendig for store analyser og for å bevare bilder til rapport. |
| AVI-forhåndsvisning kan være svart selv om rammeuttrekk fungerer | `199c07a` | **Mangler** | MÅLs `NewJob.jsx` viser video, men har ingen tilsvarende forklaring ved AVI i den aktuelle flyten. | **Ja, lav prioritet.** Relevant UX når videohåndteringen ellers er stabil. |
| Race-/livsløpsrettelse ved bilde-resize i AVI-parser | `78af9ce` | **Delvis** | MÅL har en annen AVI-parser og bildehåndtering. | **Usikker.** Ikke portér mekanisk; dekk med regresjonstest for flere rammeoperasjoner. |
| JPEG-DHT-injisering og bounds checks for problematisk MJPEG-AVI | `a46cf9c`, `1ccb36a` | **Delvis** | MÅL har DHT-håndtering i `src/lib/aviParser.js:33-102`. | **Ja.** Test problematiske MJPEG-filer før eventuell detaljport. |
| Mobilkompakt Analyze-grensesnitt | `5c75a39` | **Erstattet av annen løsning** | MÅL har et annet Analyze-grensesnitt i `src/pages/Analyze.jsx`. | **Nei, lav prioritet.** Test mobilvisning etter funksjonelle rettelser. |
| Hvit side / feil tilstand etter sluttført review | `e2acf99` | **Erstattet av annen løsning** | MÅL har eget save-løp i `src/pages/Review.jsx:152-195` og `src/lib/reviewObservations.js:27-54`. | **Ja.** Test feil, retry og fullføring i MÅLs egen arkitektur. |
| Retningsendring og observasjoner uten skadegrad | `abe614e`, `a0bfd6d` | **Erstattet av annen løsning** | MÅL har `BDB`/retningsendring som informasjonsfunn i `src/constants/observations.js:49`; Review skjuler grad for `obs?.info` i `src/pages/Review.jsx:66-83`. | **Ja, semantikken finnes allerede.** Ikke gjeninnfør gammel RE-modell mekanisk. |
| Sirkulær klokkevelger | `db8d629` | **Erstattet av annen løsning** | MÅL bruker funksjonelt rutenett i `src/pages/Review.jsx:85-99`. | **Nei, lav prioritet.** |
| Skarpeste ramme per intervall i nettleser/AVI-flyt | `0f0f380` | **Mangler** | MÅL har ingen `src/lib/sharpness.js`; serveren tar første bilde i intervallet, se `server/main.py:322-346`. | **Ja.** Viktig for lesbarhet av meter-overlay og inspeksjonsfunn. |
| `createImageBitmap` med `Image`-fallback | `61ac279` | **Finnes likeverdig** | MÅL har beslektet dekoder-/fallbacklogikk i `src/lib/aviParser.js:204-259`. | **Ja, men som regresjonstest.** |
| Diagnostikk og rå-JPEG-fallback ved AVI-problemer | `3e34344` | **Delvis** | MÅL har beslektet diagnostikk/råskanning i `src/lib/aviParser.js:204-320`. | **Ja.** Verifiser mot reelle AVI/MJPEG-problemtilfeller før mer kode flyttes. |
| Headerløse MJPEG-filer: `strf`-header, bare frame-markører og fallback | `3f0362c`, `3b540cb`, `a3ba594` | **Delvis** | MÅL har `strf`-bane i `src/lib/aviParser.js:105-124` og råframe-skanning i `:263-320`. | **Ja.** Selektiv test-/feilretting, ikke blind cherry-pick. |
| OpenCV-basert serveruttrekk for AVI | `87d9ace` | **Delvis** | MÅL har `/extract-frames` i `server/main.py:301-348`, men velger første ramme, ikke skarpeste, og dagens klient kan sende til vilkårlig serveradresse. | **Ja.** Må kombineres med sikker lokal fallback og faktisk valgt tidspunkt. |
| Tailwind-kildescoping for å unngå scanning av stor arbeidsmappe | `0f5ad27` | **Mangler** | MÅL har `@import "tailwindcss";` uten `source()` i `src/index.css:1`. | **Ja, men etter feltkritiske data-/videorettelser.** Byggmåling må gjøres i eget testmiljø. |
| Inspektørstyrt avstand, originalt estimat, kilde og synlig meter-overlay | `0f5ad27` | **Delvis** | MÅL har bare `distanceM` i snapshot i `src/lib/reportSnapshot.js:21-41`; Review viser avstand som tekst og bruker bildebeskjæring i `src/pages/Review.jsx:28-39`. | **Ja, kritisk.** Dette er kjerneløsningen for feltbruk. |
| Per-funn reviewstate og hindring av at klokke/notat kopieres | `0f5ad27` | **Finnes likeverdig** | Ett `FindingCard` per funn i `src/pages/Review.jsx:10-123`; oppdatering bytter bare valgt objekt i `:144-150`. | **Ja.** Den gamle delte-state-feilen er statisk eliminert, men mobilinteraksjon må testes. |
| Transaksjonslignende lagring av reviewfunn/bilder, konfliktkontroll og retry | `0f5ad27` | **Mangler** | MÅL har review-sync i `src/lib/storage.js:324-371`, men ingen påvist ekvivalent durabel bilde-/køgaranti; sessionStorage-fallbacken kan fortsatt miste bilder. | **Ja.** Feltdata og rapportbilder må tåle nettverksfeil/retry. |
| Backup/import av reviewbilder uten API-nøkler | `0f5ad27` | **Delvis** | MÅL har serveropplastede rapportbilder og snapshot, men ingen påvist tilsvarende eksport/import av feltdata og bilder. | **Ja, men kan være separat etter første feltklare release.** |
| Segmentriktig rapport/PDF, avstandssortering, estimatmerking og norsk desimal | `0f5ad27` | **Delvis** | MÅL har snapshot/PDF, men PDF skriver punktum med `toFixed(1)` i `src/lib/exportPdf.js:172-180`; proveniensfeltene finnes ikke. | **Ja.** Må fungere likt i skjermrapport, utkast-PDF og godkjent server-PDF. |
| Modellkonfidens skal ikke bli skadegrad; streng AI-/ramme-/klassekontrakt | `0f5ad27` | **Mangler** | MÅL mapper confidence til grad 2–5 i `server/main.py:220-224` og bruker den i `/analyze` på `:406`. | **Ja, kritisk.** Inspektøren må sette faktisk skadegrad. |
| Nettleserhardning: feilmerket MP4/AVI, 0×0, draw-feil og kontrollert avvisning | `0f5ad27` | **Delvis** | MÅLs `src/lib/frameExtractor.js:23-107` mangler 0×0-guard og reell watchdog. | **Ja, kritisk.** |
| Leverandørbevisst API-nøkkelvarsel | `0f5ad27` | **Delvis** | Analyze har riktig providerlogikk i `src/pages/Analyze.jsx:38-45`, men NewJob har kun `!!getApiKey()` i `src/pages/NewJob.jsx:95`. | **Ja.** |
| Feltpakkens målrettede tester | `0f5ad27` | **Mangler** | MÅLs teststruktur er annerledes; eksisterende tester dekker ikke hele feltpakkens kontrakt. | **Ja.** Testintensjonen skal portes, ikke filene ukritisk. |
| Lokal, privat fallback for udekodbar video; ingen sky-/tunnelopplasting | `beeae75` | **Mangler** | MÅL sender AVI med enhver konfigurert URL i `src/lib/frameExtractor.js:8-20`, og `src/lib/yolo.js:195-216` POSTer hele filen til `/extract-frames`. | **Ja, kritisk.** |
| Serverkontrakt: skarpeste ramme, faktisk valgt tidspunkt, numerisk `dim`, tomt-resultat-feil og bedre feildetalj | `beeae75` | **Delvis** | MÅL har serverendepunkt, men velger første ramme i `server/main.py:322-346`, og klienten gir generiske analysefeil i `src/lib/yolo.js:90-92`. | **Ja.** |
| Eksplisitt kobling mellom valgt lokal server og frame extractor | `beeae75` | **Delvis** | KILDE kobler bare `Analyze.jsx`; KILDENS `NewJob.jsx:146-148` sender ikke `{ serverUrl }`. MÅL må dekke begge veier. | **Ja.** Dette er et faktisk kildegap som ikke må videreføres. |

### B. Claudes funn C1–C10

- **C1 — bekreftet.** `app_server/schema.sql:103` har kun `distance_m`; `app_server/server.mjs:127-153` mapper kun `avstand` ↔ `distance_m`; jobb-GET sorterer på `distance_m` i `:1174-1182`. `src/lib/reportSnapshot.js:31` tar kun med `distanceM`, og `:152` krever gyldig, ikke-negativ lengdeposisjon. Det finnes ingen lagring av opprinnelig estimat eller avstandskilde.

  Viktig presisering: Jobber ligger ikke i IndexedDB. IndexedDB brukes for treningsdatasettet i `src/lib/storage.js:29-76`; jobber ligger som JSON i scoped localStorage i `:290-322`. Etter innlogging overskriver `initializeJobStorage()` lokal jobb-cache med serverdata i `:542-570`, så nye felter vil forsvinne ved rehydrering dersom SQLite-migrering og mapping ikke leveres samlet.

- **C2 — bekreftet.** `server/main.py:220-224` definerer `confidence_to_grad()`, og `/analyze` setter `"grad": confidence_to_grad(conf)` på `:406`. Dette er faglig feil: modellkonfidens er ikke skadegrad.

- **C3 — bekreftet.** MÅL har 27 mojibake-sekvenser i `server/main.py`, fordelt over 21 linjer, blant annet apptittel (`:33`), klassenavn som returneres til bruker (`:62-88`) og feilmelding fra `/extract-frames` (`:320`). Kontroll av `src/`, `app_server/`, `server/` og `scripts/` fant dette kun i `server/main.py`. Feilkodingen ble først introdusert i `c315eac` og er beholdt/overskrevet i senere endringer. KILDEs `server/main.py` har ingen tilsvarende treff når den leses som UTF-8.

- **C4 — delvis.** MÅL mangler både 0×0-sjekk og ekte tidsvakt: `src/lib/frameExtractor.js:29-39` bygger tidsliste uten dimensjonskontroll; `:57-67` bruker bildedimensjonene direkte; `:73-84` har bare 30 ms forsinkelse etter at `seeked` allerede har skjedd. Det er ikke en watchdog hvis `loadedmetadata` eller `seeked` aldri kommer.

  KILDE forbedrer 0×0-tilfellet med `UNDECODABLE_VIDEO` og lokal fallback, men har heller ikke en virkelig watchdog. Derfor er påstanden om manglende målbeskyttelse bekreftet, mens påstanden om at KILDE fullt løste tidsavbrudd er avkreftet.

- **C5 — bekreftet.** MÅL sender alle AVI-er til en hvilken som helst ikke-tom `yoloServerUrl` i `src/lib/frameExtractor.js:8-20`. `src/lib/yolo.js:203-208` legger ved hele videofilen i `FormData` og POSTer den til `${url}/extract-frames`. Ingen lokal-/privat-adressekontroll finnes. KILDENS lokale allowlist er relevant, men må styrkes med redirect-nekt og test.

- **C6 — bekreftet.** MÅLs `server/main.py:322-346` leser sekvensielt og JPEG-koder første bilde når `idx % step === 0`. Det finnes ikke kandidatvindu, skarphetsscore eller valg av beste ramme. `src/lib/sharpness.js` finnes ikke i MÅL. KILDE velger kandidater per intervall med skarphetsscore og returnerer tidspunktet til det faktisk valgte bildet.

- **C7 — bekreftet, med runtime-forbehold.** MÅL bruker ett `FindingCard` per funn i `src/pages/Review.jsx:10-123`, kontrollerte verdier fra hvert enkelt funn i `:85-106`, og oppdaterer kun valgt indeks i `:144-150`. Det finnes ikke lenger en delt klokke-/merknad-state som statisk kan lekke fra funn til funn. Avstand er bare tekst på `:38`; det finnes ingen redigerbar kontroll. Reell mobilinteraksjon er ikke kjørt.

- **C8 — bekreftet.** `src/pages/NewJob.jsx:95` beregner bare `hasApiKey = !!getApiKey()`, og `:215-218` viser fast API-nøkkelvarsel. MÅL har YOLO og VLM i `src/pages/Settings.jsx:74-116`, og Analyze har allerede korrekt provideravhengig logikk i `src/pages/Analyze.jsx:38-45`.

- **C9 — bekreftet.** `src/lib/exportPdf.js:172-180` bruker `o.avstand.toFixed(1)`, som gir punktum, for eksempel `12.5 m`.

- **C10 — delvis.** MÅL har nøyaktig `@import "tailwindcss";` i `src/index.css:1`, altså uten `source()`. `.gitignore` ekskluderer mye potensielt tungt materiale, blant annet miljøer, appdata, råbilder og flere treningsutdata (`.gitignore:10-16`, `:37-72`, `:102-105`). Det gjør lavere risiko sannsynlig, men den påståtte størrelsen på ca. 158 MB og faktisk byggetid/heng er **ikke verifisert**. `npm run build` ble ikke kjørt fordi det skriver `dist/`.

### C. Hvor funksjonene skal inn i MÅL

Før kodestart må det avklares at de nødvendige filene faktisk kan endres. `CLAUDE.md:24` sier at Codex eier Node-app, database, rapportflyt og PDF, mens både `CLAUDE.md:26-50` og `AGENTS.md:26-50` samtidig låser de samme sentrale filene. Dette er en reell blokkering, ikke bare dokumentasjonsstøy.

#### Foreslått datakontrakt for avstand

Bruk tre felt konsekvent:

- `avstand`: gjeldende, operatørgodkjente meterverdi.
- `avstandEstimert`: opprinnelig tids-×-hastighet-estimat; settes én gang og overskrives aldri av senere operatørretting.
- `avstandKilde`: `estimat` eller `inspector`. Historiske rader uten feltet er `null`/ukjent, ikke automatisk estimat.

`frameTime` skal fortsatt være tidspunktet for den faktiske valgte rammen. Videoavspilling må bruke `frameTime`, ikke korrigert avstand delt på hastighet: etter en manuell meterretting kan disse med hensikt være ulike.

```text
FindingCard / Review
  ├─ scoped localStorage-cache for jobben
  ├─ valgfri metadata i IndexedDB-datasettpost
  └─ POST review-observations
       └─ SQLite observations
            └─ GET/rehydrering etter innlogging
                 └─ reportsnapshot
                      ├─ skjermrapport og utkast-PDF
                      └─ godkjent, servergenerert PDF
```

IndexedDB er altså ikke autoritativ jobblagring. Den kan få avstandsmetadata som datasettsideinformasjon, men den autoritative felt-/rapportveien er localStorage-cache + SQLite + snapshot.

| Funksjon | Målfil(er) | Låst nå? | Konkret måltilpasning |
|---|---|---:|---|
| Avstandskontrakt og SQLite-migrering | `app_server/schema.sql`, `app_server/db.mjs`, `app_server/server.mjs`, relevante servertester | Ja | Nye databaser får `estimated_distance_m REAL` og nullable `distance_source` med tillatte verdier `estimat`/`inspector`. `db.mjs` må inspisere `PRAGMA table_info(observations)` og gjøre additive `ALTER TABLE`-migreringer. Kun å endre `schema.sql` er ikke nok for eksisterende databaser. Utvid `writeObservation`, `mapObservation`, `/sync`, review-endepunktet og enkeltobservasjons-API-et, slik at feltene overlever rundtur. |
| Bevaring av eksisterende feltdata | `app_server/db.mjs`, `app_server/server.mjs`, `src/lib/storage.js` | Ja | Ikke omskriv gamle rader. Nye SQLite-kolonner starter som `NULL`; gammel `avstand` beholdes. Når servermappingen er på plass, vil rehydrering i `initializeJobStorage()` ikke lenger kaste bort de nye feltene. LocalStorage beholder allerede ukjente egenskaper gjennom objektspredning, men er ikke tilstrekkelig alene. |
| Avstandsfelt, manuell grad og bildevisning i Review | `src/pages/Review.jsx`, ny ren modul som `src/lib/reviewValidation.js`, eventuelt Review-test | Review: nei; ny modul: nei | Legg til per-kort-feltet **AVSTAND (M)**, forhåndsutfylt fra hvert funns eget estimat. Godta komma, punktum og valgfri `m`; rund kontrollert til centimeter; avvis tomt, negativt, tekst og urimelig stor verdi. Ved bekreftelse: uendret verdi blir `estimat`; endret verdi blir `inspector`; opprinnelig estimat beholdes. Ikke del formstate mellom kort. Vis bildet med `objectFit: contain` og mørk bakgrunn, så meter-overlay kan leses. For ikke-informasjonsfunn skal faktisk grad være et eksplisitt inspektørvalg. |
| Datasettside-metadata | `src/pages/Review.jsx`; eventuelt `src/lib/storage.js` | Review: nei; storage: ja | Når et funn kopieres til treningsdatasettet, send med avstand/proveniens som metadata dersom sporbarheten skal beholdes. `storage.js` lagrer allerede metadata den får. Dette er ikke rapportens sannhetskilde og må ikke brukes som erstatning for SQLite-migreringen. |
| Frosset rapportsnapshot | `src/lib/reportSnapshot.js`, `src/lib/reportSnapshot.test.mjs` | Ja | Legg til valgfrie `estimatedDistanceM` og `distanceSource` i observasjonssnapshotet. Anbefaling for første feltrelease: behold `REPORT_SCHEMA_VERSION = 2` og gjør de nye feltene additive/valgfrie, slik at gamle snapshots og rapportutkast fortsatt er gyldige. Ikke krev proveniens for gamle rapporter. Hvis dette senere skal bli obligatorisk, lag en kontrollert v3-normalisering som fortsatt leser v2. |
| Skjermrapport, utkast-PDF og godkjent PDF | `src/pages/Report.jsx`, `src/lib/exportPdf.js`, `app_server/server.mjs`, PDF-/snapshottester | Ja | Én felles formatteringsregel for norsk desimaltegn og `(est.)` kun når `avstandKilde === 'estimat'`. Sortér stabilt på numerisk avstand innen riktig segment; la gamle/null-rader havne kontrollert sist. Oppdater både klient-PDF-banen i `Report.jsx:374-395` og snapshot-/server-PDF-banen gjennom `snapshotToPdfData()` i `exportPdf.js:267-304`. Ikke gjenbruk beregnet avstand som videotid i `Report.jsx:439-444`; bruk `frameTime` når det finnes. |
| Konfidens er ikke skadegrad | `server/main.py`, Review-validering, Python-test | Ja | Fjern `confidence_to_grad()` som grunnlag for observasjonens `grad`. Returnér `grad: null`, behold `confidence` separat, og angi eventuelt `gradeSource: 'not_assessed'`. Dersom en modell senere faktisk foreslår grad, må det være et eksplisitt `suggestedGrad`, aldri en omskrevet confidence. Review må kreve menneskelig grad når observasjonen ikke er informativ. |
| Retting av ødelagte norske tegn | `server/main.py`, tekst-/kontraktstest | Ja | Reparer de 27 konkrete mojibake-sekvensene som UTF-8-kilde, uten å masse-erstatte blindt i resten av repoet. Legg til en liten statisk test som stopper nye U+00C3/U+00E2-sekvenser i brukersynlige servertekster. |
| Sikker nettleseruttrekking og lokal fallback | `src/lib/frameExtractor.js`, `src/lib/aviParser.js`, ny `src/lib/sharpness.js`, `src/pages/NewJob.jsx`, `src/pages/Analyze.jsx`, `src/pages/Settings.jsx` | NewJob: ja. Resten: nei. | Nettleseren prøves alltid først. Bare en klassifisert `UNDECODABLE_VIDEO` kan starte reserveflyt. Legg inn 0×0-kontroll, sikker ressursopprydding og reelle tidsvakter både for uteblitt `loadedmetadata` og `seeked`. En dekodbar H.264-video må aldri lastes opp til `/extract-frames`. |
| Lokalitet og personvern for `/extract-frames` | `src/lib/frameExtractor.js`, `src/pages/Settings.jsx`, `server/README.md` | frameExtractor/Settings/README: nei | Bruk eksplisitt allowlist for `localhost`, loopback, RFC1918, link-local, `.local` og `::1`; avvis sky, Render, ngrok, devtunnel og offentlig IP før filen leses i `FormData`. Bruk `redirect: 'error'` eller tilsvarende for å hindre at en lokal URL kan videresende videoposten til ekstern adresse. Endre Settings-teksten som i dag foreslår `https://din-server.onrender.com` for YOLO. Anbefalt design er separate felt for analyseadresse og **lokal videodekoderadresse**, slik at ikke en ekstern analyseadresse automatisk blir råvideo-opplastingsmål. |
| Begge analyseinnganger | `src/pages/NewJob.jsx`, `src/pages/Analyze.jsx` | NewJob: ja; Analyze: nei | Begge må sende eksplisitt lokal dekoderadresse til frame extractor. Ikke kopier KILDENS hull: KILDE koblet bare Analyze til den nye options-signaturen, mens `NewJob.jsx` fortsatt mangler den. Dette må testes i begge veier. |
| Serveruttrekk: skarphet, riktig tidspunkt og feilkontrakt | `server/main.py`, nye Python-tester | Ja | Velg best ramme fra et avgrenset kandidatvindu per intervall med dokumentert skarphetsmål, returnér tiden til den valgte rammen, og la klienten beregne avstand fra tid × hastighet. Gi kontrollert feil når ingen rammer kan dekodes, rydd tempfil alltid, og godta numerisk `dim` uten 422. |
| Providerbevisst varsel i Nytt oppdrag | `src/pages/NewJob.jsx` | Ja | Bruk samme leverandøravhengige regel som `Analyze.jsx:38-45`: Gemini krever Gemini-nøkkel, YOLO krever relevant serverinnstilling, VLM krever VLM-adresse og Claude krever Anthropic-nøkkel. Varselet må beskrive den faktiske mangelen. |
| Durabel reviewkø og rapportbilder | Ny review-draft-/bildekomponent, `src/pages/NewJob.jsx`, `src/pages/Analyze.jsx`, `src/pages/Review.jsx`, `app_server` ved behov | Dels ja | Ikke la `sessionStorage`-fallback som fjerner bilder være en gyldig suksessvei. Lagre analysemetadata og bilder durabelt, med analyse-/funn-ID-er, før review markeres komplett. Bevar køen på feil, unngå duplikater ved retry og sikre at rapportbildene kan lastes opp senere. MÅLs server-/snapshotarkitektur bør beholdes; KILDENS gamle localStorage-format skal ikke kopieres. |
| Tailwind-scope | `src/index.css` | Nei | Test `@import "tailwindcss" source("../src");` mot MÅLs Tailwind-versjon i ren byggjobb. Dette kan komme etter feltkritiske data- og videorettelser. |

#### Migrering og gamle jobber

1. Legg til SQLite-kolonnene additivt, uten tabellrebygging i første omgang.
2. Behold alle eksisterende observasjoner og alle eksisterende snapshots uendret.
3. Tolk manglende `avstandKilde` som **ukjent/historisk**, ikke som `estimat`.
4. Vis fortsatt den gamle `avstand`-verdien, men ikke legg på `(est.)` uten eksplisitt kilde.
5. Sett kun estimat/kilde når et nytt funn opprettes eller når inspektøren eksplisitt går gjennom en gammel observasjon på nytt.
6. Sørg for at database-migrering, servermapping, snapshot og begge PDF-baner leveres sammen. Ellers vil en ny innlogging eller ny reportsnapshot kunne fjerne proveniensfelt.

### D. Rekkefølge

1. **Avklar styring før kode.**

   Casper avklarer låsekonflikten og velger basegrenstrategi. Ingen feltklar-PR bør begynne før det er tydelig hvem som kan endre `NewJob`, `storage`, `reportSnapshot`, `exportPdf`, `Report`, `app_server/*` og `server/main.py`.

2. **PR/commit 1: Konfidens er ikke grad.**

   Endre kun serverkontrakten for `grad`, legg til Python-kontrakttest, og verifiser at Review krever menneskelig gradering for relevante funn. Dette er en faglig sikkerhetsrettelse med liten avhengighet.

3. **PR/commit 2: Reparér norsk tekstkoding i serveren.**

   Isolert UTF-8-retting og statisk regresjonstest. Hold denne separat fra funksjonelle videoendringer, slik at den er enkel å kontrollere og reversere.

4. **PR/commit 3: Legg avstandsproveniens gjennom hele den durable dataveien.**

   Start med SQLite-skjema, `db.mjs`-migrering, servermapping og app-server-tester. Dette må komme før UI, slik at et nytt felt ikke kan se riktig ut lokalt og forsvinne ved innlogging.

5. **PR/commit 4: Review-kortet for avstand og menneskelig kontroll.**

   Legg til ren valideringsmodul og per-kort UI. Gjør bildeoverlay lesbart. Test parsing, uendret/endrede estimater, manuell grad og at ett kort ikke påvirker neste.

6. **PR/commit 5: Rapport, snapshot og begge PDF-baner.**

   Før proveniens til snapshot, skjermrapport, utkast-PDF og godkjent server-PDF. Innfør norsk desimalformat, stabil sortering og `(est.)` på riktig grunnlag. Dette avhenger av PR 3 og PR 4.

7. **PR/commit 6: Privat videofallback i klienten.**

   Implementér `UNDECODABLE_VIDEO`, 0×0-guard, metadata-/seek-watchdogs, allowlist, redirect-nekt og tydelige feil. Koble både NewJob og Analyze eksplisitt til lokal dekoderadresse. Oppdater Settings-/README-tekst samtidig.

8. **PR/commit 7: Bedre lokal serverdekoding.**

   Portér skarphetsutvalg, faktisk valgt tid, responsvalidering, tomt-resultat-feil, tempfilopprydding og numerisk `dim`. Dette avhenger av PR 6 for at klientens kontrakt er fast.

9. **PR/commit 8: Durabel reviewkø og bildesikkerhet.**

   Fjern løsningen der review lykkes etter at bilder er strippet. Innfør idempotens, retry, konfliktbevaring og rapportbildeforpliktelse. Dette er nødvendig før omfattende, reelle analyser brukes i felt.

10. **PR/commit 9: Lavere risiko-/UX-arbeid.**

    Tailwind-source-scope, AVI-hjelpetekst, mobiljusteringer og selektive parserforbedringer for problematiske MJPEG-filer. Dette er ikke en erstatning for de feltkritiske punktene over.

11. **Feltakseptanse før reell jobb.**

    Kjør automatiske tester i et skriveklart testmiljø, deretter den manuelle sjekklisten under. Ikke kall løsningen feltklar før avstand, video, PDF og gjeninnlogging er testet samlet.

### E. Tester

#### Eksisterende MÅL-skript som skal brukes

Etter implementasjon, i et miljø der testene får lov til å opprette tempfiler, database og byggartefakter:

- `npm run test:app-server`  
  Kjører `app_server/server.test.mjs` og `app_server/reviewObservations.test.mjs`. Kjør etter SQLite-/sync-/reviewendringer.

- `npm run test:report-snapshot`  
  Kjør etter snapshot- og proveniensendringer.

- `npm run lint`  
  Kjør etter alle frontendendringer.

- `npm run build`  
  Kjør etter Tailwind-/Vite-/frontendendringer, helst i ren arbeidskopi siden den skriver `dist/`.

- `npm run test:model-registry`  
  Kjør hvis model registry eller relaterte kontrakter berøres.

- `npm run test:candidate-evaluation`  
  Kjør hvis kandidat-/treningskontrakter berøres.

- `npm run test:review-import` og `npm run test:review-manifest-builder`  
  Kjør hvis datasett-/reviewmanifestflyten berøres.

- `python -m unittest discover -s server -p "test_*.py"`  
  Kjør etter endringer i `server/main.py`, i korrekt Python-miljø.

- Relevante eksisterende Python-tester inkluderer `server/test_dataset_preparation.py`, `server/test_inference_contract.py`, `server/test_training_candidate_api.py`, `server/test_training_contract.py`, `scripts/test_build_review_queue_manifest.py` og `scripts/test_sort_observations_report.py`.

#### Nye eller utvidede tester

- **Avstandsvalidering:** Ren unit-test for komma/punktum/`m`, null, negativ verdi, ikke-tall og urimelig stor verdi. Test at `1,02` uendret gir `estimat`, mens `0,10` bevarer `1,02` som originalestimat og gir `inspector`.

- **Reviewstate:** Verifiser at klokke, merknad, avstand og grad fra ett kort ikke kommer inn i neste kort.

- **SQLite-migrering:** Start fra en eksisterende database uten nye kolonner. Åpne den, migrér, lagre en ny observasjon med alle tre avstandsfelter, hent på nytt og kontroller at gammel rad er uendret.

- **Synk og rehydrering:** Utvid mønsteret i `app_server/reviewObservations.test.mjs:35-121`: Lagre, hent igjen, simuler eldre lokal cache og bekreft at avstand, estimat og kilde overlever konfliktbevaring og ny innlogging.

- **Snapshot og PDF:** Utvid `src/lib/reportSnapshot.test.mjs` med ny data, gammel data uten proveniens og validering av begge. Test både klientens utkast-PDF og serverens PDF fra snapshot, inkludert `(est.)`, komma og stabil sortering.

- **Konfidens/grad:** Adaptér `server/test_yolo_severity_not_confidence.py`. En 98 % sikker deteksjon skal ha `confidence: 98`, men `grad: null`, `gradeSource: 'not_assessed'` og `status: 'pending'`. Mock MÅLs inference-contract ved behov.

- **Videohardning i nettleser:** Test H.264 uten serverkall, MP4 med `.avi`-navn, 0×0, draw-feil, uteblitt `loadedmetadata`, uteblitt `seeked`, korrekt URL-revoke og kontrollert timeout.

- **Lokalitet/personvern:** Test tillatt localhost, privat IPv4, `.local` og `::1`; test at Render, devtunnel, ngrok, offentlig IP og redirect ikke kan få en POST med videofil.

- **Serveruttrekk:** Adaptér den syntetiske `mp4v`-testen så den beviser MPEG-4 Part 2, feil filendelse, skarpeste kandidat, faktisk valgt tidspunkt, tomt resultat, numerisk `dim` og tempfilopprydding.

- **Durabel reviewkø:** Test bilde-/metadatafeil, retry uten duplikater, konflikt mellom to økter, restart og at fullføring ikke kan gjøre rapportbildet utilgjengelig.

#### KILDENS tester som kan flyttes eller brukes som spesifikasjon

| Kildetest | Anbefalt behandling |
|---|---|
| `scripts/test_video_frame_selection.mjs` | **Adaptér.** Viktigste regresjonstest for AVI/MJPEG, feilmerket MP4, 0×0, lokal allowlist, blokkert tunnel/skytjeneste og lokal fallback. Utvid med ekte watchdog-scenario. |
| `server/test_extract_frames_fmp4.py` | **Adaptér.** Syntetisk MPEG-4 Part 2, `.avi`-filnavn, valgt frame/tid/avstand og tempopprydding. |
| `server/test_yolo_severity_not_confidence.py` | **Adaptér.** Kjernekravet om at confidence aldri blir skadegrad. |
| `scripts/test_review_validation.mjs` | **Flytt som spesifikasjon.** MÅL mangler modulen, men testtilfellene for avstand og per-funn-state skal beholdes. |
| `scripts/test_report_pdf_segments.mjs` | **Adaptér semantikken.** MÅL bruker `createPdfDocument`/snapshot, ikke KILDENS PDF-API. Behold kravene om segment, sortering, `(est.)` og komma. |
| `scripts/test_ai_analysis_frame_integrity.mjs` | **Vurder adaptasjon.** Test feil frame-/klasseformat og at modellen ikke skaper menneskelig skadegrad. |
| `scripts/test_yolo_analysis_identity.mjs` | **Vurder adaptasjon.** Behold stabile analyse-/frame-ID-er dersom den kontrakten fortsatt er ønsket. |
| `scripts/test_backup_review_images.mjs` | **Ikke kopier direkte.** Bruk som scenario for backup, manglende bilder, key-kollisjon og rollback i MÅLs server-/snapshotmodell. |
| `scripts/test_review_image_storage.mjs` | **Ikke kopier direkte.** Bruk scenarioene for retry, konflikt og bildeintegritet i MÅLs review-/app-servertester. |
| `scripts/test_report_context.mjs` | **Ikke kopier direkte.** Flytt relevante segment-/bilde-/rammetidssjekker til snapshot- og PDF-tester. |

#### Manuell sjekkliste med ekte video

1. **H.264 MP4 i nettleseren**

   - Test både **Nytt oppdrag** og senere **Analyser**.
   - Bekreft at rammer trekkes ut uten `/extract-frames`.
   - Bekreft at originalvideoen ikke POSTes til ekstern adresse.
   - Kontroller plausibel `frameTime` og beregnet avstand.

2. **MPEG-4 Part 2 MP4**

   - Test med lokal dekoder på `localhost`, privat LAN-adresse eller annen uttrykkelig godkjent lokal adresse.
   - Uten lokal dekoder: tydelig feil, ingen heng på `0/0`.
   - Med lokal dekoder: vellykket reserve, plausibel valgt ramme, faktisk tidspunkt og klientberegnet avstand.
   - Test både NewJob og Analyze.

3. **MP4-beholder med `.avi`-navn**

   - Test minst én feilnavngitt MP4.
   - Bekreft at den behandles som MP4 og ikke avvises som ødelagt RIFF-AVI.

4. **AVI/MJPEG**

   - Test nettleserparser for dekodbar MJPEG.
   - Test lokal serverreserve når nettleseren ikke kan dekode filen.
   - Sammenlign visuelt flere intervaller og kontroller at den valgte rammen er skarpest etter den avtalte regelen.

5. **Sikkerhet**

   - Konfigurer en kontrollert sky-/tunneladresse og forsøk en video som trenger reserve.
   - Bekreft tydelig avvisning før opplasting; nettverksinspeksjon skal ikke vise POST til `/extract-frames`.
   - Test lokalt tillatte adresser separat.

6. **Avstand fra review til ferdig rapport**

   - Kontroller at hvert reviewkort starter med sitt eget beregnede estimat.
   - La ett funn stå uendret og endre ett til eksempelvis `3,90 m`.
   - Avvis `abc`, tom verdi og negativ verdi.
   - Bekreft at en defekt har eksplisitt menneskevalgt grad.
   - Lukk/gjenåpne appen og synk på nytt; kontroller at avstand, originalestimat og kilde fortsatt finnes.
   - Lagre rapportutkast og bekreft både skjermrapport og utkast-PDF.
   - Godkjenn rapport og kontroller servergenerert PDF fra snapshot.
   - Bekreft norsk desimaltegn, sortering, `(est.)` bare for uendret estimat og riktig bilde/segment.

### F. Risiko

- **Tap av feltdata:** Dersom bare Review/UI oppdateres, vil `avstandEstimert` og `avstandKilde` bli borte i dagens SQLite-mapping og ved neste rehydrering. Mottiltak: schema, migrering, mapping, snapshot og PDF leveres samlet med rundturstest.

- **Regresjon i MÅLs eksisterende arkitektur:** Direkte kopiering av KILDENS `storage.js`, `findingsStore.js`, `Report.jsx` eller `exportPdf.js` kan ødelegge innlogging, SQLite-sync, snapshots og rapportversjoner. Mottiltak: portér atferd og kontrakter, ikke hele filer.

- **Feil faglig autoritet:** Confidence brukt som skadegrad kan gi falsk alvorlighetsgrad i rapporter. Mottiltak: `grad` er alltid menneskelig kontrollert; modellens sikkerhet vises separat.

- **Video/personvern:** Frontend-allowlist alene er ikke en komplett sikkerhetsgrense. En lokalt godkjent URL kan forsøke redirect; en server på LAN kan være åpen uten autentisering; MÅLs nåværende server beskriver selv åpen CORS-/ingen-autentisering-modell. Mottiltak: redirect-nekt, eksplisitt URL-policy, tydelige innstillinger, begrenset serverbinding, bevisst LAN-policy, filstørrelsesgrenser og tempfilopprydding.

- **Ytelse på telefon:** Skarphetsmåling, base64, bildebuffer og mange frames kan gi minnepress, batteribruk og bakgrunnsstans. Mottiltak: avgrenset kandidatvindu, progress, avbrytbarhet, durabel kø og test på faktisk telefon.

- **Byggytelse:** `.gitignore` viser lavere potensiell Tailwind-risiko, men beviser ikke faktisk scan-omfang. Mottiltak: isolert buildtest før `source()`-endring og ikke bruk arbeidsmappens utrackede filer som målestokk.

- **Historisk rådata-/hemmelighetsrisiko:** Den gamle Zapit-nedlasteren må ikke porteres. Eventuell mulig eksponering må håndteres separat med rotasjon/fjerning, ikke blandes inn i feltklar-PR-en.

### G. Beslutninger Casper må ta

1. **Låste filer og eierskap**

   Skal Codex få en eksplisitt, tidsavgrenset rett til å endre de nødvendige filene? Dette omfatter minst `NewJob`, `storage`, `reportSnapshot`, `exportPdf`, `Report`, `app_server/server.mjs`, `app_server/db.mjs`, `app_server/schema.sql`, `server/main.py` og deres tester.

2. **Grenstrategi**

   - **Bygge nå:** Lag en separat, stablet PR mot PR #10 / `2f9291f`, med tydelig ansvar for rebase når #9 merges.
   - **Vente:** Vent på at PR #9 merges og bygg deretter mot samlet `main`.

   For en nært forestående feltjobb er første alternativ praktisk, men det krever at noen eier rebase-/konfliktrisikoen. Uansett: ikke merge KILDE direkte.

3. **Personvernmodell for video**

   Skal original inspeksjonsvideo aldri forlate lokal maskin/LAN? Anbefalingen er ja. Hvis ekstern YOLO-analyse fortsatt skal tillates for allerede uttrukne rammer, bør det være en separat, tydelig innstilling og ikke samme adresse som lokal videodekoder.

4. **Historiske avstander**

   Skal observasjoner uten `avstandKilde` vises som `ukjent` uten `(est.)`? Anbefalingen er ja. Det er tryggere enn å gjette at gammel avstand var estimert.

5. **Skadegradmodell**

   Skal `grad` alltid være obligatorisk menneskevalg for skadeobservasjoner, med unntak for informative koder? Anbefalingen er ja. Eventuelle modellforslag må være separat metadata.

6. **Backup og retention**

   Er eksport/gjenoppretting av jobber, snapshots og rapportbilder et krav før første feltbruk, eller kan det leveres som neste prioriterte sikkerhetsoppgave etter at SQLite-/snapshotflyten er bevist? Bestem også hvor kopien ligger, hvem som har tilgang og hvor lenge den beholdes.

7. **Juni-historikk som droppes**

   Godkjenn at gammel Zapit-nedlasting, genererte YOLO-datasett, gammel tilfeldig datasplitt, heuristiske bokser og gammel deploy-/trenerlogikk ikke porteres. Behold kun funksjonskravene som fortsatt gjelder: kontrollerte datasett, sikker observasjonslagring, videostøtte, menneskelig gradering og rapportsporbarhet.

8. **Skarphetsregel**

   Bestem om et lite kandidatvindu per intervall er riktig avveining mot telefon-/serverytelse. Anbefalingen er et begrenset vindu med dokumentert skarphetsscore og lagring av faktisk valgt tidspunkt.

### H. Ikke verifisert

- Ingen eksisterende test, Python-test, build, lint eller PDF-rendering ble kjørt. Dette var bevisst, fordi oppdraget var bare lesing og disse operasjonene kan skrive database, cache, tempfiler eller `dist/`.

- Ingen ekte video ble åpnet, analysert eller flyttet. `D:\zapit_videoer` ble ikke lest.

- Faktisk MPEG-4 Part 2-støtte, AVI/MJPEG-variantene, OpenCV-distribusjonen, lokal LAN-tilgang og telefonytelse er ikke runtime-verifisert.

- KILDENS feltpakkes påstand om ende-til-ende lokal serverfallback gjelder ikke dokumentert for **Nytt oppdrag**, fordi KILDENS `NewJob.jsx` ikke sender serveradresse til den nye fallbackfunksjonen. Dette må implementeres og testes i MÅL.

- Den faktiske Tailwind-scanstørrelsen, byggtid og mulig heng i MÅLs reelle arbeidsmappe er ikke verifisert fra git-refen.

- Eksisterende SQLite-databaser, gamle snapshots, aktive rapportutkast og lokale jobbcacher er ikke migrert eller prøvd. Planen beskriver hvordan dette må verifiseres før produksjonsbruk.

- Det er ikke bekreftet om dagens lokale YOLO-server er bundet kun til loopback, tilgjengelig på LAN eller eksponert på annen måte. CORS er ikke autentisering og må ikke behandles som en personvernkontroll.