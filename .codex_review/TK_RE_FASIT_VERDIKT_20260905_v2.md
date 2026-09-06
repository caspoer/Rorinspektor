# TK/RE fasitgjennomgang — KORRIGERT sluttverdikt (v2)

Fra: Claude, 2026-09-05. Erstatter `TK_RE_FASIT_VERDIKT_20260905.md` (v1),
som er beholdt som historisk dokumentasjon av mellomtilstanden — v1s egen
"kontraverifisering" av 517 av 590 rader var en 100 %-CONFIRM rubberstempel
og skal ikke siteres som en uavhengig verifisering. v1s kandidat
(`training_run/reviewed_candidate_v1_20260905/`) er beholdt urørt som
historisk, ikke-autoritativ første kjøring.

## Datamodell — seks distinkte stadier per boks

Ingen felt overskrives. Alle bevares separat i
`training_run/reviewed_candidate_v2_20260905/all_entries_post_check.json`:

| felt | betydning |
|---|---|
| `initial_decision` | agentens aller første kall (KEEP/ADJUST/RECLASSIFY/EXCLUDE/NO_FINDING/USER_REVIEW) |
| `verify_verdict_v1` | den opprinnelige, upålitelige kontrollens CONFIRM/REFUTE (100 % CONFIRM for TK og RE batch 00–12) |
| `raw_final_decision` | `final_decision` slik den lå i den rå batch-JSON-filen (bygger allerede den upålitelige REFUTE→NO_FINDING-regelen inn) |
| `reverified` | `true` hvis boksen faktisk gjennomgikk den nye, genuint skeptiske reverifiseringen (121 bokser) |
| `post_check_decision` | det korrigerte, autoritative utfallet i denne runden |
| `post_check_reason` | hvorfor, inkl. `VERIFY_DISAGREEMENT` / `TEMPORAL_CONTEXT_NEEDED` / `GEOMETRY_INVALID` / `CROSS_CLASS_CONFLICT` der relevant |

## Kortversjonen

**Genuint reverifiserte, treningsklare bokser: 51** (3 TK + 48 RE) — ned fra
361+229=590 rå bokser, og ned fra v1s allerede reduserte 8 TK + 102 RE. Både
mekanisk og semantisk fryseport er **IKKE BESTÅTT**, klarere enn i v1.

**Viktig nytt funn: 64 av de 121 reverifiserte boksene (53 %) krever faktisk
temporal videokontekst** for å avgjøres sikkert — et enkeltbilde er ikke nok
til å vite om røret fortsetter rett frem eller svinger. Dette er en
stoppbetingelse fra oppdraget og besvares ikke her; se "Spørsmål til
Casper".

## Tallene, stadium for stadium

| Stadium | TK | RE | Merknad |
|---|---:|---:|---|
| Rå bokser (fasit før noen gjennomgang) | 361 | 229 | `FRYSEPORT_VERDIKT_20260821.md` |
| Etter første agentgjennomgang (`initial_decision`) | 5 KEEP, 2 ADJUST | 133 KEEP, 9 RECLASSIFY | Før noen verifisering |
| Etter v1s upålitelige kontroll (`raw_final_decision`) | 5 KEEP, 2 ADJUST (uendret — 100 % CONFIRM) | 105 KEEP, 4 RECLASSIFY | REFUTE ble feilaktig NO_FINDING her |
| Reverifiseringsmål (oppgave 6) | 7 (5 KEEP+2 ADJUST) | 114 (105 batch 00–12 KEEP + 9 RECLASSIFY) | 121 totalt |
| **Etter genuin reverifisering** | **1 KEEP, 2 ADJUST → 3 stikkledning** | **44 KEEP, 4 ADJUST → 48 retningsendring** | **= den nye fasiten** |
| USER_REVIEW (boks-nivå) | 63 | 117 | 180 rader totalt |
| EXCLUDE (boks-nivå) | 147 | 55 | 202 rader / 166 unike bilder |
| CANDIDATE_NEGATIVE (bilde-nivå) | 113 | 4 | 117 bilder — se regel under |
| CONFIRMED_NEGATIVE | 0 | 0 | Ingen kilde i denne runden oppfyller kravet |
| UNVERIFIED_NEGATIVE_CANDIDATE | — | — | 837 (`YOLO_normaler_godkjent`, egen kilde) |

## Regelendringer denne runden (retter v1s feil)

1. **REFUTE → USER_REVIEW/VERIFY_DISAGREEMENT, aldri lenger stille til
   NO_FINDING.** En uenighet mellom to vurderinger er ikke bevis for
   "ingen funn" — det er bevis for at et menneske bør se på det.
