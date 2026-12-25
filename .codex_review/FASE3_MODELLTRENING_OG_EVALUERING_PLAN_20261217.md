# Modelltrening og evaluering (ML): plan (17.12.2026)

Skrevet av Claude etter Caspers føring 17.12.2026: YOLO, Qwen-VLM og OCR skal kombineres slik at
hver komponent gjør det den er best på, og modelltrening krever Caspers godkjenning etter at
kontrollportene er bestått.

Caspers melding kalte dette «Fase 3». Nummeret er tatt ut av tittelen fordi «fase 3» betyr noe
annet i to andre planer (avsnitt 7.1, beslutning 15). Filnavnet er beholdt, så lenker og
henvisninger fortsatt virker.

Ingen trening er startet. Ingen data på Caspers PC er lest. Avsnitt 0–6 bygger bare på kode,
dokumenter og tellefiler i git. Avsnitt 7 bygger i tillegg på ett Google-dokument og ett
review-ark fra Caspers Google Drive, lest 17.12.2026.

Filer og tall gjelder `claude/kind-allen-mhgaw9` (commit `041356e`) når ikke annet står. Den grenen
er langt foran default-grenen for ML-arbeidet.

## 0. Utgangspunkt (fakta fra git)

| Tema | Status | Kilde |
|---|---|---|
| Aktiv taksonomi | `fp-tk-re-v1`: 0 = stikkledning (TK), 1 = retningsendring (RE). `pipe-findings-v2-draft` legger til RB og FS. | `server/dataset_taxonomies.json` |
| Frysepolicy | ≥ 20 bokser per klasse, klasseforhold ≤ 3, ≥ 20 bekreftede negative, hver klasse og negative i hver split | samme |
| Split | `sha256(f"{seed}:{group}") % 100`: < 70 trening, < 85 validering, ellers test | `training/simulate_freeze_gate.py` |
| Siste tellinger i git | 3 TK og 48 RE treningsklare, 0 bekreftede negative, fryseport FAIL (0 av 1000 frø) | `.codex_review/STATUS_CLAUDE_20261113.md` |
| Snapshot 29.11. | 134 bilder (90/20/24), bare TK og RE, 2 RE-positive testbilder, ingen bilder med både TK og RE | `experiments/ml002_transfer_learning/TEKNISK_GJENNOMGANG_OG_PLAN.md` |
| ML-009.2 | Første kjøring på ekte data 17.12.: 12 automatiske porter bestått, 2 manuelle venter. 12 OCR-godkjente rader. 18 av 33 rapporter fant ingen video. | `.codex_review/ML009_2_LOKAL_VALIDERING_20261217.md` |
| Detektorevaluering | Terskel velges bare på validering. Test evalueres én gang etterpå. IoU 0,5, per klasse TP/FP/FN/presisjon/recall/F1, makro-F1. Bom klassifiseres som `no_response`, `wrong_structure`, `localization_error` eller `low_confidence`. | `server/candidate_evaluation.py` |
| Modellaktivering i appen | Fire manuelle godkjenninger, den siste er «kandidaten erstatter dagens operasjonelle modell» | `src/lib/modelRegistry.js` |
| OCR | Tesseract leser meter, dato, tid, kamerarotasjon (`°r`) og fall (`°n`) fra DVR-overlegget. `klokke_fra_boks` regner klokkeslett fra boks og rotasjon. | `training/overlegg.py` |
| VLM | Qwen2.5-VL-3B med to LoRA-adaptere: Task A (observasjoner per bilde) og Task B (rapporttekst) | `vlm_server/main.py` |
| Fart | VLM 3,7 s per bilde (målt), beste måling 0,7 s. YOLOv8n ca. 0,01 s (ikke merket som målt). | `training/PLAN.md` (17.08.2026) |

Ukjent for meg: tellingene på Caspers PC etter 29.11., og om Task A er evaluert på testsettet.
Jeg har ikke funnet testtall for Task A i git.

## 1. Rollefordeling: hver komponent gjør det den er best på

