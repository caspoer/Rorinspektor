# Oppdrag til Claude Code — avsluttende integritets-, personvern- og commit-runde

Repo: `D:\rorinspektor`
Skrevet 06.09.2026. Punkt 1 er **forhåndsverifisert** mot filene på disk (se
«Verifiserte fakta»); resten skal du verifisere selv.

---

## Hardt regelverk for hele økten

- **Ingen trening, modellaktivering eller databaseimport.** Fryseporten står på
  FAIL (0/1000 frø). Den porten er hele grunnen til at dette er en
  dokumentasjons- og integritetsrunde, ikke en treningsrunde.
- **Ingen push.** Én lokal commit, ikke mer.
- **Ingen destruktiv git-operasjon.** Ikke `reset --hard`, `checkout --` på
  sporede endringer, `clean`, `rebase`, `filter-branch`.
- **Ikke overskriv eksisterende kilder.** `_all_rows.json` og
  `batch_06_supplement.json` skal stå urørt.
- **Ikke gjør mer visuell TK-/RE-vurdering.** Reverifiseringen er ferdig.
- **Ikke utvid scope.** Feiler noe utenfor denne endringen, rapporter det
  separat i stedet for å reparere det.
- Bruk **eksplisitt `git add <fil>`**. Aldri `git add .` eller `git add -A`.

---

## Verifiserte fakta (kontrollert 06.09.2026 — bruk som fasit)

Disse er lest direkte fra filene. Assert mot dem; avvik betyr at noe har
endret seg siden, og da skal du stoppe og rapportere, ikke tilpasse deg.

### Filstruktur

| Fil | Type | Rader |
|---|---|---|
| `reverify_20260905/_all_rows.json` | flat JSON-**liste** | **120** |
| `reverify_20260905/results/batch_06_supplement.json` | JSON-**objekt** med nøkler `review, batch, source_csv, reviewed_at, n_rows, rows` | **1** (under `rows`) |

Merk asymmetrien: hovedfila er en liste, supplementet er et objekt. Les
supplementet som `data["rows"]`.

### Feltnavn — én korreksjon mot den opprinnelige bestillingen

Radene har **ikke** noe felt som heter `decision`. Beslutningen ligger i
**`verdict`**. Teller du på `decision` får du 121 × `None` og en tom
beslutningstelling som ser ut som en gyldig rapport. Bruk `verdict`.

Fullt feltsett, identisk i alle 121 rader:

```
run  review_id  group  origin  verdict  class_correct
geometry_correct  new_bbox  needs_temporal_context  reason
```

### Hvorfor supplementfilen finnes

`batch_06.json` har **10** rader. Alle andre batch-filer har **11**
(batch_00–05, 07–10). Batch 06 manglet altså én rad, og
`batch_06_supplement.json` tilfører den. Raden er:

- `run = "RE"`
- `review_id = "AM3685_a994f952_2d5b0f75#B1"`
- `group = "AM3685"`
- `verdict = "KEEP"`

Den finnes ikke i `_all_rows.json` — null overlapp mellom de to filene.

### Tellinger som skal reproduseres

| Størrelse | Verdi |
|---|---|
| Hovedrader | 120 |
| Supplementrader | 1 |
| Konsolidert | **121** |
| Unike `(run, review_id)` | **121** |
| Duplikate sammensatte identiteter | **0** |
| Rader med manglende obligatoriske felt | **0** |
| ADJUST uten gyldig `new_bbox{cx,cy,w,h}` | **0** |

Verdict-fordeling over alle 121:

| verdict | antall |
|---|---|
| USER_REVIEW | 70 |
| KEEP | 45 |
| ADJUST | 6 |

Per run:

| run | KEEP | ADJUST | USER_REVIEW | sum | treningsklar (KEEP+ADJUST) |
|---|---:|---:|---:|---:|---:|
| TK | 1 | 2 | 4 | 7 | **3** |
| RE | 44 | 4 | 66 | 114 | **48** |

**Kryssjekk som må gå opp:** KEEP 45 + ADJUST 6 = 51 = 3 TK + 48 RE. Dette er
den samme «treningsklare fasiten» som står i oppdraget. Går den ikke opp, har
du lest feil felt eller feil fil.

### Sporbarhet

Alle 120 hovedrader lar seg spore entydig tilbake til en `results/batch_XX.json`
på `(run, review_id)`. Null usporede, null identiteter som finnes i flere
batch-filer. Provenance kan altså **utledes**, den trenger ikke gjettes.

### SHA-256 på kildene (før konsolidering)

```
_all_rows.json                131417e6c21bd3afbd2ae5f926d0bdc1da5fe42236bafe1fdd34d2500e13d8b8
results/batch_06_supplement.json  fedb60944061e3f4569f1991098e63fbe4f80363aaefebe43d5491b0d3f8559c
```

Stemmer ikke disse når du starter, er filene endret etter 06.09 — stopp og si fra.

---

## Oppgave 1 — Konsolider 121 reverifiseringer

Lag `.codex_review/reverify_20260905/_all_rows_121.json`.

