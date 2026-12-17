# Personvern: adresser og brukerstier i sporede filer – gjort og gjenstående (17.12.2026)

Fra: Claude. Til: Casper og Codex. Oppfølging av akseptansekravet i ML-009.2
(«ingen kundeopplysninger i GitHub»). Bygger på `PERSONVERN_FUNN_20260821.md`,
`REPO_PRIVAT_OG_HISTORIKK_PLAN_20260820.md` og `HISTORIKKRENSKING_PLAN_20261116.md`.

Dette dokumentet gjengir ingen adresse og ingen Windows-brukernavn. Om adressene
tilhører ekte kunder er **ikke kontrollert**. De behandles som om de gjør det.

## 1. Hva som er gjort i denne endringen

Kode, tester og dokumentasjon er renset. Datafiler, låste filer og historikk er
**ikke** endret (se punkt 2–4).

**Tester.** Adressene er byttet mot tydelig oppdiktede navn. Egenskapene testene
måler er beholdt:

| Test | Erstatning | Egenskap som er bevart |
|---|---|---|
| `test_adressegruppe.py` | `Testmanns gate 12A` / `12` / `12B`, `testmanns  gate 12a` | flerordsnavn, bokstavsuffiks, `(1)`/`(3)`, små bokstaver og dobbelt mellomrom |
| | `Testsjåveien 9` / `Testsjaveien 9` | `å` foldes til `a` |
| | `Prøvedalen 2` / `Prvedalen 2` | `ø` faller bort ved ASCII-folding |
| | `Eksempelveien 115` / `11` | det ene nummeret er prefiks av det andre |
| | `Testvegen 6` / `60`, `Fiktivveien 7` / `17` | nummer som delstreng i begge retninger |
| | `TESTADRESSER` i testen | testadressene finnes ikke blant duplikatparene, som før |
| `test_match_videos_segmenter.py`, `test_frame_align.py` | `Prøveveien 70`, `Prøveveien_70`, `… (2).mp4` | `ø` i filsti, mellomrom, `(2)`-suffiks, delstrengforhold |
| `test_frame_align.py` | `Testbåtåsen_12`, `Testøya_19a`, `Ærtestveien_3` | `å` (to ganger), `ø` med bokstavsuffiks, stor `Æ` først |
| `test_build_report_tk_candidates.py` | `Demoøyveien 12, Prøveby`, `Eksempels gate 3` | `ø` midt i ordet, komma og stedsnavn, `(2)`-suffiks, A sorteres før B (gruppe-ID-ene avhenger av rekkefølgen) |
| `test_ml009_stikkprove.py` | `Demoøyveien {n}` | samme lekkasjesjekk som før |

**Kode som brukte adressene som data.** Her ville et oppdiktet navn ha endret
oppførselen. Adressene er derfor flyttet ut av koden, ikke byttet:

| Fil | Før | Nå |
|---|---|---|
| `training/prepare_dataset_v3.py` | tre testadresser hardkodet som standard for `--test-addresses` | standard leses fra miljøvariabelen `RORINSPEKTOR_TESTADRESSER` (kommaseparert). Mangler begge, stopper skriptet med feilmelding før noe skrives. **Samme tre adresser gir samme splitt.** |
| `demo_full_report.py`, `training/demo_full_report.py` | adressen hardkodet | adressen gis som argument: `python demo_full_report.py "<adresse>"` |
| `training/test_taskb_only.py` | fire adresser hardkodet | adressene gis som argumenter |
| `training/kjor_trening.bat` | – | kommentar om miljøvariabelen |
| `training/kjor_taskb.bat` | – | utskriften viser at adresser må oppgis |

**Brukerstier.** `C:\Users\<navn>\...` er byttet:

- i kommandoeksempler og dokumentasjon: `%USERPROFILE%\...`;
- i loggede resultater og planer: `C:\Users\<bruker>\...` eller `/mnt/c/Users/<bruker>/...`;
- i standardverdier i kode: `Path.home() / ...`. Det gir samme sti på maskinen
  der standarden ble skrevet (`prepare_dataset.py`, `training/prepare_dataset_v3.py`,
  `training/update_rorrapport_video_paths.py`);