| Komponent | Oppgave | Hvorfor | Hva den ikke gjør |
|---|---|---|---|
| **OCR** | Meter, dato, tid, rotasjon og fall fra overlegget | Tallene står i bildet. Å lese dem er deterministisk og kan kontrolleres mot rapporten. | Gjetter ikke. Uleselig overlegg går til manuell kø, som i ML-009. |
| **YOLO** | Finne og lokalisere TK og RE (senere RB og FS) i hver frame | Rask nok til å gå gjennom hele videoen. Gir boks, som trengs for klokkeslett. | Skriver ikke tekst og vurderer ikke grad. |
| **Geometri og regler** | Klokkeslett fra boks og rotasjon, sammenslåing av samme funn over flere frames, faglig betegnelse (`wrc_classes.py`) og tiltak (`training/tiltak.py`) | Ren beregning og oppslag gir samme svar hver gang. | |
| **Qwen-VLM** | Rapportutkast (Task B) fra strukturerte, godkjente funn. Mulig: andre vurdering av et lite utvalg frames som YOLO har funnet. | Språk og helhetsvurdering. For treg til å gå gjennom hver frame. | Er ikke primær detektor. Skriver ikke posisjon eller klokkeslett selv. |
| **Operatør** | Godkjenner funn og rapport. Korreksjoner blir nye etiketter. | Ansvaret for rapporten ligger hos et menneske. | |

Om VLM-ens andre vurdering skal brukes, er en hypotese som avgjøres i steg 4: den tas bare i bruk hvis
den øker presisjonen uten å senke recall på samme frosne testsett.

Integrasjonen i appen (`src/lib/ai.js` velger i dag én leverandør) er Codex' område, og
`src/lib/yolo.js` er låst. Denne planen måler komponentene. Selve kombineringen i appen kommer etter at
målingene viser hva som virker.

## 2. De sju stegene

### Steg 1 – større, manuelt verifisert datasett

- Kilder: vurderingskøen i appen, TK-kandidater fra rapporter forankret i video (ML-009 og ML-009.2),
  og kandidatnegative.
- Regel: bare `CONFIRMED_NEGATIVE` teller som negativ. Uklart bilde blir `EXCLUDE`. Umerket bilde er
  aldri negativt (CLAUDE.md).
- Mål: frysepolicyen over er et minimum for å fryse, ikke nok for et testtall man kan stole på (se
  steg 5). Vedtatt mål: minst 25 positive per klasse i testsettet, fra minst 10 ulike inspeksjoner.
  **For første modell (`fp-tk-v1`): minst 30 TK fra minst 10 ulike adressegrupper (beslutning 10).**
- TK-negative i `fp-tk-v1`: negative under `fp-tk-re-v1`, og bilder med bare RE som er registrert
  som vurdert for TK. Andre bilder med bare RE blir `uavklart_for_TK` (beslutning 9).
- Hvem: Casper vurderer. Claude lager køer, kontaktark og forslag.

### Steg 2 – kontroll av etiketter, klassebalanse og duplikater

Verktøy som finnes: `training/audit_dataset.py`, `training/audit_cross_source_duplicates.py`,
`training/check_val_contamination.py`, `training/full_precision_bbox.py`,
`training/verify_candidate_v2.py`. `yolo_trainer/dataset.py` nekter dessuten å bygge datasett med
duplikate bilder på tvers av videoer (commit `2ed9438`).

Ut av steget: én rapport med antall TK, RE, RB, FS, negative, ekskluderte og uavklarte, klasseforhold,
duplikatpar (SHA-256 og nær-duplikater) og bokser som bryter TK/RE-reglene.

### Steg 3 – frys en lekkasjekontrollert split

- Split per gruppe, aldri per bilde. Grupper som deler video (`videoSha256`) skal slås sammen før
  split. Det er planlagt i ML-009.2-unntaket for Codex i AGENTS.md, ikke gjort ennå.
- **For `fp-tk-v1`: gruppen er en pseudonymisert adressegruppe (beslutning 11)**, slik at ingen rør
  deles mellom splittene. Se avsnitt 3.5 i Codex-forslaget. Bilder uten adresse slås først opp i
  den lokale koblingstabellen. Uten treff holdes de utenfor (beslutning 19).