Krav:
- Nøyaktig 121 rader, nøyaktig 121 unike `(run, review_id)`, 0 duplikater.
- Alle obligatoriske felt til stede i hver rad.
- Hver `verdict == "ADJUST"` har `new_bbox` som objekt med `cx, cy, w, h`.
- Hver rad får et provenance-felt (f.eks. `_source_file`) som sier hvilken
  fil den kom fra — utledet på `(run, review_id)` mot `results/batch_*.json`,
  ikke gjettet. Supplementraden merkes `batch_06_supplement.json`.
- Deterministisk sortering (f.eks. på `run`, så `review_id`), så fila kan
  regenereres bit-identisk.
- `_all_rows.json` og `batch_06_supplement.json` skal ikke endres.

Lag også `.codex_review/reverify_20260905/integrity_report.json` med:
hovedrader 120, supplementrader 1, konsolidert 121, unike sammensatte
identiteter 121, duplikater 0, manglende obligatoriske felt 0,
verdict-tellinger, SHA-256 av `_all_rows_121.json`, og `overall_ok`.

Rett opp rapporttekst som gir inntrykk av at `_all_rows.json` alene har 121
rader. Den har 120.

---

## Oppgave 2 — Kontroller kandidat-v2

`training_run/reviewed_candidate_v2_20260905/`

Bevis maskinelt, ikke ved øyemål:

- manifestet kan parses; alle manifest-stems er unike
- antall label-filer er eksakt lik antall manifestposter som skal ha label
- settet av label-stems er eksakt lik forventet sett fra manifestet
- ingen stale label fra kandidat-v1
- `AM6560_95f5e6de_86238fbf.txt` finnes **ikke** som fp-tk-re-v1-label
- ingen klasse-ID utenfor aktiv taksonomi
- ingen `USER_REVIEW` eller `EXCLUDE` er med som treningsdata
- ingen `CANDIDATE_NEGATIVE` eller `UNVERIFIED_NEGATIVE_CANDIDATE` telles som
  `CONFIRMED_NEGATIVE`; `confirmedNegatives == 0`
- klasseantall **3 TK / 48 RE** (skal matche tabellen over)
- alle positive bokser passerer fullpresisjonsgeometrien
  (`training/full_precision_bbox.py`)
- ingen kildebilde mangler for manifestposter
- ingen SHA-256-duplikater, ingen gruppelekasje
- kandidatfingerprint/SHA-256 dokumentert
- fryseporten feiler for frø 42 **og** hele sveipet 0:1000

Består kandidat-v2 alt dette: **ikke bygg den på nytt.** Består den ikke: bygg
kandidat-v3 i en ny, tom mappe. Ikke overskriv v2.

---

## Oppgave 3 — Verifiser reviewkøene

```
.codex_review/tk_re_postcheck_user_review_20260905.csv
.codex_review/tk_re_postcheck_candidate_negative_20260905.csv
.codex_review/tk_re_postcheck_queue_summary_20260905.json
```

**USER_REVIEW:** 180 rader — TK 63, RE 117. Årsaker: OTHER 87,
TEMPORAL_CONTEXT_NEEDED 64, VERIFY_DISAGREEMENT 28, MISSING_SOURCE 1.
Bare `post_check_decision=USER_REVIEW`; ingen EXCLUDE/NO_FINDING/KEEP/ADJUST.
Unik `(run, review_id)`.

**Kandidatnegative:** 117 unike stems — TK 113, RE 4. Status
`CANDIDATE_NEGATIVE`, `confirmed_negative_count=0`. Ingen rad skal omtales som
hard negativ eller bekreftet negativ.

**ZAP-0099:** finnes i USER_REVIEW med årsak `MISSING_SOURCE`; er **ikke** i
kandidatnegative og **ikke** i treningskandidaten.

Merk at de 180 USER_REVIEW her er en annen populasjon enn de 70 USER_REVIEW i
reverifiseringen. Ikke bland dem.

---

## Oppgave 4 — Personvernkontroll

`.codex_review/sanitized_delivery_20260905/`

