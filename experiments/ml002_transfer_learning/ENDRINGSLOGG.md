# Endringslogg – ML-004 (ASL på fryste DINOv2-embeddings)

## 2026-12-11 — gren `ml004-asl-dinov2`

Dette er en isolert, lokal benchmark. Ingen eksisterende bilder, labels, YOLO-
modeller eller treningskjøringer er endret. Alt arbeidet ligger under
`experiments/ml002_transfer_learning/` og rører ikke produksjonssporet (React-app
+ FastAPI/YOLOv8-server).

### Hva ML-004 er
Et **kontrollert eksperimentpar** for å teste om Asymmetric Loss (ASL) håndterer
den sterke klasseubalansen (få TK/RE, mange EXCLUDE) bedre enn uvektet BCE, kjørt
på de **samme fryste DINOv2 ViT-S/14-embeddingene** fra ML-002. Kun tapsfunksjonen
skiller de to kjøringene; alt annet (kilde, split, preprocessing, fryst modell,
cache, treningsinnstillinger) er identisk.

### Nye filer
- `configs/dinov2_asl_v1.yaml` — ASL-konfig. Parametre er **forsøksverdier**
  (paper-standard: `gamma_pos=0.0`, `gamma_neg=4.0`, `clip=0.05`,
  `detach_focal_weight=true`), ikke dokumenterte optimum. `pos_weight: none`.
- `configs/dinov2_bce_unweighted_v1.yaml` — referanse: uvektet BCE, ellers helt lik
  ASL-configen. (Prosjektets tidligere train-vektede BCE er en **separat** referanse
  og må ikke forveksles med denne.)
- `ml002/losses.py` — numerisk forsiktig logits-basert ASL (bruker `logsigmoid`/
  `logaddexp`, unngår uendelig derivert ved null). Krever observerte binære labels;
  manglende/ukjente labels støttes ikke og skal ikke behandles som bekreftede
  negative.
- `ml002/calibration.py` — Platt-kalibrering + Brier/ECE. **Av som standard**
  (`calibration.kind: none`); kan slås på eksplisitt i en senere versjonert config.
- `tests/test_losses.py`, `tests/test_asl_integration.py`, `tests/test_calibration.py`,
  `tests/test_mask_overlap.py` — tester for de nye komponentene.

### Endrede filer
- `ml002/runner.py`
  - Ny `_criterion(...)` velger tap eksplisitt ut fra config (BCE vs ASL). ASL
    krever `pos_weight: none` og `reduction: mean`; kombinasjonen ASL + pos_weight
    er bevisst ikke implementert og gir feil.
  - ASL-kjøring krever **validert fryst DINO-cache** (feiler ellers).
  - `_predict` returnerer nå **logits** (ikke sannsynligheter), slik at kalibrering
    kan tilpasses før terskelvalg. Sannsynligheter regnes stabilt fra logits.
  - Platt-kalibrator tilpasses **én gang på val** før test leses; parametre fryses
    og brukes på test. `calibration.json` skrives med en eksplisitt advarsel om at
    kalibrering + terskelvalg på samme lille valsett kan overtilpasses.
  - `embedding_cache_experiment_id` lar ASL- og BCE-kjøringene gjenbruke **samme**
    ML-002-cache uten å blande kjøre-ID-er. Navnet valideres (hindrer sti-triks).
  - Metadata logger nå `loss`, `pos_weight_policy` og `calibration`.
- `ml002/audit.py` — ny `audit_mask_box_overlap(...)`: read-only geometrisk audit av
  hvor stor andel av hver annoterte YOLO-boks som havner innenfor maskenes union
  (gjenspeiler ImageDraws pikselavrunding). Endrer aldri labels; er ikke en visuell
  fasit på skjult skadeareal.
- `ml002/gates.py` — ny readiness-port: når maskering er på og minst én boks overlapper
  masken, kreves en menneskeskrevet `manual_mask_box_review`-attestasjon som dekker
  **alle** kandidater og har riktig fingeravtrykk. Kan ikke slås av med
  `--allow-insufficient-data`.