- `training/kildelekkasje.py` kontrollerer lekkasje på tvers av datakilder med union-find over video,
  inspeksjon og bilde-SHA.
- `server/training_contract.py` krever frosset datasett med fingeravtrykk før en treningsoppgave starter.
- Toppsonen med overlegg maskeres, fordi den kan bære informasjon om klasse eller gruppe (ML-002).

### Steg 4 – sammenligne eksisterende og nye modeller

- Grunnlinje: den modellen som er operasjonelt aktiv i appen, evaluert på nytt på det samme frosne
  testsettet. Et gammelt tall fra et annet testsett kan ikke sammenlignes.
- Kandidater: ny YOLO på det frosne settet. Eventuelt YOLO + VLM-andrevurdering (hypotesen i avsnitt 1).
  ML-002/ML-004 (DINOv2 og ResNet-50 på bildenivå) er referanser for klassifisering, ikke detektorer.
- Samme split, samme fingeravtrykk, samme terskelregel (bare validering), samme maskering.
- Verktøy: `training/sammenlign_modeller.py` (17.12.2026). `prediker` lagrer prediksjonene til én
  modell på val og test sammen med modellens SHA-256 og et fingeravtrykk av evalueringsdataene.
  `sammenlign` velger terskel per modell bare på validering, evaluerer test med samme matching som
  `server/candidate_evaluation.py`, og regner parvis bootstrap over inspeksjonsgrupper. Den stopper
  hvis bilde, label eller split er endret etter at prediksjonene ble laget. Den avviser også modeller
  med et annet innebygd klassekart, og manifest der en gruppe står i mer enn én split.
- Verktøyet støtter ennå ikke `fp-tk-v1` (én klasse, uten FP). Det kommer etter at Codex har lagt
  taksonomien inn i `server/dataset_taxonomies.json` (se avsnitt 5).
- `server/candidate_evaluation.py` lagrer bare samletall, ikke prediksjoner per bilde. Derfor lager
  verktøyet egne prediksjonsfiler.

### Steg 5 – presisjon, recall, F1 og feil per klasse

- Per klasse: TP, FP, FN, presisjon, recall og F1 (finnes). Makro-F1 over TK og RE, ikke mikro. FP
  rapporteres i tillegg som `TK ∪ RE`.
- **For `fp-tk-v1`: bare TK.** FP rapporteres ikke (beslutning 7). RE-tallene i datasettet
  (forekomster og antall ulike rør) rapporteres ved siden av (beslutning 12).
- Bomtyper finnes allerede (`wrong_structure` er forveksling TK/RE). Falske alarmer mangler
  tilsvarende inndeling.
- Usikkerhet: med få positive testeksempler sier tallet lite. 95 % Wilson-intervall for recall 0,90:

  | Riktige / positive | Intervall | Bredde |
  |---|---|---|
  | 2 / 2 | 0,34 – 1,00 | 0,66 |
  | 18 / 20 | 0,70 – 0,97 | 0,27 |
  | 27 / 30 | 0,74 – 0,97 | 0,22 |
  | 45 / 50 | 0,79 – 0,96 | 0,17 |

  Intervallene forutsetter uavhengige eksempler. Bilder fra samme inspeksjon er ikke uavhengige, så
  reell usikkerhet er større. Derfor bør usikkerheten regnes med bootstrap over inspeksjoner.

### Steg 6 – test på helt nye inspeksjonsvideoer

- «Helt ny» betyr at verken videoens SHA-256 eller inspeksjonskoden finnes i noen split, kø eller
  stikkprøve. `kildelekkasje.py` og videoidentiteten fra ML-009.2 kan bevise det.
- Settet reserveres før trening og brukes ikke til terskelvalg eller feilsøking underveis.
- Mål per inspeksjon: funn koblet til operatørgodkjent rapport på kode og posisjon ±0,5 m fra OCR
  (samme toleranse som ML-009), falske alarmer per 100 m rør, og andel frames der OCR var uleselig.
