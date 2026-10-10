# Status og neste oppdrag til Claude 4

Vurdert av Codex 06.09.2026 mot lokal checkout i D:/rorinspektor.

## Kort status

- Appen har React-sider for jobb, analyse, vurdering, rapport, datasett og innlogging. Node-serveren har database, operatørgodkjenning, datasettfrysing og modellregister. Dette er et betydelig implementert fundament; en komplett feltprøve er ikke verifisert i denne gjennomgangen.
- Siste lokale commit er `6bb15e04573b742cdb6c23e96ca02a427b386d75`, «Korriger og test TK RE kandidatbyggeren». Forrige oppdrag fra 06.09 er i stor grad utført. Ikke gjenta det ukritisk.
- Gjeldende v2-rapport og maskinrapporter viser 51 positive bokser: 3 TK og 48 RE. Det finnes 180 USER_REVIEW-rader, hvorav 64 krever videokontekst. De 70 USER_REVIEW-radene i reverifiseringen er en annen populasjon.
- 117 kandidatnegative og 837 ubekreftede negativkandidater er IKKE bekreftede normalbilder. Bekreftet negativt antall er 0.
- Lagret fryseportresultat er FAIL for frø 42 og 0/1000 beståtte frø. Ingen ny full datavalidering eller visuell fasitkontroll er utført av Codex i denne statusrunden.
- Minste tallmessige gap ved uendret RE-antall er 17 nye TK-bokser og 20 eksplisitt bekreftede normalbilder. Dette er en nedre grense, ikke en garanti for frysing eller modellkvalitet: inspeksjonsgrupper, duplikater og representasjon i train/val/test må også tilfredsstille porten.
- Baseline er dokumentert med TK 0/6 og er ikke kvalifisert for operasjonell aktivering.
- Rå reviewfiler ligger usporet lokalt. Konsoliderings- og verifikasjonsskriptene er også usporet, selv om committet dokumentasjon refererer til dem. Dokumentasjonen har dessuten en foreldet påstand om at ingen commit er gjort.
- Personvernrapporten beskriver fortsatt adresser i eksportert fritekst. En mappe med «sanitized» i navnet er derfor ikke automatisk klar til deling.

## Liten plan

Kontrollert nå: 13/13 utvalgte Node-tester bestått (appserver, rapport-snapshot, modellregister og review-import); produksjonsbygg bestått; avgrenset ESLint-kjøring på `src`, `app_server`, `scripts` og Vite-/ESLint-konfigurasjon bestått. Full `npm run lint` ble avbrutt etter lang kjøring uten resultat. Python-testene ble ikke kjørt: forventet venv-kjørbar manglet, system-Python manglet pytest, og unittest fant 0 tester. Ingen full nettleser-/feltprøve er utført.

1. Gjør neste menneskelige vurderingsrunde konkret: prioriter sannsynlige TK-funn, lokaliser videokontekst der det er mulig, og lag et lite første utvalg med helbilder til negativkontroll.
2. Casper vurderer klipp/helbilder. Samle flere uavhengige TK-inspeksjoner hvis eksisterende kilder ikke gir tilstrekkelig sikre funn. Bevar uklare funn som uavklarte eller ekskluderte.
3. Etter dokumenterte avgjørelser: bygg en ny kandidat i ny mappe, kontroller proveniens, geometri, duplikater og gruppesplitt, og kjør fryseporten. Ny trening er et senere, separat steg etter bestått port.
4. På appsiden: gjennomfør en egen ende-til-ende-prøve med en representativ video fra jobbopprettelse til operatørgodkjent PDF. Dette tilhører Codex-arbeidsdelingen og skal ikke blandes inn i Claude-oppdraget nedenfor.

## Instruks som kan gis direkte til Claude 4

Du arbeider i rørinspektørprosjektet. Les `CLAUDE.md` først og respekter filene som er låst til Codex. Oppdraget ditt er å klargjøre en liten, sporbar vurderingspakke til Casper som reduserer datagapet for TK/RE. Utfør forberedelsene, ikke bare skriv en ny plan.

### 1. Etabler faktisk utgangspunkt

Les gjeldende v2-verdikt, `reverify_20260905/integrity_report.json`, `tk_re_postcheck_queue_summary_20260905.json`, gjeldende fryseportresultat, `server/dataset_taxonomies.json` og siste Git-status/logg. Dokumentene ligger under `.codex_review/` med mindre annet er angitt.

