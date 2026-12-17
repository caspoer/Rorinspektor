# ML-009.2 – Codex-integrasjon (utkast)

Egen gren fra PR #16. Unntaket i AGENTS.md dekker manifestimport, database,
vurderingskø og splitt. Casper godkjente separat kun videreføring av
videofeltene i server/main.py, storage.js og yolo.js. Ingen trening/merging.

## Gjort

- CSV -> JSON -> autentisert review-API -> review_queue_items -> dataset_items ->
  frossent manifest -> frontendeksport -> YOLO/FastAPI -> Python-splitt:
  videoId, videoSha256, linkstatus, årsak, rapportgruppe og bekreftelse
  (årsaken/rapportgruppen er sporbarhet, ikke gruppeidentitet).
- Godkjenning av rapportposter krever begge ID-er og avklart koblingsstatus.
  Eldre rapportkøer med `ukjent`, `mangler` eller ufullstendig mapping kan
  importeres som PENDING/EXCLUDE, men stoppes ved godkjenning, promotering
  og frysing. Bygg køen på nytt med mapping for å kunne godkjenne dem. Tvetydige
  rader kan ikke få positiv/negativ fasit ved import; i ReviewQueue må
  operatøren eksplisitt bekrefte riktig strekk. API og promotering håndhever
  dette også. EXCLUDE er fortsatt mulig uten bekreftelse.
- Node-fryseport og Python bruker transitive komponenter av grupper som
  deler VideoID eller SHA-256, med minste originale gruppenavn som kanonisk
  splittgruppe. Motstridende ID/SHA-par gir feil. Identiske bilder i ulike
  opprinnelige grupper avvises fortsatt. Ingen nye klasser eller endret seed.
- Begge porter sjekker endelige splitter før skriving/frysing. Manifestet
  har gruppealiaser og telling imagesWithIdentity/imagesWithoutIdentity.
  Python split_manifest.csv inkluderer originalgruppe, kanonisk gruppe,
  video_id og video_sha256. Gamle rader uten identitet beholdes som ukjente
  (ikke negativ etikett); de kan ikke garantere fravær av videolekkasje.
  Kildelekkasje med inspeksjonskode og mapping krever fortsatt lokal port.
- Ny lokal markering av de 15 gamle kandidatene: krever eksakt gammel
  kø-ID, CSV-fingeravtrykk og 15 review-ID-er MED korrekt bildefingeravtrykk.
  Ingen sletting, ingen automatisk identifisering etter navn eller dato.
  Markeringen blokkerer ny vurdering/promotering og fryse-/treningseksport.
  Tidligere frossen versjon med ugyldiggjorte splittbilder må erstattes med
  en ny kontrollert versjon; gamle auditdata bevares.
- Gammel importtest ble korrigert til createFirstAdmin + innlogging
  (bootstrap-endepunktet var fjernet med vilje; ikke gjeninnført).

## Lokalt på PC før noen reell frysing

1. Følg ML009_2_LOKAL_VALIDERING_20261217.md. Kjør mot ekte rapporter/videoer,
   full stikkprøve før OCR og alle OCR-godkjente, evaluer og behold porter.
2. Avklar gammel kø og eventuelle importerte datasettrader. Ta databasebackup,
   stopp appserveren etter at additiv migrasjon er kjørt via normal oppstart.
   Kjør først lesekontroll (erstatt plassholdere med faktisk lokal informasjon):
   node scripts/invalidate_ml009_candidates.mjs "<db>" "<kø-ID>" "<gammelt manifest.json>"
   Ikke bruk --commit før Casper har bekreftet at manifestet er akkurat de
   15 feilaktige kandidatene. Med --commit markeres de og tilknyttede
   promoterte rader atomisk. Hvis kandidater aldri ble importert, hold de
   lokale gamle filene utenfor nye importer. Ingen antakelse om faktiske ID-er.
3. Bruk serverens reelle splitmanifest som kilde til lokal kildelekkasje.py,
   sammen med øvrige kilder og lokal koblingstabell. Ved konflikt: ikke tren;
   avklar kildegruppe og splitt med Casper, ikke bytt seed for å skjule feil.
4. Kontroller manglende videoidentiteter. VideoID alene kan knyttes til SHA
   når et gyldig par finnes; uten mapping er identiteten ufullstendig.
   Ikke påstå at eldre kilder er lekkasjefrie bare fordi kjente SHA-er er det.
5. Strekknavn må kontrolleres på PC. PR #17 ryddet sporede filer i PR #16,
   men historisk personvern krever separat vurdering. Ingen historikkrensing.

## Kontroll

Syntetisk: 11 Python datasettester, 5 manifestbygger-tester, 3 Node identity/
invalideringstester, 6 API/import/review-tester, 2 målrettede tidligere DB/
bootstrap-tester (27). Node API-tester i dette avgrensede miljøet brukte en
lokal test-hook som avviser alle PDF-kall; npm PDF-avhengighetene manglet.
Ingen PDF-kall ble gjort i disse testene. Fullt npm-bygg/full regresjonspakke,
ekte Windows-data, faktiske 15 kandidater og GPU/trening er ikke kjørt.

## Regresjonsrettelse etter Windows-kjøring

Caspers fullkjøring: 230 bestått, 2 feil, 2 subtester bestått.
Begge feilene gjaldt eldre køer som eksplisitt leverer `ukjent`.
Manifestbygger og API bevarer nå slike uavklarte rader uten å gi dem
treningsstatus. Import tillater kun PENDING/EXCLUDE; server, UI og Python
avviser godkjenning/frysing av uavklarte rapportposter, også med manuelt
bekreftelsesflagg. SHA-kontroll og sperren for tvetydige koblinger består.
Lokalt 18 Python unittest-tester og 7 målrettede Node-tester bestått
(samme lokale PDF-hook). Full training/tests må kjøres igjen på Windows:
pytest/OpenCV er ikke installert i dette miljøet.