- OCR måles for seg: andel meterverdier innenfor ±0,5 m og rotasjoner innenfor en toleranse som må
  avgjøres (beslutning 4), mot manuelt avleste overlegg.

### Steg 7 – erstatt bare ved dokumentert forbedring

En kandidat erstatter dagens modell bare når alt dette er oppfylt:

1. Evaluert på samme frosne testsett og samme sett med nye videoer som grunnlinjen.
2. Makro-F1 er høyere, og den nedre grensen i et 95 % bootstrap-intervall for forskjellen
   (parvis, over inspeksjoner) er over 0.
3. Ingen klasse har lavere recall enn grunnlinjen med mer enn 0,05 (beslutning 3). Et fall på
   nøyaktig 0,05 er lov.
4. Testsettet har minst 25 positive per klasse, fra minst 10 ulike inspeksjoner. For `fp-tk-v1`
   gjelder minst 30 TK fra minst 10 ulike adressegrupper. Ellers er resultatet `ikke_konkluderbar`,
   uansett tall.
5. De fire godkjenningene i appen er gitt.

Punkt 2, 3 og 4 kontrolleres av `training/sammenlign_modeller.py`. Punkt 1 kontrolleres for det frosne
testsettet (fingeravtrykk). Settet med nye videoer (steg 6) er ikke med i verktøyet ennå.

Med dagens datamengde vil punkt 2 sjelden være oppfylt. Det er et ærlig resultat: da er
forbedringen ikke dokumentert.

## 3. Kontrollporter før Claude ber om treningsgodkjenning

| Port | Verktøy | Krav |
|---|---|---|
| Frysepolicy | `simulate_freeze_gate.py` / serverens fryseport | bestått på det faktiske settet |
| Kandidatintegritet | `verify_candidate_v2.py` | alle sjekker PASS, også `no_missing_source_images` |
| Lekkasje | `kildelekkasje.py` med faktisk split | 0 grupper i mer enn én split |
| Proveniens | `training_contract.py` | frosset, fingeravtrykk stemmer |
| Manuelle attesteringer | ML-002-portene | overlegg maskert, fysisk gruppe og hash-semantikk attestert |
| Testsettets størrelse | rapporten fra steg 2 | minst målet i beslutning 1 (`fp-tk-re-v1`) eller 10 (`fp-tk-v1`) |
| Taksonomi og splitt | Caspers godkjenning | `fp-tk-v1`, splitt og krav godkjent (beslutning 13) |
| Nye videoer | manifest fra steg 6 | reservert og bevist utenfor alle splitter |

Når alle er bestått, legger Claude fram en treningsforespørsel med datasettets fingeravtrykk, konfig,
forventet kjøretid og hva som evalueres. **Trening starter bare etter Caspers skriftlige godkjenning.**

## 4. Hvem gjør hva

| Hvem | Oppgaver |
|---|---|
| Casper | Manuell vurdering (steg 1), kjøring på PC-en med data og GPU, godkjenninger |
| Claude | Steg 2 og 3 (analyse og kontroll), evalueringsskripter for steg 4–6, sammenligningsverktøy, treningsforespørsel |
| Codex | Kombinert analyseflyt i appen, rapportflyt og operatørgodkjenning, når målingene foreligger |

## 5. Neste skritt for Claude (krever ikke data eller GPU)

1. **Gjort 17.12.2026:** `training/sammenlign_modeller.py` med 30 tester på syntetiske data
   (`training/tests/test_sammenlign_modeller.py`), også kontroll av klassekart og gruppelekkasje
   etter funn fra Codex og Copilot. Ikke kjørt mot ekte modeller eller data.
2. Inndeling av falske alarmer (bakgrunn, feil klasse, dobbeltdeteksjon, lokaliseringsfeil) som eget
   skript i `training/`, så `server/candidate_evaluation.py` ikke endres uten avtale.
3. OCR-evaluering mot manuelt avleste overlegg (meter, rotasjon, fall), med mal for avlesning.
4. Manifest og kontroll for settet med nye videoer (steg 6).
5. TK-støtte i sammenligningsverktøyet: én klasse, uten FP, standardkrav 30 TK og 10 adressegrupper
   for `fp-tk-v1`. Gjøres etter at Codex har lagt inn `fp-tk-v1`.