Skal ikke inneholde: absolutte Windows-stier (`D:\`, `C:\`, `F:\`), kundenavn,
gatenavn, adresser, originale kildefilnavn med adresse, `source_path` eller
`image_path` som peker på lokale originaler, eller lokal mapping mellom
pseudonym og original kilde.

Kjør eksplisitte søk etter: stasjonsbokstav+kolon+backslash, `gate`/`gata`/
`veien` etterfulgt av tall, `adresse`, `source_path`, `image_path`, og
Zapit-mønsteret `#AM` med adresseledd. **Vurder treff manuelt.** Null treff på
ett regulært uttrykk er ikke bevis.

Vær særlig oppmerksom på `.codex_review/path_pseudonym_map_20260905.local`
(104 kB). Den skal:
- beholde `.local`-suffikset eller ligge i en git-ignorert mappe
- ikke stages, ikke committes
- **ikke** være kopiert inn i `sanitized_delivery_20260905/`

Bekreft det siste ved å sammenligne innhold, ikke bare filnavn.

Skriv `.codex_review/sanitized_delivery_20260905/PRIVACY_CHECK.md` med **kun
kategorier og antall** — ikke gjengi sensitive strenger.

---

## Oppgave 5 — Oppdater dokumentasjon

`.codex_review/TK_RE_FASIT_VERDIKT_20260905_v2.md` (kun v2, ikke v1-historikken):
`_all_rows.json` hadde 120 rader; `batch_06_supplement.json` tilfører rad 121;
`_all_rows_121.json` er den nye autoritative konsolideringen; treningsklar
fasit 3 TK / 48 RE; 180 USER_REVIEW; 117 CANDIDATE_NEGATIVE; 837
UNVERIFIED_NEGATIVE_CANDIDATE; 0 CONFIRMED_NEGATIVE; fryseport FAIL; ingen
trening tillatt.

`.codex_review/FASIT_REVIEW_PROGRESS.md`: merk som historisk progresslogg. Rå
TK og RE ferdig, reverifisering 121/121 ferdig, kandidat-v2 bygget, fryseport
FAIL, gjenstående arbeid krever Casper/originalvideo eller ny datainnsamling.
**Lukk gamle avkrysningsbokser** som antyder at RE-batcher fortsatt mangler.

---

## Oppgave 6 — Tester

1. Syntakskontroll: `build_reviewed_candidate_v2.py`, `export_review_queues.py`,
   `full_precision_bbox.py`, `sanitize_for_delivery.py`,
   `validate_review_batches.py` (alle under `training/`).
2. `training/tests/test_build_reviewed_candidate_v2.py`
3. `training/tests/test_build_reviewed_candidate_v2_integration.py`
4. Øvrig Python-testsamling som kan kjøres i prosjektets venv.
5. `npm run lint`
6. `npm run build`
7. `node --test`

Kjent tilstand fra en tidligere kjøring i skysandkasse (Python 3.11, uten
prosjektets venv): alle 12 testfilene under `training/tests/` som fantes
20.08 passerte, 0 feil. `test_build_reviewed_candidate_v2*.py` var ikke med
den gangen og er ikke kjørt av meg.

Feiler noe på en kjent, allerede dokumentert testfeil utenfor denne
endringen: rapporter separat, ikke skjul den, ikke reparer urelatert kode.

---

## Oppgave 7 — Commit-scope

Vis staged fil-liste og kjør personvernkontroll **før** commit.

Commit disse (kode og tester):
```
training/build_reviewed_candidate_v2.py
training/export_review_queues.py
training/full_precision_bbox.py
training/sanitize_for_delivery.py
training/tests/test_build_reviewed_candidate_v2.py
training/tests/test_build_reviewed_candidate_v2_integration.py
```

Vurder i tillegg, kun hvis personvernkontrollen består:
```
.codex_review/TK_RE_FASIT_VERDIKT_20260905_v2.md
.codex_review/YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md
.codex_review/sanitized_delivery_20260905/PRIVACY_CHECK.md
små personvernrensede sammendrag fra sanitized_delivery
```

**Ikke commit:** `tk_full_review_20260903/`, `re_full_review_20260904/`,
`reverify_20260905/results/`, rå batcher eller rendere,
`validation_20260905/_all_rows_composite.json`, rå user-review-CSV eller
candidate-negative-CSV med lokale stier, `training_run/`, kandidat-v1 og -v2,
lokale mappingfiler, filer med absolutte kundestier,
`training/build_reviewed_candidate.py` (v1), historisk v1-verdikt.

Før commit:
```
git diff --cached --check
git diff --cached --stat
git diff --cached
```

Er alt grønt, én lokal commit:

```
Korriger og test TK RE kandidatbyggeren
```

Ikke push.

---

## Oppgave 8 — Sluttrapport

Rapporter: commit-ID (hvis commit ble laget); eksakt liste over committede
filer; eksakt liste over filer som fortsatt er usporet og hvorfor; alle tester
og resultater; kandidat-v2-integritetsresultat; reverifisering 121/121 med
SHA-256; USER_REVIEW 180 med årsaksfordeling; CANDIDATE_NEGATIVE 117;
UNVERIFIED_NEGATIVE_CANDIDATE 837; CONFIRMED_NEGATIVE 0; treningsklar fasit
3 TK / 48 RE; fryseport FAIL 0/1000; personvernkontrollresultat; spørsmål som
fortsatt krever Casper; og eksplisitt bekreftelse på at ingen trening,
modellaktivering, databaseimport, push, endring av originalkilder eller
destruktiv git-operasjon ble utført.

---

## Stoppbetingelser

Ikke commit hvis:
- personvernkontrollen finner sensitiv informasjon i staged filer
- en test for den nye kandidatbyggeren feiler
- manifest- og label-stems ikke er identiske
- konsolideringen ikke gir nøyaktig 121 unike `(run, review_id)`
- reviewkøtallene ikke stemmer
- kandidat-v2 teller noen ubekreftet negativ som bekreftet
- commit ville krevd en CLAUDE.md-låst fil
- SHA-256 på de to kildefilene ikke matcher verdiene over

Ved stopp: behold arbeidet **usporet**, rapporter nøyaktig hva som feilet, og
ikke tving gjennom commit.