- `draw_check.py` finner nå `.codex_review` ut fra sin egen plassering.

**Før en eventuell historikkrensing:** de gamle testadressene, demoadressene og
Task B-adressene finnes bare i historikken (f.eks. `git show 8053dbe:training/prepare_dataset_v3.py`).
Noter dem lokalt, utenfor repoet, før historikken renses. Ellers kan den frosne
testsplitten ikke gjenskapes.

**Ikke endret, med vilje:**

- `training/tests/test_video_identity*.py`: navnene der ble lagt til i ML-009.2
  (`8053dbe`) som testverdier. Brukeren har opplyst at ML-009.2 ikke la til nye
  adresser, så de er beholdt. `C:\Users\test\...` er en oppdiktet bruker.
- `src/pages/NewJob.jsx`: plassholderen har postnummer `0000` og stedsnavnet
  `By`, altså en mal. Låst fil uansett.
- `tmp/pdfs/Rapport234_2018_...pdf`: publisert fagrapport (PDF-metadata: laget
  2018 i InDesign). Teksten har ett adressetreff. Hvem adressen tilhører, er
  ikke kontrollert.
- `demo_full_report.py` (begge kopier): `STIL_EKSEMPEL` er et ekte utdrag av
  rapporttekst. Det har ingen adresse eller navn, bare en lokal stedsbeskrivelse.
  Se beslutning 5.

## 2. Låste filer – forslag til Codex

Bare én låst fil har en adresse som ser ut til å komme fra ekte data. Samme navn
finnes som videofilnavn i `.codex_review/video_intake_20260820/video_manifest.csv`.

`src/pages/Dataset.jsx`, linje 908. Bytt adressen i plassholderteksten med et
oppdiktet eksempel i samme form (gatenavn, understrek, nummer og bokstav):

```jsx
              placeholder="F.eks. AM0113 eller Testveien_1A"
```

Ingen logikk påvirkes. Ingen test leser plassholderen (`git grep` 17.12.2026).

## 3. Datafiler med adresser som fortsatt er sporet

40 sporede CSV/JSON-filer under `.codex_review/` inneholder adresser i filnavn,
stier eller adressefelt. De er generert data. Å bytte adressene ville ødelagt
koblingen til bildene, så de er ikke endret. Ingen av dem har brukerstier.

Telling: unike treff på norske gateadressemønstre (`…veien|…gata|… gate|…` +
husnummer), minus oppdiktede navn. Tallene er omtrentlige.