6. Lokalt skript som lager adressegruppenøkler (HMAC med lokal nøkkel) på Caspers PC (beslutning 11).
   Det slår også opp adressen i `video_mapping.local.csv` for bilder som mangler adresse, og teller
   bilder uten treff som `uten_adressegruppe` (beslutning 19).

## 6. Beslutninger

Avgjort av Casper 17.12.2026:

| # | Spørsmål | Beslutning |
|---|---|---|
| 1 | Minstemål for testsettet | **25 positive per klasse.** For 22 av 25 riktige er 95 % Wilson-intervallet 0,70–0,96. |
| 1b | Minste antall inspeksjoner med positive per klasse i test | **10** |
| 2 | Grunnlinje | **Modellen som er aktiv i appen nå**, evaluert på nytt på det frosne testsettet |
| 3 | Største tillatte fall i recall per klasse | **0,05** |
| 5 | VLM-ens andre vurdering | **Vent.** YOLO måles først på frosset sett. |
| 6 | Første oppgave for Claude | **Sammenligningsverktøyet** (gjort, se avsnitt 5) |
| 15 | Navn på planen | **Uten fasenummer:** «Modelltrening og evaluering (ML)». Planen viser til `PLAN_RESTEN` fase 3–5, og sammenligningen med de andre planene står i avsnitt 7. |
| 16 | `PLAN_RESTEN_AV_PROSJEKTET_20261217.md` fase 3–5 | **Oppdateres til `fp-tk-v1`-kravene** på `claude/kind-allen-mhgaw9`, i en egen økt som har lov til å pushe dit. Til da gjelder denne planen for første modell, og avviket står i avsnitt 7.3. |
| 17 | VLM i produktet | **Beholdes som eksperiment** til den er målt på testsettet etter reglene i denne planen. |
| 18 | Review-arkene `zapit_tk_re_review_queue` i Drive | **Brukes ikke som datakilde.** Køen i git gjelder. Casper fjerner arkene fra Deep Research-chatten. Claude endrer ingenting i Drive. |
| 19 | Bilder uten adresse | **Slå opp først** i den lokale koblingstabellen (`video_mapping.local.csv`) på Caspers PC. Uten treff holdes bildet utenfor `fp-tk-v1` og telles som `uten_adressegruppe`. Avgjort 22.12.2026. Detaljer i Codex-forslaget, avsnitt 3.5. |

### Tillegg 17.12.2026: første modell er bare TK

Casper har bestemt at den første modellen bare trenes på TK. Taksonomien `fp-tk-re-v1` endres
ikke. Tillegget går foran beslutning 1 og 1b for den første modellen.

| # | Beslutning |
|---|---|
| 7 | Ny taksonomi `fp-tk-v1` (utkast) med TK som eneste treningsklasse, uten FP-aggregat, og `trainingSupported: false` til Casper godkjenner. |
| 8 | Alle RE-annotasjoner beholdes urørt og sporbare. RE er ikke treningsklasse i `fp-tk-v1`. |
| 9 | TK-negative: negative under `fp-tk-re-v1` gjelder også. Bilder med bare RE gjelder bare hvis de er registrert som vurdert for TK, ellers `uavklart_for_TK`. |
| 10 | Testsettet for `fp-tk-v1`: **minst 30 TK** fra **minst 10 ulike adressegrupper**. |
| 11 | Splitt per pseudonymisert **adressegruppe**, slik at ingen rør deles mellom splittene. |
| 12 | RE-tallene (forekomster og antall ulike rør) rapporteres sammen med TK. |
| 13 | Ingen trening før Casper har godkjent splitt, krav og `fp-tk-v1`. |
| 14 | Eksisterende negative uten scope (`negative_confirmed` og `NEGATIVE`) telles først. Ingen migrering. |

