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

Hvis en nødvendig endring berører en låst fil, dokumenter forslaget i en ny fil under `.codex_review/` i stedet for å endre den låste filen.

## Leveranseformat fra Codex

Oppgi alltid:

1. endrede filer;
2. tester og resultater;
3. antall TK, RE, RB, FS, negative, ekskluderte og uavklarte;
4. alle antakelser og bilder som trenger brukeravgjørelse;
5. commit-ID dersom arbeidet ligger i egen branch/worktree.

Ikke bruk destruktive Git-kommandoer og ikke overskriv eksisterende, urelaterte endringer i det skitne arbeidstreet.

## Arbeidsmoduler

Modulene under gjelder både Claude og Codex. De beskriver hvordan arbeidet gjøres og kontrolleres, og endrer ikke datareglene eller listen over låste filer over. Ved konflikt gjelder reglene over, og deretter det brukeren skriver i den aktuelle oppgaven.

### 1. Prosjektregler

- Les `AGENTS.md` (Codex) eller `CLAUDE.md` (Claude) før arbeidet starter. De to filene skal ha samme dataregler og samme liste over låste filer.
- Sjekk alle filer du vil endre mot listen over låste filer. Berører en nødvendig endring en låst fil, skriv forslaget i en ny fil under `.codex_review/` i stedet.
- Arbeidsdeling: Claude tar datasett, vurderingskøer, annoteringsregler, taksonomi, splitt og analyse-/treningsskripter som ikke starter slutt-trening. Codex tar Node.js-app, database, rapportflyt, PDF, operatørgodkjenning og ende-til-ende-tester.
- Git: eksplisitt `git add <fil>`, aldri `git add .` eller `git add -A`. Ingen `reset --hard`, `clean`, `rebase`, `filter-branch` eller `checkout --` på sporede endringer. Ikke overskriv urelaterte endringer i et skittent arbeidstre.
- Ingen trening, modellaktivering eller databaseimport uten at brukeren uttrykkelig har bedt om det i oppgaven.

### 2. Datakvalitet

- **OCR og rapportkobling.** `parse_reports.py` parer funn med bilder etter rekkefølge, og den rekkefølgen er målt til å være feil (se `training/reparer_kobling.py`). Et funn regnes bare som korrekt koblet til et bilde når meterstanden fra DVR-overlegget (OCR) stemmer med `posisjon_m` i rapporten. Rapporter alltid antall funn med og uten matchende meterstand.
- **Video- og rapportstier.** `match_videos.py` og `training/update_rorrapport_video_paths.py` brukes til kobling mellom rapport og video. Endre aldri originalbilder eller -videoer.
- **Etikettkontroll.** Validér vurderingsbatcher med `training/validate_review_batches.py` før de brukes. Tillatte beslutninger er `KEEP`, `ADJUST`, `RECLASSIFY`, `EXCLUDE`, `NO_FINDING` og `USER_REVIEW`. Identiteten er det sammensatte paret `(run, review_id)`; `review_id` alene er ikke unik.
- Revider YOLO-prosjekter med `training/audit_yolo_annotation_project.py` og VLM-datasett med `training/audit_dataset.py --strict` før bygging.
- Uklart bilde er `EXCLUDE`. Umerket, ventende eller uklart bilde er aldri negativt. Bare bilder operatøren uttrykkelig har godkjent som `NEGATIVE` er harde negativer.
- Personvern: Zapit-filnavn og overlegg kan inneholde kundeadresser. Kjør `training/sanitize_for_delivery.py` på alt som skal leveres eller committes, og grep etter adresser etterpå. Mappinger lagres som `*.local` og committes aldri.

### 3. Lekkasjekontroll

- **SHA-256.** Eksakte duplikater finnes med SHA-256 over filinnholdet (`training/audit_cross_source_duplicates.py`, som bare skriver manifest og aldri sletter). `yolo_trainer/dataset.py` nekter å bygge datasett når samme bilde-hash finnes i mer enn én video.
- **VideoID.** I `yolo_trainer` er `video_id` gruppen for splitt. Frames fra samme video skal aldri havne i forskjellige splitter.
- **Inspeksjonsgrupper.** Splitt skjer per inspeksjonsgruppe, aldri per bilde. Serverens regel er `bucket = sha256(f"{seed}:{group}") % 100`, med `< 70` train, `< 85` val og resten test (se `training/simulate_freeze_gate.py`). `yolo_trainer` bruker en annen regel: `video_id`-grupper stokkes med seed og deles etter brøk (`yolo_trainer/dataset.py`), så samme seed gir ikke samme splitt der som i appserveren. `prepare_dataset.py` holder hele inspeksjoner samlet i valideringssettet.
- Når splitten endres, kjør `training/check_val_contamination.py` før en gammel modell sammenlignes mot det nye valideringssettet.
- Rapporter alltid antall duplikater, antall grupper per splitt og om noen gruppe eller hash krysser splittgrensen.

### 4. Testing

Akseptansekrav før noe leveres:

