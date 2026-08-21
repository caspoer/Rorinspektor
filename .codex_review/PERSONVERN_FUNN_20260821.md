# Personvern: kartlagt omfang av kundeadresser i sporede filer

Fra: Claude, 2026-08-21. Til: Casper og Codex.
Ingen endring er gjort i de berørte filene — dette er et funn, ikke et tiltak.

Dette utvider `REPO_PRIVAT_OG_HISTORIKK_PLAN_20260820.md`, som bare navnga to
filer. Ved en systematisk gjennomgang av alle sporede tekstfiler er omfanget
vesentlig større.

## Metode

Alle filer fra `git ls-files` (unntatt binære) ble søkt for norske
adressemønstre (`*veien|*gate|*tunet|*kroken|...` etterfulgt av husnummer).
Treffene er talt, ikke gjengitt. 30 sporede filer gir 1058 unike treff.

## Funn, sortert etter omfang

| unike treff | fil | vurdering |
|---:|---|---|
| 357 | `data/rorrapport_video/rorrapport_video_sft.json` | ekte kundedata — allerede i planen |
| 357 | `data/rorrapport_video/dataset_manifest.csv` | ekte kundedata — allerede i planen |
| 45 | `.codex_review/zapit_bilder_audit_unicode_20260820/audit_summary.json` | **ikke i planen** |
| 45 | `.codex_review/zapit_bilder_audit_20260820/audit_summary.json` | **ikke i planen** |
| 34 | `.codex_review/zapit_bilder_audit_unicode_20260820/audit_images.csv` | **ikke i planen** |
| 33 | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` | **ikke i planen** — aktiv vurderingskø |
| 33 | `.codex_review/zapit_tk_re_import_manifest_regenerated_20260820.json` | **ikke i planen** |
| 33 | `.codex_review/zapit_tk_re_import_manifest_20260820.json` | **ikke i planen** |
| 30 | `.codex_review/zapit_bilder_audit_unicode_20260820/duplicate_clusters.json` | **ikke i planen** |
| 23 | `.codex_review/zapit_bilder_audit_20260820/audit_images.csv` | **ikke i planen** |
| 19 | `.codex_review/zapit_bilder_audit_20260820/duplicate_clusters.json` | **ikke i planen** |
| 10 | `training/tests/test_adressegruppe.py` | **ekte adresser hardkodet i testkode** |
| 8 | `.codex_review/zapit_bilder_audit_unicode_20260820/audit_box_flags.csv` | **ikke i planen** |
| 5 | `training/prepare_dataset_v3.py` | **ekte adresser hardkodet i kildekode** |
| 5 | `.codex_review/zapit_bilder_audit_20260820/audit_box_flags.csv` | **ikke i planen** |
| 3 | `training/test_taskb_only.py` | testkode |
| 3 | `tmp/pdfs/Rapport234_...pdf` | rapport-PDF |
| 2 | `training/demo_full_report.py`, `demo_full_report.py` | **kommentaren sier selv «ekte utdrag»** |
| 1 hver | `training/{smoke_vlm_report,match_videos,audit_dataset}.py`, `training/tests/test_frame_align.py`, `tmp/pdfs/generate_approved_report_sample.mjs` | blandet |
| 1 | `src/pages/NewJob.jsx` | **falsk positiv** — kun `placeholder`-tekst i skjemaet |

## De tre alvorligste kategoriene utover planen

1. **Adresser i kildekode, ikke bare i datafiler.**
   `training/prepare_dataset_v3.py` har `STANDARD_TEST_ADRESSER` med ekte
   adresser som pinner testsplitten. `training/tests/test_adressegruppe.py`
   bruker de samme som testfixturer. `demo_full_report.py` har en `ADDRESS`-
   konstant og en kommentar som eksplisitt sier at utdragene er ekte, hentet
   fra kunderapporter.

   Konsekvens: dette kan ikke fjernes med `git rm --cached`. Det krever
   redigering av koden, og for `prepare_dataset_v3.py` endrer det den frosne
   testsplitten. Det er en substansiell endring som må planlegges.

2. **Den aktive vurderingskøen er selv adressebærende.**
   `zapit_tk_re_review_queue.csv` har adresser i `source_image` og
   `source_path` for 33 unike anlegg. Filen er sporet og er nå fasit for
   TK/RE-vurderingene. Den kan ikke untrackes uten å koordinere med Codex.

3. **Importmanifestene.**
   Begge manifestene fra 20260820 er sporet og har de samme 33 adressene.
   Det nye manifestet fra 2026-08-21 har 91 av 115 poster med adresse i
   `sourceImagePath`. Det er derfor **ikke** sjekket inn; `.gitignore` er
   utvidet med `/.codex_review/zapit_tk_re_import_manifest*.json`.
   Merk at gitignore ikke untracker de to eksisterende.

## Hva som er gjort

Bare én ting: `.gitignore` hindrer at nye importmanifester legges til.
Ingen sporet fil er endret, ingen historikk er rørt, ingenting er pushet.

## Hva som gjenstår, og hvem som eier det

Dette er Casper og Codex sitt område fordi en historikkrenskelse endrer
commit-hasher for begge arbeidskopier.

1. Bekreft at repoet faktisk er satt til privat.
2. Bestem om omfanget nå er stort nok til at `git filter-repo` bør dekke mer
   enn de to opprinnelige filene — i praksis hele `.codex_review/zapit_*`-
   settet og `data/rorrapport_video/`.
3. Avgjør hva som skjer med adressene i kildekoden. Å bytte dem mot
   pseudonymer i `prepare_dataset_v3.py` endrer testsplitten og må gjøres
   som en bevisst, dokumentert datasettendring — ikke som en stille opprydding.
4. Vurder om vurderingskøen skal beholde adresser i filstiene, eller om
   bildene bør omdøpes til anonyme nøkler før neste kø bygges. Dagens
   AM-koder er allerede anonyme; det er den påhengte adressedelen som ikke er det.

Jeg har ikke gjengitt noen adresse i denne filen, i commit-meldinger eller i
noen annen leveranse fra denne økten.
