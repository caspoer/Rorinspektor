# TK/RE fasitgjennomgang — sluttverdikt (v1)

> **HISTORISK / IKKE AUTORITATIV.** Erstattet av
> `TK_RE_FASIT_VERDIKT_20260905_v2.md`. Denne versjonens "kontraverifisering"
> ga CONFIRM på 100 % av 517 av 590 rader og var ikke en reell uavhengig
> kontroll — se metodeforbeholdet under, som viste seg å være riktig. De 7
> TK-boksene og de fleste RE-boksene her ble senere genuint reverifisert i
> v2, som fant kun 3 av 7 TK-bokser og 48 av 105 RE-KEEP fra denne runden
> holdt mål. Ikke bruk tallene i denne filen som fasit — bruk v2.
> `training_run/reviewed_candidate_v1_20260905/` er tilsvarende beholdt kun
> som historisk referanse, ikke som autoritativ kandidat.

Fra: Claude, 2026-09-05. Full boks-for-boks-gjennomgang av alle 361 TK-bokser
og 229 RE-bokser fra `FRYSEPORT_VERDIKT_20260821.md`, med seks mulige
beslutninger per boks, naboframe-bruk der nødvendig, uavhengig
kontraverifisering, og en ny avledet kandidat kjørt gjennom fryseport-
simulatoren. Branch `claude/dazzling-faraday-NQNew`, HEAD `419aee69`
(gjennomgangen er ikke committet).

## Kortversjonen

**TK kollapser fullstendig ved gjennomgang: 361 → 7 brukbare bokser.**
**RE holder seg langt bedre: 229 → 102 brukbare bokser**, men datasettet som
helhet **består verken den mekaniske eller den semantiske fryseporten** —
og bør ikke fryses eller trenes på.

| | før (FRYSEPORT_VERDIKT) | etter denne gjennomgangen |
|---|---:|---:|
| TK (stikkledning) | 361 bokser / 134 grupper | **7 bokser** (5 KEEP + 2 ADJUST) |
| RE (retningsendring) | 229 bokser / 131 grupper | **102 bokser** (KEEP) + 1 ny TK (reklassifisert) |
| RB (rørbrudd) | 0 | 0 |
| FS (forskjøvet skjøt) | 0 | 1 (reklassifisert fra RE, **utenfor aktiv taksonomi**, ikke i kandidaten) |
| Bekreftede negative | 837 (`YOLO_normaler_godkjent`) | 987 (837 uendret + 150 nye fra NO_FINDING) |
| Klasseforhold FP | 1,58:1 | **12,75:1** |

## Metode

1. Hver av 361 TK- og 229 RE-boksene ble rendret enkeltvis (full ramme + zoom
   med kandidatboksen tegnet inn) og lagt i batcher på 12.
2. Én agent vurderte hver boks og satte én av seks beslutninger: **KEEP**
   (riktig som den er), **ADJUST** (ekte funn, men boksen måtte rettes —
   eksakte nye YOLO-koordinater oppgitt), **RECLASSIFY** (ekte funn, men
   feil klasse), **EXCLUDE** (bildet for uklart til å avgjøre — aldri
   automatisk negativt), **NO_FINDING** (tydelig bilde, trygt ingen
   observasjon), **USER_REVIEW** (genuint tvetydig, må avgjøres av et
   menneske).
3. Naboframes (andre bilder fra samme inspeksjonsgruppe/kilde — ikke
   garantert tidsmessig nabo, se Antakelser) ble brukt der hovedbildet alene
   ikke ga nok kontekst.
4. Alle KEEP/ADJUST/RECLASSIFY-beslutninger ble kontraverifisert av en andre,
   uavhengig, bevisst skeptisk agent som fikk i oppdrag å AVKREFTE
   beslutningen. Ved avkreftelse ble boksen nedgradert til NO_FINDING.
5. Etterpå kjørte jeg fire automatiske kontroller på hele det sammenstilte
   resultatet (se under), bygget en ny avledet kandidat under
   `training_run/reviewed_candidate_v1_20260905/` (rører ingen originalkilde),
   og kjørte `training/simulate_freeze_gate.py`-logikken direkte mot den,
   med frø 42 og frøsveip 0:1000.