- `scripts/run_ml002.py` — nytt flagg `--mask-box-attestation`.
- `tests/test_embedding_cache.py`, `tests/test_gates.py` — oppdatert for det nye.
- `README.md` — ny seksjon «ML-004: ASL sammenlignet med uvektet BCE».

### Verifisert status (ærlig)
- **49 tester kjører grønt** (`python -m unittest discover -s
  experiments/ml002_transfer_learning/tests`).
- Kun **smoke-test** er kjørt for ASL — uten modellvekter og uten trening på
  inspeksjonsbilder.
- **Full trening er fortsatt blokkert** som standard og krever separate menneskelige
  attestasjoner + beståtte readiness-porter.
- Reell DINO-cache og trening med pretrained vekter er **ennå ikke verifisert** i
  dette miljøet.
- Datagrunnlaget er svært lite og skjevt; readiness-kravet om minst 20 positive
  TK-bilder i train vil sannsynligvis **blokkere** full ASL-trening slik datasettet
  er nå. Dette, ikke valg av tap, er den egentlige flaskehalsen.

## 2026-12-12 — gjennomgang av readiness-porter, datagrunnlag og overleggstekst

**Ingen kode, config, bilder, labels eller splits er endret.** Alt under er
read-only analyse. Tabeller, kontaktark og skript ligger lokalt i
`runs/overlay_review_20261212/` (35 filer, ca. 24 MB). Mappen er git-ignorert og
skal ikke publiseres, fordi bildene og tabellen viser adresser fra
overleggsteksten.

### Readiness-porter (dagens kode, `dinov2_asl_v1.yaml`, kjørt i minnet)
- Integritet er OK: ingen harde feil, de kanoniske originalene er byte-identiske
  med manifestet, og ingen grupper eller duplikater krysser splits.
- 8 blokkere: 4 manglende attestasjoner (overlegg, fysisk gruppe,
  hash-semantikk, maskeboks) og 4 statistiske (val/TK 4 < 5, test/TK 6 < 10,
  test/RE 2 < 10, ingen bilder med både TK og RE).
- `runs/ml004_asl_smoke_20261211/readiness.json` ble skrevet før `gates.py` fikk
  maskeboks-porten, og viser derfor bare 7 blokkere. Ikke bruk den som status.
- **Rettelse til oppføringen 2026-12-11:** train-kravet (20 positive per klasse)
  er oppfylt (TK 26, RE 24). Blokkeringen kommer fra val, test og manglende
  samforekomst, ikke fra train.

### Maske mot annoterte bokser
- Dagens toppmaske (0–18 % av høyden, full bredde) overlapper 30 av 52 TK-bokser
  (9 minst halvt, 2 helt; begge de helt skjulte er i test) og 8 av 38 RE-bokser.
  I snitt skjules 24 % av TK-boksarealet.
- Målt tekstplassering per kamera (andel av bildehøyden):
  - 960×720 (86 bilder) og 1280×720 (12 bilder): én linje på 9–13 %.
  - 844×608 (16 bilder): linje 1 på 7–13 %, linje 2 på 14–19 %, av og til
    linje 3 på 21–25 %. Helning og trykk står nederst i hjørnene
    (y 86–96 %, x 0–35 % og 70–100 %).
  - 1920×1080 (20 bilder): blokk øverst til venstre på 2–20 % (x 0–23 %), og en
    alternativ layout på 9–12 %.
- Dagens maske dekker ikke linje 3 og bunnhjørnene på 844-kameraet, og heller
  ikke nederste linje (18–20 %) på 1920-kameraet.
- En felles maske som dekker all målt tekst blir større (21,8 %) og gir omtrent
  samme TK-tap. En egen maske per kamera halverer skjult TK-areal (24 % → 12,6 %)
  og gir ingen helt skjulte TK-bokser. Det krever en kodeendring (maske valgt
  etter bildestørrelse i dataset, audit og preprocessing-fingeravtrykk).
  **Ikke gjennomført.**

### Lekkasjefunn
- To TK-bilder i train (gruppe `G-SOURCE-LCA-0004`) har operatørteksten
  «sluk 1» nederst midt i bildet (y ≈ 83–88 %, x ≈ 40–66 %), utenfor alle
  maskeområder. Det er det eneste funnet av tekst midt i bildet blant de 134.