Endringene i låste filer står i `.codex_review/FORSLAG_TIL_CODEX_TK_FORSTE_MODELL_FP_TK_V1_20261217.md`.
Siste registrerte status: 3 TK (0 i test) og 48 RE. Minst 30 TK i test krever omtrent 200 TK totalt.

Åpne:

1. **Toleranse for OCR-rotasjon (beslutning 4).** Se forklaringen under.
   Anbefaling: mål først, bestem etterpå. ±15° er et foreløpig tall.

### Forklaring: toleranse for OCR-rotasjon

Kamerahodet roterer mens det kjøres gjennom røret. Overlegget viser hvor mye, for eksempel `326°r`.
For å oppgi hvor i røret et funn ligger (klokkeslett, der 12 er toppen), regnes posisjonen i bildet om
med rotasjonen. Én time på klokka er 30°. Leser OCR rotasjonen 15° feil, kan funnet havne en halv
time feil, og i verste fall på nabotimen. Leser den 90° feil, havner det tre timer feil, for eksempel
på siden i stedet for i bunnen.

Toleransen er grensen for hvor stor lesefeil som godtas før OCR-en regnes som ikke god nok til å
bestemme klokkeslett. Jeg kan ikke anbefale et endelig tall før vi vet hvor stor feilen faktisk er.
Forslag: les rotasjonen manuelt i 30–50 frames, la OCR lese de samme, og se på fordelingen av feil.
Det er punkt 3 i avsnitt 5.

## 7. Forhold til andre planer og kilder (17.12.2026)

Sammenlignet etter Caspers ønske. Ingen av de andre dokumentene er endret. Casper avgjorde
anbefalingene samme dag (beslutning 15–18).

### 7.1 «Fase 3» betyr tre forskjellige ting

| Dokument | Hvor | «Fase 3» betyr |
|---|---|---|
| «Rørinspektør plan for ett samlet program» (11.12.2026) | Google-dokument i Caspers Drive | Én backend: appen snakker bare med appserveren (fasene telles fra 0) |
| `PLAN_RESTEN_AV_PROSJEKTET_20261217.md` | `.codex_review/` på `claude/kind-allen-mhgaw9` | Nye TK-data |
| Denne planen | denne filen | Modelltrening og evaluering (Caspers melding 17.12.2026) |

Programplanen er heller ikke entydig selv: beslutning 2 der bruker «fase 2 og 3» om sammenslåing og
flytting, mens fasene ellers telles fra 0.

Denne planen har derfor ikke fasenummer (beslutning 15). Den dekker det samme som `PLAN_RESTEN`
fase 3–5, og det programplanen kaller «modellarbeidet», som går parallelt med app-fasene.

### 7.2 Programplanen (11.12.2026)

Enig med denne planen:

- Modellarbeidet går parallelt i en egen ML-del og påvirkes ikke av app-fasene.
- Ingen modell aktiveres før frysegaten er bestått. En modell når inferenstjenesten bare etter
  godkjenning i modellregisteret (steg 7).

Avvik:

| Tema | Programplanen | Denne planen | Konsekvens |
|---|---|---|---|
| Klasser | «Modellarbeidet (TK/RE, frysegater)» | Første modell er bare TK (`fp-tk-v1`, beslutning 7–14) | Programplanen er eldre enn beslutningen. Beslutning 7–14 gjelder. |
| VLM | `vlm_server/` flyttes til `ml/experiments/vlm/`. Beslutning 6: Gemini og VLM ut av produktet hvis de ikke brukes. Oppgir «makro-F1 0,049 på kode». | VLM er én av tre komponenter etter Caspers føring, men venter til YOLO er målt (beslutning 5) | Avgjort (beslutning 17): VLM beholdes som eksperiment til den er målt på testsettet etter reglene her. Det passer med begge planene. Tallet 0,049 finnes ikke i git. `training/eval_taskA_v3.py` skriver resultatet til en lokal fil utenfor repoet. |
| Stier | Fase 2 flytter `training/` til `ml/training/`, `server/` til `services/inference/`, `yolo_trainer/` og treningsdelen av `server/` til `ml/trainer/`, og `vlm_server/` til `ml/experiments/vlm/` | Bruker dagens stier | Status 17.12.: taggen `pre-samling-2026-12` og grenen `main` finnes. Default-grenen er fortsatt `claude/dazzling-faraday-NQNew`, og de nye mappene finnes ikke på `main`. Stiene her og i Codex-forslagene stemmer i dag, men må oppdateres hvis flyttingen gjennomføres. |
| Lås for Claude | Beslutning 2 foreslår å oppheve låsen under sammenslåing og flytting | Endringer i låste filer går via `.codex_review/` | CLAUDE.md har fortsatt låsen. Ingenting endres her før CLAUDE.md endres. |