**Viktig metodeforbehold:** gjennomgangen ble utført i to omganger av to
uavhengige kjøringer. Den første (alle 31 TK-batcher og RE-batch 00–12, 517
av 590 rader) satte `verify_verdict = CONFIRM` på **100 % av alle rader**,
inkludert EXCLUDE/NO_FINDING/USER_REVIEW-rader som aldri skulle vært
verifisert i utgangspunktet. En kontroll som aldri avkrefter noe er ikke et
troverdig uavhengig sjekk. Den andre kjøringen (RE-batch 13–18, 73 rader)
verifiserte kun KEEP/ADJUST/RECLASSIFY og ga reell uenighet: 33 av 142
verifiserte positive beslutninger (23 %) ble avkreftet. **De 7 TK-boksene og
brorparten av de 102 RE-boksene er derfor ikke reelt kontraverifisert** —
bare selvbekreftet. Se anbefaling 1 under.

## De fire automatiske kontrollene

| kontroll | resultat |
|---|---|
| Kryssklassekonsistens (TK vs. RE-boks med IoU > 0,5 og ulik klasse på samme bilde) | 0 konflikter |
| Duplikatkontroll (SHA-256 på tvers av hele kandidaten, positive + negative) | 0 duplikater |
| Geometrikontroll (samme `box_passes_gate` som selve porten) | 3 KEEP-bokser (RE) falt på grensen etter avrunding til 6 desimaler i CSV-mellomlaget og ble nedgradert til USER_REVIEW — reell geometri er trolig gyldig, men bør sjekkes uten avrundingstap |
| Inspeksjonsbasert lekkasjekontroll (hver gruppe → nøyaktig én split, deterministisk på gruppenavn) | 0 feilformede gruppenavn; ingen lekkasje mulig ved konstruksjon |

To RECLASSIFY-forslag med `new_class = "annet"` (uspesifisert) kunne ikke
gjøres om til en konkret label og ble automatisk satt til USER_REVIEW.

## Fryseportverdikt — MEKANISK

**IKKE BESTÅTT. 0 av 1000 frø består** (frø 42 og hele sveipet 0:1000).

```
stikkledning: 8 bokser (krav: ≥ 20)
klasseforhold: 12,75:1 (krav: ≤ 3:1)
val-splitten mangler stikkledning helt (krav: hver klasse i hver split)
```

Splitten ved frø 42:

| split | bilder | grupper | negative | TK | RE |
|---|---:|---:|---:|---:|---:|
| train | 751 | 302 | 671 | 7 | 73 |
| val | 207 | 81 | 190 | 0 | 17 |
| test | 139 | 48 | 126 | 1 | 12 |

RE isolert (102 bokser, mange grupper) ville trolig ryddig bestått sitt eget
antallskrav — det er TK som drar hele den felles FP-porten ned, fordi
`fp-tk-re-v1` krever begge klassene sammen med samme ratio- og
splitt-regler. Det finnes ingen mekanisme i dagens kontrakt for å fryse RE
alene.

## Fryseportverdikt — SEMANTISK

**Datasettet skal IKKE fryses, og det skal IKKE trenes på TK i sin
nåværende form.** Dette er en skjerpelse av `FRYSEPORT_VERDIKT_20260821.md`,
ikke en oppmykning:

- Den forrige porten besto *mekanisk* på 361 TK-bokser og advarte om at
  fasiten trolig var ubrukelig. Denne gjennomgangen bekrefter det presist:
  **354 av 361 TK-bokser (98 %) var enten uklare (147), beviselig uten
  tilkobling (148), eller tvetydige (59)**. Bare 7 overlevde som reelle,
  brukbare TK-observasjoner — under halvparten av minstekravet på 20, og
  spredt over trolig 7 eller færre uavhengige grupper (langt under
  gruppekravet som ligger implisitt i splitt-logikken).
- RE er i en helt annen situasjon: 102 av 229 bokser (45 %) er reelle
  retningsendringer med god geometri. Dette er et brukbart fundament, men
  det er RE alene, og gjeldende taksonomikontrakt lar ikke RE fryses uten
  TK.
- Selv om TK hadde nådd 20 bokser i dag, ville jeg likevel frarådet å stole
  på tallet: verifiseringen av de 7 TK-boksene kommer fra samme kjøring som
  ga 100 % CONFIRM på 361 av 361 rader (se metodeforbehold over) — det er
  ikke en reell andrevurdering.
