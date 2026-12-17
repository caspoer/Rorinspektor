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