- Testene som berøres av endringen skal være grønne, eller avviket skal være kjent fra `main` og rapportert som eksisterende feil.
- Ny oppførsel og rettede feil skal ha en regresjonstest.
- Fryseporten (`server/dataset_taxonomies.json`) må bestås før slutt-trening: minst 20 bokser per klasse, maksimalt 3:1 klasseubalanse, minst 20 eksplisitt bekreftede normalbilder, og alle klasser samt normalbilder representert i train, val og test.
- En modell kan bare aktiveres etter kravene i `README.md` (subtype-rapport, visuell missrapport, frosset terskel og operatørgodkjenning).

Testkommandoer, kjørt fra repoets rot:

```powershell
python -m pytest training/tests -q -p no:cacheprovider
python -m pytest server -q -p no:cacheprovider
npm run test:trainer
npm run test:candidate-evaluation
npm run test:review-manifest-builder
npm run test:report-snapshot
npm run test:model-registry
npm run test:app-server
npm run test:review-import
npm run lint
npm run build
```

ML-002/ML-004 kjøres fra `experiments/ml002_transfer_learning` med `python -m unittest discover -s tests`, fordi pytest feiler på `_bootstrap`-importen. Disse testene trenger lokal PyTorch, NumPy og Pillow.

Kjente feil på `main` per 2026-12-17: `npm run test:review-import` har 1 av 2 tester som feiler, og `npm run lint` feiler på ubrukt variabel i `app_server/server.test.mjs:1280`. Begge filene er låst for Claude.

### 5. Lokal kjøring

- Brukerens maskin er Windows med PowerShell. Oppgi alltid terminal, mappe og Python-miljø sammen med kommandoen.
- Repoet ligger lokalt i `D:\rorinspektor`. Tunge genererte filer (venv, data, checkpoints) ligger i `C:\rorinspektor-training\` (se `SETUP.md`).
- Bruk Windows-stier og PowerShell-linjeskift med backtick (`` ` ``), ikke `\`. Kommandoer i `README.md`, `yolo_trainer/README.md` og `experiments/ml002_transfer_learning/README.md` er de dokumenterte formene; ikke finn på nye stier, venv-navn eller flagg.
- Eksempler som er dokumentert i repoet:

```powershell
# Appserver (fra repoets rot)
npm run app-server

# YOLO-trener: oppsett og start (fra repoets rot)
powershell -ExecutionPolicy Bypass -File yolo_trainer\setup.ps1
npm run trainer

# Datasett og port uten trening
python -m yolo_trainer.cli build --project zapit-batch-1 --seed 42
python -m yolo_trainer.cli gate --dataset <dataset-id>
```

- `python -m yolo_trainer.cli train` starter trening og kjøres bare når brukeren har bedt om det og porten er bestått.

### 6. Modellvurdering

- Den offisielle terskelen velges bare på valideringsprediksjoner og fryses før testsettet lastes (`server/candidate_evaluation.py`, IoU 0,5).
- Operasjonell FP evalueres som TK ∪ RE, men rapporten skal alltid vise TK- og RE-recall og TK/RE-forveksling hver for seg (`training/evaluate_fp_internal_subtypes.py`).
- Sammenlign nye kandidater mot den dokumenterte baselinen `yolo26n_tk_re_internal_v3_640_e80_20260819` (terskel `0.1578405499458313`, TK 0/6). Baselinen er ikke kvalifisert for aktivering.
- Sammenligning er bare gyldig på samme frosne testsett, samme taksonomiversjon og samme splitt. Er splitten endret, kjør lekkasjekontrollen i modul 3 først.
- Hvert miss kategoriseres som `no_response`, `low_confidence`, `localization_error`, `wrong_structure`, `evaluator_error` eller `ground_truth_problem`. Lavterskelresultat kan forklare et miss, men aldri endre den offisielle terskelen.
- Rapporter modellversjon, SHA-256 for vektene, datasett-ID, taksonomi, terskel og per-klasse-tall.

### 7. Arbeidsoverføring mellom Claude og Codex

- Overføringer skrives som en ny fil i `.codex_review/` med navnet `<TYPE>_<emne>_<ÅÅÅÅMMDD>.md`. Typer i bruk: `OPPDRAG_`, `FORSLAG_TIL_CODEX_`, `SPORSMAL_TIL_CODEX_`, `SVAR_FRA_CODEX_`, `SVAR_TIL_CLAUDE_` og `STATUS_CLAUDE_`.
- En overføring inneholder: mål, filer som skal endres (og om noen er låst), hva som er verifisert og hva som er antakelser, akseptansekrav med testkommandoer, og hva som ikke skal gjøres.
- Én oppgave per fil. Mottakeren svarer i en ny fil og endrer ikke avsenderens fil.

### 8. Statusrapport

Avslutt hver arbeidsøkt med en statusrapport med disse delene:

- **Ferdig:** hva som er gjort, med endrede filer og commit-ID.
- **Pågår:** hva som er påbegynt og hvor det står.
- **Blokkert:** hva som stopper arbeidet, og hvem som må avgjøre det.
- **Neste steg:** anbefalt neste oppgave.

Ta i tillegg med leveranseformatet over: tester og resultater, antall TK, RE, RB, FS, negative, ekskluderte og uavklarte, og antakelser og bilder som trenger brukeravgjørelse.