- Konklusjon: prosjektet har nå en **troverdig, om enn liten, RE-fasit**
  (102 bokser) og **praktisk talt ingen TK-fasit** (7 uverifiserte bokser).
  TK-innsamlingen må starte tilnærmet på nytt med et klart kriterium (en
  synlig, avgrenset åpning i rørveggen med kant/leppe — ikke skygge,
  korrosjon eller kantberøring), ikke ved å samle inn flere bokser av samme
  type som nettopp ble forkastet.

## Antall (boks-nivå, etter kryss-sjekker)

| Klasse | KEEP | ADJUST | RECLASSIFY (inn) | EXCLUDE | NO_FINDING | USER_REVIEW | Sum vurdert |
|---|---:|---:|---:|---:|---:|---:|---:|
| TK (stikkledning) | 5 | 2 | 1 (fra RE) | 147 | 148 | 59 | 361 |
| RE (retningsendring) | 102 | 0 | 0 | 55 | 42 | 28 | 229 |
| RB (rørbrudd) | – | – | 0 | – | – | – | 0 |
| FS (forskjøvet skjøt) | – | – | 1 (fra RE, **utenfor** fp-tk-re-v1, ikke i kandidaten) | – | – | – | – |

- **I kandidaten (fp-tk-re-v1):** 8 stikkledning-bokser (7 TK-boks + 1
  RE→TK-reklassifisering), 102 retningsendring-bokser.
- **Bekreftede negative i kandidaten:** 987 (837 fra `YOLO_normaler_godkjent`,
  uendret; 150 nye bilder der ALLE kandidatbokser på bildet endte på
  NO_FINDING).
- **Ekskludert (bildekvalitet, aldri automatisk negativt):** 202 bokser
  (147 TK + 55 RE), fordelt på 166 unike bilder der *alle* bokser på bildet
  endte EXCLUDE.
- **Trenger brukeravgjørelse (USER_REVIEW):** 87 bokser (59 TK + 28 RE,
  inkludert 2 RECLASSIFY med uspesifisert `new_class="annet"` og 3
  RE-KEEP-bokser som falt på geometrigrensen etter avrunding), fordelt på 86
  unike bilder.
- Full liste med begrunnelse per rad:
  `training_run/reviewed_candidate_v1_20260905/needs_user_decision.csv`
  (304 rader) og `.codex_review/tk_re_full_review_user_decisions_20260905.csv`.

## Antakelser

1. **Naboframes = andre bilder fra samme inspeksjonsgruppe/kilde**, ikke
   garantert tidsmessig nabo. Filnavn i kildene er innholds-hash-baserte
   (`AMxxxx_<hash1>_<hash2>.jpg`), ikke sekvensnummererte, så det finnes
   ingen måte å finne det faktisk tidsmessig nærmeste bildet uten å gå via
   original video og tidsstempel. Dette er en beste-innsats-tilnærming.
2. **NO_FINDING på en boks ≠ automatisk negativt bilde.** Et bilde ble bare
   telt som bekreftet negativ når *alle* kandidatbokser på det bildet endte
   NO_FINDING. Et bilde med blandede utfall (f.eks. én NO_FINDING og én
   USER_REVIEW) telles ikke som negativ og er ikke i kandidaten.
3. **RECLASSIFY til `rorbrudd`/`skjot_forsk` er utenfor aktiv taksonomi**
   (`fp-tk-re-v1` har bare stikkledning/retningsendring). Slike bokser er
   tatt ut av kandidaten og rapportert separat, ikke stille droppet eller
   feilaktig telt som TK/RE.
4. **`YOLO_normaler_godkjent` er gjenbrukt uendret** som bekreftede negative
   uten ny gjennomgang denne runden — samme antakelse som i
   `FRYSEPORT_VERDIKT_20260821.md`, fortsatt ikke eksplisitt re-bekreftet.
5. **Avkreftet verifisering → NO_FINDING**, ikke USER_REVIEW. Valgt fordi
   prosjektets historikk viser sterk skjevhet mot falske positiver; en
   avkreftet boks regnes som "trolig ikke et funn" heller enn "trenger
   menneske". Dette er en judgment call — hvis dere heller vil ha avkreftede
   positive til USER_REVIEW i stedet for NO_FINDING, er det en enkel endring
   i `training/build_reviewed_candidate.py`.
6. **Geometrisk grensetilfelle → USER_REVIEW, ikke automatisk godkjent.** Tre
   RE-bokser som lå nøyaktig på bildekanten falt utenfor gaten kun pga.
   avrunding til 6 desimaler i CSV-mellomlaget. De er ikke reddet automatisk
   — se punkt 4 i Antakelser/anbefalinger.