- Alle 16 bildene fra 844×608-kameraet er positive (11 TK, 5 RE), og ingen er
  negative. Kameratypen kan bli en snarvei for modellen, og maskering fjerner
  ikke det.
- Helningsverdiene (°n/°r/°s) nederst på 844-kameraet kan korrelere med
  retningsendring.
- Overleggsteksten viser adresse på 21 bilder (18 fra 1920-kameraet, 3 fra
  844-kameraet). Bildene er dermed ikke anonyme, selv om filnavn og grupper er
  pseudonymisert.

### Grupper og uavhengige observasjoner
- Kobling bilde → kilde: 104 bilder kommer fra 33 Zapit-videoklipp på ca. 30 s,
  med én video per gruppe. 30 bilder kommer fra rapportbilder, med én adresse
  eller jobb per gruppe (via `data_v6/grupper.json`). Ingen gruppe blander
  kilder.
- Overleggsteksten er lest manuelt for alle 134 bildene (ingen lokal OCR). Tre
  gruppepar har samme dato eller nabodato i ulike splits, og må avklares av en
  fagperson:
  - test `G-5814FB013036393D` ↔ val `G-SOURCE-LCA-0027`: 2025-05-09, kl. 08:56
    og 11:36–11:56. Begge viser rustent støpejern, mulig samme jobb.
  - train `G-8168ABFD6E0D6D49` ↔ test `G-SOURCE-LCA-0016`: 2024-10-14, kl. 10:55
    og 11:44. Rørene ser ulike ut.
  - train `G-ABADB760E6994045` ↔ test `G-F48CF2D619B6F834`: 2026-03-11 og
    2026-03-10, samme kameratype.
- Fire bilder fra 844-kameraet er datert 2003 (feil kameraklokke). Dato er derfor
  ikke bevis for gruppetilhørighet på det kameraet.
- Positive bilder og antall grupper de kommer fra:

  | Split og klasse | Bilder | Grupper |
  |---|---|---|
  | val RE | 11 | 4 (7 bilder fra én gruppe) |
  | test RE | 2 | 2 |
  | test TK | 6 | 5 |
  | val TK | 4 | 3 |

  Portene teller bilder, ikke grupper, og overdriver derfor styrken i dataene.

### Anbefalt rekkefølge (ikke startet)
1. En fagperson avklarer de tre gruppeparene.
2. Hent negative bilder fra 844-kameraet og flere RE-bilder.
   `D:\zapit_videoer` har 771 videoer, men bare 33 er brukt.
3. Lag egen maske per kamera, inkludert bunnhjørnene på 844-kameraet og
   «sluk 1»-området. Gjøres som kodeendring med tester.
4. Vurder å telle grupper, ikke bare bilder, i readiness-minimumene.
5. Skriv attestasjonene først når maske og grupper er låst.

## 2026-12-12 — rettinger etter Copilot-review av PR #8

Fem kommentarer fra Copilot (2026-12-11) er rettet. Alle gjaldt ML-002-kode som
fulgte med PR-en. Ingen bilder, labels eller splits er endret.

### Endrede filer
- `ml002/metrics.py` — **Terskelvalg: oppførselen er uendret, med vilje.**
  Rangeringen er fortsatt F1, så recall, så precision, og til slutt høyere
  terskel. Recall går foran terskel fordi et oversett funn er verre enn en
  falsk alarm, og YOLO-sporet gjør det samme. Det som var feil, var
  dokumentasjonen: docstringen og config-navnet sa at likhet ble løst med
  høyeste terskel. Nytt:
  - Konstantene `THRESHOLD_SELECTION_RULE` og `CONFIG_THRESHOLD_SELECTION`.
  - `validate_threshold_selection(config)` stopper kjøringen hvis configen
    beskriver en annen regel enn koden.
- `configs/*.yaml` (alle 5) — `evaluation.threshold_selection` er endret fra
  `per_class_max_f1_higher_threshold_tiebreak` til
  `per_class_max_f1_then_recall_precision_higher_threshold`.