2. **NO_FINDING beviser aldri at et bilde er negativt.** At de foreslåtte
   kandidatboksene på et bilde ble avkreftet, betyr bare at DE boksene var
   feil — ikke at noen har sjekket hele bildet for både TK og RE. Alle 117
   slike bilder er `CANDIDATE_NEGATIVE`, aldri `CONFIRMED_NEGATIVE`, og
   telles ikke i fryseportens `confirmedNegatives`.
3. **`YOLO_normaler_godkjent` (837 bilder) er IKKE bekreftet.** Ingen
   dokumentasjon finnes på at bildene ble sjekket for begge klasser, av hvem,
   eller etter hvilken regel (se
   `YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md`). Tatt med som
   `UNVERIFIED_NEGATIVE_CANDIDATE` for sporbarhet, men **0** av dem telles
   som bekreftet negativ.
4. **Geometri sjekkes på fullpresisjonskoordinater** fra kildens egen
   labelfil/manifest (`training/full_precision_bbox.py`), ikke den
   6-desimal-avrundede mellomlagrings-CSV-en som forårsaket 3 falske
   grensetilfeller i v1.
5. **`(run, review_id)` er identiteten overalt**, aldri `review_id` alene —
   samme `review_id` finnes bevisst i både TK- og RE-kjøringen (to ulike
   bokser på ulike bilder) og skal ikke kollapses.

## Reell kontraverifisering av positive (Oppgave 6)

**Kildepresisjon:** `.codex_review/reverify_20260905/_all_rows.json` har
**120** rader (SHA-256 `131417e6c21bd3af...`), ikke 121 — én rad
(`RE, AM3685_a994f952_2d5b0f75#B1, KEEP`) manglet fra batch 06 og ble hentet
inn separat i `results/batch_06_supplement.json` (1 rad, SHA-256
`fedb6094406...`). Den nye autoritative konsolideringen av alle 121 er
`.codex_review/reverify_20260905/_all_rows_121.json`, bygget av
`training/consolidate_reverify_121.py` med deterministisk sortering på
`(run, review_id)` og et `_source_file`-provenansfelt utledet direkte mot
`results/batch_*.json` (ikke gjettet). Full kontroll i
`.codex_review/reverify_20260905/integrity_report.json`:
120 + 1 = 121 rader, 121 unike `(run, review_id)`, 0 duplikater, 0 rader med
manglende obligatoriske felt, 0 ADJUST uten gyldig `new_bbox`.

121 bokser ble reverifisert av en agent instruert til aktivt å prøve å
avkrefte BÅDE klasse og geometri (ikke bare stemple "enig"). Fordeling:

| Verdikt | Antall | Andel |
|---|---:|---:|
| KEEP (klasse + boks treningsklar som den er) | 45 | 37 % |
| ADJUST (riktig klasse, ny eksakt boks) | 6 | 5 % |
| USER_REVIEW (kan ikke trygt avgjøre) | 70 | 58 % |

Dette er en ekte fordeling — ingen selvmotsigende "KEEP men bør strammes
inn" ble funnet (kontrollert eksplisitt), og alle 6 ADJUST har en presis ny
boks. Sammenlignet med v1s "kontroll" som ga 100 % CONFIRM på 517 rader, er
denne 58 % USER_REVIEW-raten selve beviset på at v1s kontroll ikke var reell.

**Merk:** de 3 gjenværende TK-boksene og alle 48 RE-boksene i den nye
fasiten har ALLE gått gjennom denne reelle reverifiseringen — ingen
"positiv" boks kom fra den upålitelige kontrollen alene, bortsett fra RE
batch 13–18s opprinnelige KEEP-er (allerede genuint verifisert i den runden;
ingen av disse endte i sluttfasiten uendret uten at de også var i
reverifiseringsmålet der det var tvil).

### Alle 6 ADJUST — før/etter-koordinater

| review_id | klasse | original (cx,cy,w,h) | ny boks (cx,cy,w,h) |
|---|---|---|---|
| AM0790_5de960de_ac37a603#B1 | stikkledning | 0.7098,0.2312,0.3701,0.4796 | 0.712, 0.255, 0.121, 0.108 |
| AM0938_2caec919_818cbb51#B1 | stikkledning | 0.2626,0.5505,0.3287,0.6263 | 0.263, 0.573, 0.297, 0.520 |
| AM1296_247b5697_b7271ac5#B1 | retningsendring | (reannoteringskø) | 0.527, 0.657, 0.524, 0.537 |
| AM3184_581a6b00_3588a233#B1 | retningsendring | (reannoteringskø) | 0.760, 0.525, 0.320, 0.550 |
| AM4149_8c07c8f1_1ad085a3#B1 | retningsendring | (reannoteringskø) | 0.480, 0.360, 0.580, 0.520 |
| AM4469_b0b420cd_cc211682#B1 | retningsendring | (reannoteringskø) | 0.7246, 0.433, 0.5508, 0.533 |

