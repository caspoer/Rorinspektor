# TK/RE fasitgjennomgang — framdrift

> **HISTORISK / IKKE AUTORITATIV.** Denne filen ble ikke oppdatert etter at
> RE batch 12–18 og `ZAP-0099#M1` faktisk ble fullført 2026-09-05, og listen
> under er derfor foreldet der den sier de gjenstår. Alle 31 TK-batcher og
> alle 19 RE-batcher (+ ZAP-0099) er ferdig validert — se
> `.codex_review/validation_20260905/validation_report.json` for status, og
> **`.codex_review/TK_RE_FASIT_VERDIKT_20260905_v2.md`** (autoritativ, ikke
> v1) for den påfølgende korreksjons- og reverifiseringsrunden. Ikke bruk
> denne filen som kilde til hva som gjenstår — den beskriver kun tilstanden
> midt i den aller første gjennomgangen, før reverifisering og kandidat-v2.

Gjenopptakbar gjennomgang av de eksisterende `batches_v2`-filene.
Skriver ett resultat-JSON per batch. Ikke regenerer inventar/rendere/naboframes/batcher.

## Kilder (uendret)
- TK: `.codex_review/tk_full_review_20260903/batches_v2/batch_00..30.csv` (361 rader, 31 batcher)
- RE: `.codex_review/re_full_review_20260904/batches_v2/batch_00..18.csv` (228 renderbare rader, 19 batcher)
- RE ekstra: `ZAP-0099#M1` mangler kildebildet (`zapit_bilder/images/#AM1804_Odins gate 19d...__3108aab31b__midt.jpg` finnes ikke) → settes til USER_REVIEW / MISSING_SOURCE i RE-resultatet. Ikke slett, ikke tolk som negativ.

## Resultatfiler
- TK: `.codex_review/tk_full_review_20260903/results_v2/batch_XX.json`
- RE: `.codex_review/re_full_review_20260904/results_v2/batch_XX.json`

## Radskjema
`review_id, group, origin, decision, reason, used_neighbor_frames, new_bbox, new_class, verify_verdict, verify_reason, final_decision`
Beslutninger: KEEP | ADJUST | RECLASSIFY | EXCLUDE | NO_FINDING | USER_REVIEW
- ADJUST → `new_bbox` = eksakte normaliserte YOLO-koord `[cx, cy, w, h]`
- RECLASSIFY → `new_class` obligatorisk
- Uklart bilde → USER_REVIEW eller EXCLUDE, aldri automatisk negativt

## Arbeidsregel-tolkning
- NO_FINDING: bildet er klart, hele rammen synlig, ingen tilkobling/retningsendring noe sted, boks pa HUD-tekst/ren vegg/artefakt.
- EXCLUDE: bildet for morkt/begrodd/uskarpt til a avgjore, eller delvis plausibel men ubekreftbar.
- USER_REVIEW: klart bilde men tvetydig semantikk (gren vs fortsettelse), eller plausibelt reelt funn fra menneskevurdert ko som bor sjekkes manuelt.

## Status

### TK (31 batcher)
- [x] batch_00 — KEEP 1, EXCLUDE 5, NO_FINDING 5, USER_REVIEW 1
- [x] batch_01 — ADJUST 1, EXCLUDE 7, NO_FINDING 2, USER_REVIEW 2
- [x] batch_02 — EXCLUDE 10, NO_FINDING 1, USER_REVIEW 1
- [x] batch_03 — EXCLUDE 7, NO_FINDING 3, USER_REVIEW 2
- [x] batch_04 — KEEP 2, ADJUST 1, EXCLUDE 1, NO_FINDING 6, USER_REVIEW 2
- [x] batch_05 — KEEP 1, EXCLUDE 1, NO_FINDING 6, USER_REVIEW 4
- [x] batch_06 — KEEP 1, EXCLUDE 3, NO_FINDING 4, USER_REVIEW 4
- [x] batch_07 — EXCLUDE 1, NO_FINDING 3, USER_REVIEW 8
- [x] batch_08 — EXCLUDE 2, NO_FINDING 7, USER_REVIEW 3
- [x] batch_09 — EXCLUDE 6, NO_FINDING 6
- [x] batch_10 — EXCLUDE 4, NO_FINDING 6, USER_REVIEW 2
- [x] batch_11 — EXCLUDE 5, NO_FINDING 5, USER_REVIEW 2
- [x] batch_12 — EXCLUDE 12 (hele gruppe AM3235: begrodd + uskarp)
- [x] batch_13 — EXCLUDE 7, NO_FINDING 1, USER_REVIEW 4
- [x] batch_14 — EXCLUDE 8, NO_FINDING 4
- [x] batch_15 — EXCLUDE 5, NO_FINDING 6, USER_REVIEW 1
- [x] batch_16 — EXCLUDE 4, NO_FINDING 8
- [x] batch_17 — EXCLUDE 8, NO_FINDING 3, USER_REVIEW 1
- [x] batch_18 — EXCLUDE 6, NO_FINDING 5, USER_REVIEW 1
- [x] batch_19 — EXCLUDE 4, NO_FINDING 8
- [x] batch_20 — EXCLUDE 4, NO_FINDING 5, USER_REVIEW 3
- [x] batch_21 — EXCLUDE 8, NO_FINDING 1, USER_REVIEW 3
- [x] batch_22 — EXCLUDE 8, NO_FINDING 1, USER_REVIEW 3
- [x] batch_23 — EXCLUDE 5, NO_FINDING 4, USER_REVIEW 3
- [x] batch_24 — EXCLUDE 2, NO_FINDING 9, USER_REVIEW 1
- [x] batch_25 — EXCLUDE 2, NO_FINDING 10
- [x] batch_26 — EXCLUDE 3, NO_FINDING 8, USER_REVIEW 1
- [x] batch_27 — EXCLUDE 5, NO_FINDING 7
- [x] batch_28 — EXCLUDE 1, NO_FINDING 11
- [x] batch_29 — EXCLUDE 3, NO_FINDING 3, USER_REVIEW 6
- [x] batch_30 — USER_REVIEW 1
- **TK FERDIG: 31/31 batcher, 361 rader.**
  - Totalt: KEEP 5, ADJUST 2, RECLASSIFY 0, EXCLUDE 147, NO_FINDING 148, USER_REVIEW 59
  - Konklusjon: bekrefter FRYSEPORT_VERDIKT — kun 7 av 361 TK-bokser (5 KEEP + 2 ADJUST) er brukbare som fasit uten menneskelig ny vurdering; 59 til USER_REVIEW; resten uklare (EXCLUDE) eller demonstrerbart uten tilkobling (NO_FINDING).