- `scripts/run_ml002.py` og `ml002/runner.py` — kaller
  `validate_threshold_selection` før audit og før trening.
- `ml002/dataset.py` — `MultiLabelImageDataset` er flyttet ut av `make_dataset`
  til modulnivå, slik at DataLoader kan pickle den med `num_workers > 0` på
  Windows. Bildebehandlingen (`image_tensor`) er uendret.
- `ml002/runner.py`:
  - `EmbeddingDataset` er flyttet til modulnivå av samme grunn.
  - `_inference_speed` leser nå bare de batchene målingen bruker
    (`max(warmup, timed)`), i stedet for hele testsplitten.
- `ml002/audit.py` — et bilde som ikke kan dekodes stopper ikke lenger auditen.
  Det registreres i `integrity.image_decode_errors`, gir den harde feilen
  `image_decode_failure` (som blokkerer full trening), og resten av auditen
  kjøres.
- `tests/test_review_fixes.py` (ny) — 10 tester:
  - tie-eksempelet fra reviewen og full likhet
  - at alle configene stemmer med koden
  - pickling, og ekte DataLoader med `num_workers=1` for begge datasettene
  - ødelagt bilde i auditen
  - at hastighetsmålingen bare leser nødvendige batcher

### Konsekvens: nytt preprocessing-fingeravtrykk
Fingeravtrykket for preprosessering inkluderer SHA-256 av `dataset.py`, så
flyttingen av klassen endrer det:
`7cde003d8cb3…` → `51e5e4f7f336…` (med `dinov2_asl_v1.yaml` og samme
Python/torch/Pillow). Det har ingen praktisk effekt nå, fordi ingen
attestasjoner eller DINO-cache er laget ennå. Overlegg- og maskeboks-
attestasjoner må uansett skrives mot det nye fingeravtrykket.

### Verifisert
- 59 tester er grønne (49 tidligere og 10 nye).
- Audit og readiness med den nye koden mot de ekte 134 bildene gir samme resultat
  som før: 0 integritetsfeil, 0 dekodingsfeil, 5 nesten-duplikater,
  38 maskekandidater og de samme 8 blokkerne. Source-fingeravtrykket er
  uendret.

## 2026-12-12 — funn i `server/main.py` (bare lest, ingenting er endret)

Filen ligger i hovedmappen på grenen `claude/feltklar-gjennomgang-avstand`, som
Codex jobber på. Den er derfor ikke rørt. Funn, med de alvorligste først:
1. Serveren har ingen innlogging, og CORS er åpen (`*`) på `0.0.0.0:8000`.
   - `POST /model` erstatter `best.pt` med hvilken som helst `.pt`-fil.
   - ultralytics 8.4.60 laster `.pt` med `torch.load(weights_only=False)`
     (`utils/patches.py`), altså pickle. En opplastet fil kan dermed kjøre
     vilkårlig kode på serveren.
   - Alle på samme nett kan også starte `/train`.
2. `/train` (som appen kaller fra `src/lib/yolo.js`) gir dårligere modell:
   - Hver etikett blir en helbildeboks `0.5 0.5 0.9 0.9`, ikke en ekte boks.
   - Splitten er tilfeldig: ingen seed og ingen grupper, så bilder fra samme
     video kan havne i både train og val.
   - `best.pt` overskrives og lastes inn *før* valideringen, uten
     sammenligning mot forrige modell. En dårligere modell blir aktiv
     automatisk.
3. Uten `best.pt` kjører `/analyze` COCO-modellen `yolov8n.pt` og returnerer
   COCO-klasser (f.eks. "person") som funn med en oppdiktet kode. `/health`
   sier "placeholder", men analysen stopper ikke.
4. Avstanden i `/extract-frames` er `tid × hastighet` (standard 0,1 m/s), ikke
   meteravlesningen i overleggsteksten.
5. Mindre funn:
   - Hele videoen leses inn i minnet (`await file.read()`).
   - Modell-opplasting har ingen størrelsesgrense.
   - `_training_state` og modellen har ingen låser.
   - `frameBase64` gjentas for hver boks i samme bilde.