| Fil | Unike adresser | Linjer med treff | Lagt til i |
|---|---:|---:|---|
| `.codex_review/f_drive_video_index_20260906.json` | 738 | 1088 | `beac805` |
| `.codex_review/zapit_bilder_audit_20260820/audit_summary.json` | 71 | 362 | `d09223e` |
| `.codex_review/zapit_bilder_audit_unicode_20260820/audit_summary.json` | 71 | 303 | `d09223e` |
| `.codex_review/zapit_bilder_audit_unicode_20260820/audit_images.csv` | 53 | 180 | `d09223e` |
| `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` | 52 | 95 | `d09223e` |
| `.codex_review/zapit_tk_re_review_queue_20260820/zapit_tk_re_review_queue.csv` | 52 | 95 | `d09223e` |
| `.codex_review/zapit_tk_re_import_manifest_regenerated_20260820.json` | 52 | 95 | `40580f2` |
| `.codex_review/zapit_tk_re_import_manifest_20260820.json` | 52 | 95 | `d09223e` |
| `.codex_review/casper_review_package_20260906/video_link_status.csv` | 46 | 42 | `beac805` |
| `.codex_review/zapit_bilder_audit_unicode_20260820/duplicate_clusters.json` | 42 | 468 | `d09223e` |
| `.codex_review/zapit_bilder_audit_20260820/audit_images.csv` | 36 | 121 | `d09223e` |
| `.codex_review/zapit_bilder_audit_20260820/duplicate_clusters.json` | 28 | 300 | `d09223e` |
| `.codex_review/zapit_bilder_audit_unicode_20260820/audit_box_flags.csv` | 13 | 17 | `d09223e` |
| `.codex_review/tk_re_postcheck_user_review_20260905.csv` | 13 | 12 | `beac805` |
| `.codex_review/validation_20260905/_all_rows_composite.json` | 9 | 1 | `beac805` |
| `.codex_review/zapit_bilder_audit_20260820/audit_box_flags.csv` | 9 | 12 | `d09223e` |
| `.codex_review/re_full_review_20260904/re_boxes_with_neighbors.csv` | 8 | 6 | `beac805` |
| `.codex_review/re_full_review_20260904/re_boxes.csv` | 8 | 6 | `beac805` |
| `.codex_review/tk_re_full_review_user_decisions_20260905.csv` | 8 | 10 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/_all_rows.json` | 7 | 1 | `beac805` |
| `.codex_review/tk_user_review_priority_20261113.csv` | 5 | 6 | `71b9671` |
| `.codex_review/sanitized_delivery_20260905/tk_re_postcheck_user_review_20260905.csv` | 4 | 5 | `beac805` |
| `.codex_review/re_full_review_20260904/results_v2/_all_rows.json` | 4 | 1 | `beac805` |
| `.codex_review/tk_full_review_20260903/tk_boxes_with_neighbors.csv` | 3 | 2 | `beac805` |
| `.codex_review/tk_full_review_20260903/tk_boxes.csv` | 3 | 2 | `beac805` |
| `.codex_review/re_full_review_20260904/results_v2/batch_08.json` | 2 | 2 | `beac805` |
| `.codex_review/video_intake_20260820/video_manifest.csv` | 1 | 73 | `d09223e` |
| `.codex_review/video_diagnostic_v3_20260820/frame_diagnostic_summary.csv` | 1 | 73 | `d09223e` |
| `.codex_review/zapit_bilder_audit_unicode_20260820/duplicate_review_decisions.csv` | 1 | 3 | `d09223e` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_17.json` | 1 | 2 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_13.json` | 1 | 2 | `beac805` |
| `.codex_review/video_intake_20260820/intake_summary.json` | 1 | 1 | `d09223e` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_15.json` | 1 | 1 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_06.json` | 1 | 1 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_05.json` | 1 | 1 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_04.json` | 1 | 1 | `beac805` |
| `.codex_review/tk_full_review_20260903/results_v2/batch_03.json` | 1 | 1 | `beac805` |
| `.codex_review/re_full_review_20260904/results_v2/zap_0099_missing_source.json` | 1 | 1 | `beac805` |
| `.codex_review/re_full_review_20260904/results_v2/batch_01.json` | 1 | 1 | `beac805` |
| `.codex_review/casper_review_package_20260906/priority_tk_batch.csv` | 1 | 1 | `beac805` |

**Avhengigheter (sjekket med `git grep` 17.12.2026).** Ingen test leser disse
filene. Testene lager egne syntetiske filer. Disse skriptene har standardstier
eller oppslag mot dem: `training/build_zapit_review_queue.py`,
`training/render_proposed_boxes.py`, `training/render_zapit_review_packets.py`,
`training/full_precision_bbox.py`, `training/build_casper_review_package_20260906.py`,
`training/build_report_tk_candidates.py`, `training/validate_review_batches.py`,
`training/build_reviewed_candidate.py`, `training/build_reviewed_candidate_v2.py`,
`training/verify_candidate_v2.py`, `training/render_tk_full_review.py`.
`zapit_tk_re_review_queue.csv` er grunnlaget for vurderingskøen i Codex sin app.

**Konsekvens av `git rm --cached`:** filene blir liggende på maskinen som gjør
commit-en. På alle andre kloner **slettes de fra disken** ved neste pull. De må
derfor kopieres ut først, og Codex må være med på det.

## 4. Historikken

Ingenting er skrevet om. Tabellen viser commits som **la til** linjer med
adresselignende strenger eller `C:\Users\<navn>`-stier. Den dekker alle 54
grener og taggen `pre-samling-2026-12` slik de var på `origin` 17.12.2026, til
sammen 166 commits. Tallene er antall linjer (adresser / brukerstier).
Commit-meldingene selv inneholder ingen adresser.

Metode: `git log --all -p -U0 --diff-filter=AM` gjennom et regex-filter med
samme mønstre som over. Oppdiktede navn er filtrert bort. Bare antall er lagret.

| Commit | Dato | Filer (adresselinjer / brukerstier lagt til) | Finnes i |
|---|---|---|---|
| `d57f8ca7` | 2026-05-27 | `dist/assets/index-UNjV-emp.js` (1/0)<br>`src/pages/NewJob.jsx` (1/0) | 4 eldre grener¹ |
| `3e725f95` | 2026-05-27 | `dist/assets/index-B4FijmE5.js` (1/0)<br>`src/pages/NewJob.jsx` (1/0) | 4 eldre grener¹ |
| `87bcb4dc` | 2026-05-27 | `dist/assets/index-Ch9Ijq8P.js` (1/0) | 4 eldre grener¹ |
| `f9dfd38d` | 2026-05-27 | `src/pages/NewJob.jsx` (1/0) | 4 eldre grener¹ |
| `d7c3613b` | 2026-05-28 | `src/pages/NewJob.jsx` (1/0) | 4 eldre grener¹ |
| `3d9c1b16` | 2026-05-28 | `dist/assets/NewJob-BqXHGf1p.js` (1/0) | 4 eldre grener¹ |
| `d947a294` | 2026-05-28 | `dist/assets/NewJob-DGCFCvSF.js` (1/0) | 4 eldre grener¹ |
| `f8a8460a` | 2026-05-28 | `dist/assets/index-CoKton5W.js` (1/0)<br>`src/pages/NewJob.jsx` (1/0) | 4 eldre grener¹ |
| `b887b049` | 2026-06-06 | `src/pages/NewJob.jsx` (1/0) | default + 50 andre refs |
| `907b56aa` | 2026-08-16 | `training/test_taskb_only.py` (4/0) | default + 50 andre refs |
| `c315eac8` | 2026-08-16 | `data/rorrapport_video/` 3 filer (9344/2747)<br>`src/pages/NewJob.jsx` (1/0)<br>`training/` 4 filer (4/3) | default + 50 andre refs |
| `63b3ed64` | 2026-08-16 | `demo_full_report.py` (3/0)<br>`match_videos.py` (1/1)<br>`parse_reports.py` (0/1)<br>`prepare_dataset.py` (0/1)<br>`src/pages/NewJob.jsx` (1/0) | default + 51 andre refs |
| `ba8f7a01` | 2026-08-18 | `training/` 5 filer (14/4)<br>`training/tests/` 2 filer (35/0) | default + 50 andre refs |
| `781df98e` | 2026-08-20 | `.codex_review/ZAPIT_MANIFEST_ISOLATED_ACCEPTANCE_20260820.md` (0/1) | default + 50 andre refs |
| `40580f29` | 2026-08-20 | `.codex_review/zapit_tk_re_import_manifest_regenerated_20260820.json` (162/0) | default + 50 andre refs |
| `528cd9e6` | 2026-08-20 | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` (27/0) | default + 50 andre refs |
| `d09223ef` | 2026-08-20 | `.codex_review/` 15 datafiler (4240/0)<br>`src/pages/Dataset.jsx` (1/0) | default + 50 andre refs |
| `e273f934` | 2026-08-21 | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` (219/0) | default + 50 andre refs |
| `1707c3b8` | 2026-08-21 | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` (15/0) | default + 50 andre refs |
| `b8fb42ac` | 2026-08-21 | `.codex_review/REPO_PRIVAT_OG_HISTORIKK_PLAN_20260820.md` (0/1) | default + 50 andre refs |
| `957ebdc9` | 2026-08-21 | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` (126/0) | default + 50 andre refs |
| `f081781b` | 2026-08-21 | `.codex_review/ZAPIT_MANIFEST_ISOLATED_ACCEPTANCE_20260820.md` (0/1) | default + 50 andre refs |
| `beac8056` | 2026-10-10 | `.codex_review/` 23 filer (2147/0), bl.a. `FASIT_REVIEW_PROGRESS.md` | default + 50 andre refs |
| `71b96714` | 2026-11-13 | `data/rorrapport_video/` 4 filer (6616/2141)<br>`training/pin_rorrapport_video_list.txt`, `training/update_rorrapport_video_paths.py` (1055/770)<br>`.codex_review/` 4 filer (490/4)<br>`.github/instructions/Instruks for ai.instructions.md` (0/1)<br>`Untitled-1.txt` (0/1) | 9 refs, inkl. PR #16-grenen |
| `df622ad4` | 2026-11-13 | `.codex_review/casper_review_package_20260906/bbox_check_20260913/draw_check.py` (0/1) | default + 50 andre refs |
| `96be7bcd` | 2026-11-16 | `.codex_review/HISTORIKKRENSKING_PLAN_20261116.md` (0/2) | 9 refs, inkl. PR #16-grenen |
| `740e5505` | 2026-12-01 | `KJOR_VURDERINGSAPP.bat` (0/1)<br>`training/REVIEW_APP.md` (0/1) | `feature/review-app-vurdering` |
| `3fa1db42` | 2026-12-15 | `training/tests/test_build_report_tk_candidates.py` (2/0) | `claude/kind-allen-mhgaw9`, `claude/project-thread-1872cc`, `claude/project-thread-renimk` |
| `00730e95` | 2026-12-15 | `.codex_review/port_feltklar_20261215/FORSLAG_SIKKERHET_YOLO_SERVER.md` (0/1)<br>`.codex_review/port_feltklar_20261215/STEG2B_BRIEF.md` (0/2) | `claude/feltklar-port` |
| `31961475` | 2026-12-15 | `.codex_review/port_feltklar_20261215/BRIEF.md` (0/1) | `claude/feltklar-port` |
| `d0136721` | 2026-12-17 | `training/tests/test_match_videos_segmenter.py` (2/0) | `claude/kind-allen-mhgaw9`, `claude/project-thread-1872cc` |
| `4fb23286` | 2026-12-17 | `training/tests/test_match_videos_segmenter.py` (6/0) | `claude/kind-allen-mhgaw9`, `claude/project-thread-1872cc` |
| `ca231d5f` | 2026-12-17 | `training/tests/test_match_videos_segmenter.py` (10/0) | `claude/kind-allen-mhgaw9`, `claude/project-thread-1872cc` |

¹ `claude/clever-thompson-jP47k`, `claude/elegant-brown-cute7`,
`claude/feltklar-gjennomgang-avstand`, `ml004-asl-dinov2`. Alle treff i disse
åtte commit-ene er plassholderteksten i `NewJob.jsx` og de bygde
`dist/assets`-filene, altså malen med postnummer `0000`.

**Grentupper som fortsatt har treff i dag** (17.12.2026, før denne endringen er
merget). Denne endringen renser bare grenen den merges inn i.

- `data/rorrapport_video/dataset_manifest.csv` og `rorrapport_video_sft.json`
  ligger fortsatt i tuppen på: default (`claude/dazzling-faraday-NQNew`, samme
  commit som `main` og 14 copilot-grener), `claude/beautiful-ritchie-1o89jj`,
  `claude/observasjonssortering`, `claude/pensive-maxwell-50oqjd`,
  `claude/tender-pascal-sk5x6h`, `codex/behold-observasjoner-ved-ai-review`, 18
  copilot-grener på to eldre tupper, og taggen `pre-samling-2026-12`.
- Brukerstier som bare finnes på andre grener, og som denne endringen ikke
  dekker: `feature/review-app-vurdering` (`KJOR_VURDERINGSAPP.bat`,
  `training/REVIEW_APP.md`) og `claude/feltklar-port`
  (`.codex_review/port_feltklar_20261215/` med tre filer).
- Alle grener som er basert på PR #16 eller eldre, har fortsatt kode- og
  testfilene med adresser til denne endringen er merget videre.

**Til en eventuell historikkrensing** (krever godkjenning, se
`REPO_PRIVAT_OG_HISTORIKK_PLAN_20260820.md` og `HISTORIKKRENSKING_PLAN_20261116.md`):

1. `--invert-paths` holder for datafilene: de seks under `data/rorrapport_video/`
   og `training/pin_rorrapport_video_list.txt` (allerede i planen), pluss de 40
   filene i punkt 3. Bygg-artefaktene `dist/assets/*.js` i fotnote 1 har bare
   malen.
2. For kode- og dokumentfilene i tabellen holder **ikke** `--invert-paths`: da
   forsvinner hele filhistorikken. Bruk `git filter-repo --replace-text <fil>`
   med en uttrykksfil som ligger **utenfor** repoet og aldri committes. Den
   lister hver gamle streng med en erstatning. Strengene finner du med
   `git show <commit>` for commit-ene over.
3. Noter testadressene først (punkt 1).
4. Etter rensing: kjør søkene i punkt 5 mot `git log --all -p`, ikke bare mot
   arbeidstreet.

## 5. Søk som ble brukt (fra repo-roten)

Brukerens eget søk (`git grep -nIE "<ni kjente adresser og én brukersti>" -- '*.py' '*.md'`,
oppgitt i oppdraget) er ikke gjengitt her, fordi mønsteret selv består av
adressene. Det gir 0 treff etter denne endringen. I tillegg ble det søkt bredt,
på alle sporede filer:

- adresser: `[A-ZÆØÅ][A-Za-zÆØÅæøå.-]*(veien|vegen|vei|veg|gata|gaten|gate|plass|allé|stien|bakken|svingen|tunet|ringen|haugen|åsen|kroken|løkka|torget|dalen|lunden|…)[ _][0-9]+`,
  pluss `<Navn> gate|vei|veg <nr>` og små bokstaver med bindestrek;
- brukerstier: `[A-Za-z]:(\\\\|\\|/)+Users(\\\\|\\|/)+<navn>` og `/mnt/<x>/Users/<navn>`.

Etter endringen gir de brede søkene treff bare i: de 40 datafilene i punkt 3,
låste `src/pages/Dataset.jsx` (punkt 2), malen i låste `src/pages/NewJob.jsx`,
oppdiktede testverdier og falske positiver (f.eks. «kjøringen 17.08»,
«Kartlagt 16»).

## 6. Beslutninger som trenger Casper (med anbefaling)

1. **Testadressene til `prepare_dataset_v3.py`.** Sett `RORINSPEKTOR_TESTADRESSER`
   på treningsmaskinen til de samme tre adressene som før. *Anbefalt: ja,
   brukervariabel i Windows. Notér dem utenfor repoet før en historikkrensing.*
2. **De 40 datafilene i punkt 3.** *Anbefalt: kopier dem ut til lokal lagring
   utenfor repoet (f.eks. `C:/rorinspektor-training/codex_review_data/`), og ta
   dem ut av sporing i én commit sammen med Codex. Legg mønstrene i
   `.gitignore`. Vent med dette til vurderingskøen ikke er i aktiv bruk, eller
   til Codex har en løsning for kø-CSV-en.*
3. **`Dataset.jsx`-plassholderen (punkt 2).** *Anbefalt: Codex gjør forslaget
   over.*
4. **Andre grener.** *Anbefalt: rens bare grener som skal leve videre. Slett de
   stale copilot-grenene, slik `HISTORIKKRENSKING_PLAN_20261116.md` allerede
   foreslår. `feature/review-app-vurdering` og `claude/feltklar-port` trenger
   samme stibytte når de rebases.*
5. **Rapportutdraget `STIL_EKSEMPEL` i demoskriptene.** Ekte rapporttekst, men
   uten adresse eller navn. *Anbefalt: bytt det mot en egenskrevet tekst i
   samme stil neste gang skriptet brukes. Ingen hast.*
6. **`Untitled-1.txt` i rotmappen.** Én linje, ser ut som en løs notatfil.
   *Anbefalt: slett den hvis den ikke er i bruk. Det er ikke gjort her, fordi
   en sletting fjerner filen fra disken i andre kloner.*
7. **Historikkrensing.** *Anbefalt: som i `HISTORIKKRENSKING_PLAN_20261116.md`,
   utvidet med punkt 4 her. Avklar varslingsplikt med noen som kan juss først.*