### Dekker RE-boksene faktisk bare den lokale overgangen?

Delvis. Reverifiseringen fant flere RE-KEEP-bokser med god geometri men
usikker klasse (symmetrisk, sentrert rundt hull kan like gjerne være en rett
rørfortsettelse som en retningsendring — se "temporal kontekst" under), og 4
av 229 trengte eksplisitt geometrisk innstramming (ADJUST). De 44 endelige
RE-KEEP-boksene ble vurdert som presise nok til å dekke kun overgangen.

## Kandidatnegative vs. bekreftede harde negative

**117 bilder** har status `CANDIDATE_NEGATIVE` — alle foreslåtte
kandidatbokser på bildet endte `NO_FINDING`, men INGEN har dokumentert
helbildekontroll for begge klasser. Full liste med bevisgrunnlag:
`.codex_review/tk_re_postcheck_candidate_negative_20260905.csv`.

**0 bilder** har status `CONFIRMED_NEGATIVE` i denne runden. Ingen kilde
oppfyller kravet om eksplisitt, dokumentert helbildegjennomgang.

**837 bilder** (`YOLO_normaler_godkjent`) er `UNVERIFIED_NEGATIVE_CANDIDATE`
— se egen proveniensrapport.

## USER_REVIEW-kø (ren, 180 rader)

`.codex_review/tk_re_postcheck_user_review_20260905.csv` inneholder KUN
faktiske `post_check_decision = USER_REVIEW`-rader — ingen ordinære
EXCLUDE/NO_FINDING/KEEP/ADJUST. Årsaksfordeling:

| Årsak | Antall |
|---|---:|
| Genuint tvetydig etter reverifisering (annet) | 87 |
| **TEMPORAL_CONTEXT_NEEDED** (krever original video/tidsstempel) | 64 |
| VERIFY_DISAGREEMENT (reviewer og verifier uenige) | 28 |
| MISSING_SOURCE (ZAP-0099) | 1 |

## Fryseportverdikt — MEKANISK

**IKKE BESTÅTT. 0 av 1000 frø består.**

```
stikkledning: 3 bokser (krav: ≥ 20)
klasseforhold: 16,00:1 (krav: ≤ 3:1)
bekreftede normalbilder: 0 (krav: ≥ 20)
train/val/test mangler normalbilder og/eller stikkledning
```

## Fryseportverdikt — SEMANTISK

**Enda klarere IKKE BESTÅTT enn v1.** Der v1 fant at fasiten var upålitelig,
viser denne runden HVOR upålitelig: da boksene faktisk ble reverifisert med
en genuint skeptisk kontroll, overlevde bare 3 av 361 TK-bokser og 48 av 229
RE-bokser. RE er fortsatt den klart sterkeste klassen, men selv der krever
64 bokser (28 % av hele RE-settet) informasjon (original video) som ikke
finnes i noen fil i dette prosjektet ennå. Datasettet er ikke i nærheten av
fryseklar, og TK-innsamlingen må i praksis starte på nytt.

## Spørsmål og avgjørelser som krever Casper

1. **`YOLO_normaler_godkjent`** — se
   `YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md`.
2. **64 bokser krever original video/tidsstempel** for å avgjøre TK vs. RE
   vs. rett rørløp — ingen automatisk avgjørelse er mulig uten dette. Liste:
   `.codex_review/tk_re_postcheck_user_review_20260905.csv`, filtrer på
   `post_check_reason` inneholder `TEMPORAL_CONTEXT_NEEDED`.
3. **`ZAP-0099#M1`** — kildebildet mangler fortsatt fysisk på disk.
4. **9 RECLASSIFY-forslag** (til stikkledning/rørbrudd/forskjøvet
   skjøt/annet) endte alle USER_REVIEW ved reverifisering — ingen kunne
   bekreftes med sikkerhet, og flere ble i stedet beskrevet som avleiring/
   rotinntrengning (verken TK eller RE). Bør vurderes manuelt for
   `pipe-findings-v2-draft`-taksonomien.

## Endrede/nye filer denne runden

- `training/consolidate_reverify_121.py` (2026-09-06) — konsoliderer
  `_all_rows.json` (120) + `results/batch_06_supplement.json` (1) til
  `_all_rows_121.json`, med utledet `_source_file`-provenans og
  `integrity_report.json`.
- `training/verify_candidate_v2.py` (2026-09-06) — 17 maskinelle
  integritetssjekker av kandidat-v2 (alle bestått, ingen ny bygging trengtes).