### RE (19 batcher)
- [x] batch_00 — KEEP 7, EXCLUDE 2, USER_REVIEW 3
- [x] batch_01 — KEEP 7, EXCLUDE 3, USER_REVIEW 2
- [x] batch_02 — KEEP 11, EXCLUDE 1
- [x] batch_03 — KEEP 6, EXCLUDE 3, NO_FINDING 1, USER_REVIEW 2
- [x] batch_04 — KEEP 11, EXCLUDE 1
- [x] batch_05 — KEEP 11, EXCLUDE 1
- [x] batch_06 — KEEP 8, EXCLUDE 3, USER_REVIEW 1
- [x] batch_07 — KEEP 10, EXCLUDE 2
- [x] batch_08 — KEEP 10, EXCLUDE 1, USER_REVIEW 1
- [x] batch_09 — KEEP 8, EXCLUDE 3, NO_FINDING 1
- [x] batch_10 — KEEP 6, EXCLUDE 6
- [x] batch_11 — KEEP 6, EXCLUDE 1, NO_FINDING 2, USER_REVIEW 3
- [x] batch_12 .. batch_18 — fullført 2026-09-05 (2 filer, batch_16/batch_18, hadde en avsluttende tekst-hale fra skriveagenten som ble trimmet og validert på nytt)
- [x] ZAP-0099#M1 (MISSING_SOURCE) — lagt til 2026-09-05 som egen fil `results_v2/zap_0099_missing_source.json`, status USER_REVIEW/MISSING_SOURCE
- **RE FERDIG: 19/19 batcher + ZAP-0099, 229 rader.**
- Delsum RE (00-11, 144 rader): KEEP 101, EXCLUDE 27, NO_FINDING 4, USER_REVIEW 13
- Merknad: RE-fasiten (reannoteringsko-dominert) er langt bedre enn TK. De fleste rader viser en reell retningsendring (bore forskjovet ved boy/deformasjon). Bokser er ofte for sjenerose (bor strammes til den lokale overgangen).

## Status etter dette (historisk oppsummering — se v2-verdikt for autoritative tall)

Denne progressloggen dekker kun den ALLERFØRSTE gjennomgangen (TK 31/31,
RE 19/19+ZAP-0099), hvis egen "kontraverifisering" senere viste seg å være
en 100 %-CONFIRM rubberstempel (se `TK_RE_FASIT_VERDIKT_20260905_v2.md`).
Påfølgende arbeid, ikke dekket av denne filen:

- **2026-09-05:** genuint skeptisk reverifisering av 121 tidligere
  "positive" bokser (`.codex_review/reverify_20260905/`), 45 KEEP / 6 ADJUST
  / 70 USER_REVIEW.
- **2026-09-05/06:** korrigert kandidat v2 bygget
  (`training_run/reviewed_candidate_v2_20260905/`) — 3 TK + 48 RE
  treningsklare bokser, 117 CANDIDATE_NEGATIVE, 837 UNVERIFIED_NEGATIVE_
  CANDIDATE, 0 CONFIRMED_NEGATIVE.
- **Fryseport: FAIL** (0 av 1000 frø, mekanisk og semantisk). Ingen trening
  er eller skal gjøres på dette datasettet i nåværende form.
- **Gjenstående arbeid krever enten Casper eller original video/tidsstempel**
  (64 av 121 reverifiserte bokser kan ikke avgjøres fra stillbilde alene),
  eller ny, målrettet datainnsamling for TK spesielt (kun 3 av 361
  opprinnelige TK-bokser holdt mål etter full gjennomgang).

Sist oppdatert: 2026-09-06