Kontroller tellingene mot underlaget. Forventningen er 3 TK, 48 RE, 180 USER_REVIEW, 117 kandidatnegative, 837 ubekreftede negativkandidater og 0 bekreftede negative. Skill mellom bokser, bilder og inspeksjonsgrupper. Rapporter avvik; ikke juster data for å passe forventede tall. Ikke gjenta fullført visuell gjennomgang av de samme stillbildene.

### 2. Lag en prioritert lokal vurderingspakke

Bruk eksisterende eksport/verktøy når de passer. Skriv nye resultater til en ny mappe; ikke overskriv reviewkøer, originalkilder eller kandidat-v2.

- Prioriter USER_REVIEW med størst mulig nytte for sikre TK-funn og variasjon mellom inspeksjonsgrupper. Prioritet er et arbeidsforslag, aldri en ny fasitbeslutning.
- Kartlegg de 64 radene med TEMPORAL_CONTEXT_NEEDED mot tilgjengelige videoindekser og lokale originalvideoer. Les metadata/eksisterende koblinger først. Ikke gjett video eller tidsstempel fra et lignende filnavn. Registrer koblingen som verifisert, kandidat eller manglende, med begrunnelse. Lag korte klipp bare der kilde og posisjon kan dokumenteres.
- Klargjør første runde med høyst 20 uavklarte funn og høyst 30 kandidatnegative helbilder, med variasjon mellom inspeksjoner. Oppgi antall som faktisk er tilgjengelig; ikke fyll opp med duplikater. Målet er at Casper skal kunne starte en oversiktlig vurderingsøkt.
- Lag en lokal vurderingstabell med sammensatt identitet `(run, review_id)` der relevant, inspeksjonsgruppe, gjeldende status, kilde-/kontekstreferanse, konkret vurderingsspørsmål og tomme felter for operatøravgjørelse, vurderer, tidspunkt og boks ved behov. Negative vurderes på hele bildet for både TK og RE.
- Dokumenter manglende kilder, inkludert ZAP-0099, uten å omtolke dem til negative. Hold vurderinger for RB/FS utenfor den aktive TK/RE-fasiten.

### 3. Gjør videre databehov målbart

Lever et kort sammendrag av hvor mange ekstra TK-bokser, bekreftede normalbilder og uavhengige grupper som trengs ut fra faktisk beholdning. Vis at minst 17 ekstra TK og 20 normalbilder bare dekker antallskravene ved uendret RE-antall. Ikke lov bestått port før gruppesplitt er kontrollert. Ikke let etter et tilfeldig frø for å skjule svakt datagrunnlag.

### 4. Sporbarhet, personvern og verifikasjon

- Rå kildestier, kundeadresser, lokal pseudonymmapping og fritekst fra gamle reviewrapporter skal forbli lokale. For delbare sammendrag: bruk eksplisitt tillatte felter, pseudonyme ID-er, kategorier og antall. Utelat rå begrunnelsestekst fremfor å stole på flere adresseregexer.
- Rapporter at `training/consolidate_reverify_121.py` og `training/verify_candidate_v2.py` er usporet dersom det fortsatt gjelder. Foreslå et avgrenset kode-/dokumentasjonssett som kan versjoneres senere. Ikke stage rådata.
- Finn en fungerende Python-runtime og testkjører. Den forventede Windows-kjørbaren i `.venv-yolo/Scripts/python.exe` var ikke tilgjengelig i Codex-kontrollen, og system-Python manglet pytest. `unittest discover` oppdaget 0 tester; det teller ikke som bestått testkjøring.
- Hvis du endrer kode, kjør relevante pytest-tester med korrekt runtime. Test spesielt at vurderingspakken ikke endrer fasitstatus, at identiteter bevares, og at delbare eksportfiler ikke inneholder lokale originalreferanser eller rå fritekst. Rapporter manglende avhengigheter konkret.

### Rammer og ferdigkriterium

Ingen trening, modellaktivering, databaseimport, push, automatisk commit, destruktiv Git-operasjon eller endring av originalbilder/-videoer. Ingen endring av Codex-låste appfiler. Ingen automatisk bekreftelse av negative eller tvetydige TK/RE-funn. Bevar eksisterende lokale endringer.

Ferdig betyr: en lokal, gjenopptakbar første vurderingspakke, en full oversikt over koblingsstatus for de 64 konteksttilfellene og en kort liste over nøyaktig hva Casper må avgjøre eller skaffe. Manglende video skal ikke blokkere resten av forberedelsene. Rapporter endrede filer, kjørte tester/resultater, faktiske tellinger for TK/RE/RB/FS/negative/ekskluderte/uavklarte med kilde og tellenivå, antakelser og gjenværende behov for brukeravgjørelser. Ikke oppgi ukjent antall som null.