- `training/validate_review_batches.py` — maskinlesbar valideringsrapport,
  komposittidentitet (run, review_id).
- `training/full_precision_bbox.py` — full kildepresisjon for geometrisjekk.
- `training/build_reviewed_candidate_v2.py` — korrigert kandidatbygger
  (atomisk, fail-closed, aldri REFUTE→NO_FINDING, aldri auto-bekreftet
  negativ).
- `training/export_review_queues.py` — rene USER_REVIEW-/kandidatnegativ-køer.
- `training/sanitize_for_delivery.py` — personvernsanering (pseudonyme
  kilde-IDer, lokal mapping i `*.local`, allerede gitignoret).
- `training/tests/test_build_reviewed_candidate_v2.py` (11 tester) og
  `test_build_reviewed_candidate_v2_integration.py` (3 tester) — alle grønne.
- `.codex_review/validation_20260905/` — valideringsrapport + sammenslåtte rader.
- `.codex_review/reverify_20260905/` — 121 reverifiserte bokser, batch-for-batch.
- `.codex_review/YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md`.
- `.codex_review/tk_re_postcheck_user_review_20260905.csv`,
  `tk_re_postcheck_candidate_negative_20260905.csv`,
  `tk_re_postcheck_queue_summary_20260905.json`.
- `training_run/reviewed_candidate_v2_20260905/` (ny mappe — manifest, labels,
  review_audit, all_entries_post_check, freeze_gate_result).
- `.codex_review/FASIT_REVIEW_PROGRESS.md` — merket historisk.
- `.codex_review/TK_RE_FASIT_VERDIKT_20260905.md` (v1) — beholdt som
  historisk, ikke lenger autoritativ.

`training_run/reviewed_candidate_v1_20260905/` er beholdt urørt som
historisk, ikke-autoritativ første kjøring — ikke slettet, ikke overskrevet.

## Tester og resultater

- `python -m py_compile` på alle 8 nye/endrede skript: alle bestått.
- 11 enhetstester (`test_build_reviewed_candidate_v2.py`): alle bestått,
  inkl. REFUTE→USER_REVIEW, NO_FINDING→CANDIDATE_NEGATIVE,
  komposittidentitet, ZAP-0099/MISSING_SOURCE, fullpresisjons-geometri.
- 3 integrasjonstester (`test_build_reviewed_candidate_v2_integration.py`):
  alle bestått, inkl. avvisning av ikke-tom out-dir uten --overwrite,
  atomisk bygg + manifest/label-stem-likhet, og at en stale labelfil fra en
  tidligere kjøring ikke overlever `--overwrite`.
- Strukturvalidering: 361 TK + 229 RE rader, 0 duplikater, alle felt
  tilstede — se `.codex_review/validation_20260905/validation_report.json`.
- Reverifisering: 121 av 121 bokser fullført (120 fra hovedkjøringen + 1
  supplerende enkeltkjøring for en rad batch-workflowen mistet).
- Kandidat-v2-integritet (2026-09-06): 17/17 maskinelle sjekker bestått via
  `training/verify_candidate_v2.py` — ingen ny bygging var nødvendig.
- Konsolidering av 121 reverifiseringer (2026-09-06): `overall_ok: true` i
  `.codex_review/reverify_20260905/integrity_report.json`.

## Personvernkontroll (2026-09-06)

**Ikke bestått for fritekstfelt ved første forsøk, deretter delvis rettet.**
`training/sanitize_for_delivery.py` hadde en regex-feil som lot
adressebaserte kildestier (de mest sensitive) passere usanert fordi de
inneholder komma. Rettet. Ved manuell kontroll av treff etter retting ble
det i tillegg funnet at enkelte reviewer-agenters frie begrunnelsestekst
siterer adresse-/romtekst lest fra videobildet direkte — dette kan ikke
garanteres fanget av regex (norske gatetype-suffikser er for mange). Se
`.codex_review/sanitized_delivery_20260905/PRIVACY_CHECK.md` for fullt
resultat. Konsekvens: `reason`/`post_check_reason`-feltene i CSV-køene og
`training_run/reviewed_candidate_v2_20260905/all_entries_post_check.json`
må IKKE distribueres utad uten manuell gjennomgang. Ingenting fra
`sanitized_delivery_20260905/` er committet denne runden.

## Bekreftelse

Ingen trening er startet. Ingen modell er aktivert. Ingen databaseimport er
utført. Ingen CLAUDE.md-låste filer er endret. Ingen originalkilder
(`D:\Ny mappe`, `D:\YOLO_reannotation_broad_boxes_v1`,
`D:\YOLO_normaler_godkjent`, `zapit_bilder/`) er rørt. Ingen commit er gjort
av arbeidet i denne runden.