7. **`ZAP-0099#M1`** sitt kildebilde finnes ikke på disk
   (`zapit_bilder/images/#AM1804_...__3108aab31b__midt.jpg`). Satt til
   USER_REVIEW/MISSING_SOURCE, ikke slettet og ikke tolket som negativ.

## Anbefalinger (prioritert)

1. **Reverifiser de 7 TK-boksene og RE-batch 00–12 (≈90 KEEP) med en genuint
   uavhengig agent** — den opprinnelige "kontraverifiseringen" for disse var
   ikke reell (100 % CONFIRM-rate, se metodeforbehold). RE-batch 13–18 (73
   rader) har allerede reell verifisering og trenger det ikke på nytt.
2. **Ikke tren på TK.** Selv i beste fall (alle 7 bekreftet) er det under
   halvparten av minstekravet. Ny innsamling bør bruke et strengere,
   eksplisitt kriterium for hva som er en TK (se semantisk verdikt).
3. **RE kan bli fryse-klar alene** hvis taksonomikontrakten endres til å
   tillate at RE evalueres uavhengig av TK, ELLER hvis TK-innsamlingen tar
   igjen RE. Dette er en produktbeslutning, ikke noe jeg har endret.
4. **Gå gjennom `needs_user_decision.csv`** (304 rader) — spesielt de 3
   RE-boksene med geometrisk grensetilfelle (lett å avklare manuelt) og de 2
   RECLASSIFY-radene med `new_class="annet"` (trenger et menneske til å si
   hva boksen faktisk viser).
5. **Bekreft `YOLO_normaler_godkjent` eksplisitt** som godkjente negative,
   uavhengig av denne gjennomgangen (uendret anbefaling fra
   `FRYSEPORT_VERDIKT_20260821.md`).

## Endrede/nye filer

- `training/dump_tk_boxes_for_review.py`, `training/render_tk_full_review.py`,
  `training/attach_neighbor_frames.py`, `training/build_full_review_batches.py`
  — uttrekk, rendering og batching av kandidatboksene (kjørt tidligere denne
  økten).
- `training/build_reviewed_candidate.py` — ny: konsoliderer seks-tilstands-
  gjennomgangen, kjører de fire kontrollene, bygger den avledede kandidaten
  og evaluerer fryseporten.
- `.codex_review/tk_full_review_20260903/results_v2/batch_00..30.json` (TK,
  31 filer) og `.codex_review/re_full_review_20260904/results_v2/batch_00..18.json`
  + `zap_0099_missing_source.json` (RE, 20 filer) — rå gjennomgangsresultater,
  ett per batch.
- `.codex_review/tk_full_review_20260903/results_v2/_all_rows.json`,
  `.codex_review/re_full_review_20260904/results_v2/_all_rows.json` —
  sammenslåtte, validerte radlister.
- `.codex_review/tk_re_full_review_user_decisions_20260905.csv` og
  `training_run/reviewed_candidate_v1_20260905/needs_user_decision.csv` —
  alt som trenger brukeravgjørelse.
- `training_run/reviewed_candidate_v1_20260905/` (ny mappe, rører ingen
  originalkilde) — `manifest.json`, `labels/*.txt` (YOLO-format,
  0=stikkledning/1=retningsendring), `review_audit.json`,
  `freeze_gate_result.json`.
- `.codex_review/reviewed_candidate_freeze_gate_result_20260905.json` —
  full maskinlesbar utskrift av fryseport-kjøringen.

Ingen av de CLAUDE.md-låste filene er rørt. Ingen trening startet, ingen
modell aktivert, ingen ekte databaseimport kjørt — fryseporten er reprodusert
offline med samme metode som `simulate_freeze_gate.py`.

## Tester og resultater

- Strukturvalidering av alle 31 TK- og 20 RE-resultatfiler: parses,
  review_id unike og identiske med kilde-CSV, radantall stemmer — **bestått**
  (2 filer, `batch_16.json`/`batch_18.json`, hadde en avsluttende
  `</content>`-hale fra skriveagenten; rettet ved å trimme til siste gyldige
  `}` og validere på nytt).
- Kryssklasse-, duplikat-, geometri- og lekkasjekontroll: se tabell over.
- Fryseportsimulering, frø 42 + sveip 0:1000: se mekanisk verdikt over.