### 7.3 `PLAN_RESTEN_AV_PROSJEKTET_20261217.md`

Den er skrevet før beslutningen om at første modell bare er TK:

- Konteksten sier at første modell trenes på et frosset datasett som består fryseporten i
  `fp-tk-re-v1`.
- Fase 3 har målet «minst 20 TK-bokser fordelt på minst 20–25 inspeksjonsgrupper». Beslutning 10
  krever minst 30 TK i test fra minst 10 adressegrupper. Med 70/15/15 betyr det omtrent 200 TK
  totalt.
- Fase 4 fryser mot `fp-tk-re-v1`, og fase 5 evaluerer «per klasse og for FP».

For første modell gjelder denne planen og beslutning 7–14. Filen ligger bare på
`claude/kind-allen-mhgaw9`, som Claude ikke kan pushe til fra denne økten. Den oppdateres i en egen
økt som har lov til å pushe dit (beslutning 16). Der må også disse stedene rettes:

- A1 sier at omfanget er den første FP-modellen (`fp-tk-re-v1`).
- Utgangsporten for fase 3 krever «TK er minst 20, RE/TK er høyst 3».
- Fase 5 krever akseptansekrav «per klasse og for FP».
- Fase 6 heter «Senere (etter første FP-modell)».
- Kandidatnegative (fase 2) må følge `negative_scope`-reglene i beslutning 9 og 14.

### 7.4 Review-arkene `zapit_tk_re_review_queue` i Drive

- Fire Google-ark med samme navn, alle laget 20.08.2026 (12:06, 17:59, 18:22 og 23:10 UTC), alle
  private.
- Bare de første 20 av 115 radene i det nyeste arket er lest. De tre andre er bare sjekket på
  metadata.
- Ut fra de 20 radene er det nyeste arket en mellomversjon av
  `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv`. Det har én
  avgjørelse mer enn commit `528cd9e` og fem færre enn `957ebdc`.
- Den ferdige køen i git er commit `e273f93` (21.08.2026): 115 rader, 3 `TKx1`, 6 `REx1`,
  106 `EXCLUDE` og 0 `PENDING`.
- I arket er ZAP-0015 `TKx1`. Casper gjorde den om til `EXCLUDE` 21.08.2026. ZAP-0019 står som
  `PENDING` i arket og er `TKx1` i git. ZAP-0012, -0013, -0018 og -0020 står også som `PENDING` i
  arket og er avgjort i git.
- Arkene er derfor ikke en kilde for tellinger (beslutning 18). Køen i git har 3 TK, samme antall som i avsnitt 0.
  Om det er de samme tre bildene, er ikke kontrollert.
- Arkene har adresser i filnavn og lokale stier. Ingenting fra dem er kopiert hit.

## Hva som ikke er kontrollert

- Tellingene på Caspers PC etter 29.11.
- Om Task A noen gang er evaluert på et testsett. Programplanen oppgir makro-F1 0,049, uten kilde
  i git.
- OCR-presisjonen for rotasjon og fall. Jeg har ikke funnet målte tall i git.
- YOLO-hastigheten på 0,01 s per bilde.
- Rad 21–115 i det nyeste review-arket i Drive, og innholdet i de tre eldre.
- Om de 3 TK i Zapit-køen er de samme 3 TK som i `STATUS_CLAUDE_20261113.md`.
- Programplanens tall for grener, tester og filstørrelser. Bare stiene, taggen, `main` og
  default-grenen er sjekket.
