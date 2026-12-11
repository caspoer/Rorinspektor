# ML-002 – Rørinspektør Transfer Learning Benchmark

Denne mappen er en isolert, lokal benchmark for image-level multilabel-
klassifisering av `stikkledning` (TK) og `retningsendring` (RE). Den erstatter
ikke den eksisterende YOLO-detektoren og endrer aldri eksisterende bilder,
labels, modeller eller treningskjøringer.

## Sikkerhetsgrenser

- Kilden leses bare fra den frosne YOLO-snapshoten angitt i hver config.
  Bilder og labels kopieres, slettes eller overskrives aldri.
- Eksisterende `split_manifest.csv` brukes direkte. Det opprettes aldri en ny
  tilfeldig datasplitt.
- Kun `train` brukes til parameteroptimalisering. Terskler velges per klasse
  fra `val`; `test` brukes først etter at tersklene er frosset.
- DINO-cachen er én feature-fil per splitt og er eksplisitt merket som fryst
  inferens. Den bruker ikke prosjektbilder til selvveiledet fortrening.
- Pretrained vekter eller DINO-kode lastes aldri fra nett uten den eksplisitte
  flaggen `--allow-download`. Denne flaggen skal ikke brukes i vanlig ML-002
  dry-run.
- SwAV er bevisst utsatt og ikke implementert her.

## Konfigurasjoner

- [configs/resnet50_imagenet_v1.yaml](configs/resnet50_imagenet_v1.yaml):
  ImageNet ResNet-50 med separate binære output-hoder.
- [configs/dinov2_vits14_frozen_v1.yaml](configs/dinov2_vits14_frozen_v1.yaml):
  fryst DINOv2 ViT-S/14 med separate binære output-hoder.

Begge bruker identisk kildesnapshot og maskerer de tre toppfeltene som typisk
viser dato, avstand og klokkeslett. Maskeringen er en forholdsregel; den er
ikke et bevis på at observasjonskodeoverlegg er fraværende.

## Audit og dry-run

Fra denne mappen, med et eksisterende lokalt Python-miljø:

```powershell
..\..\server\venv\Scripts\python.exe scripts\run_ml002.py audit `
  --config configs\resnet50_imagenet_v1.yaml `
  --output runs\audit_resnet50_local

..\..\server\venv\Scripts\python.exe scripts\run_ml002.py dry-run `
  --config configs\resnet50_imagenet_v1.yaml --smoke `
  --output runs\smoke_resnet50_local
```

`audit` er read-only mot kilden og skriver bare avledede manifest-/auditfiler i
egen outputmappe. Den kontrollerer:

- bildefiler, YOLO-syntaks/geometri, image-level multi-hot-konvertering og
  bekreftede negativer;
- gruppeisolasjon mellom train/val/test;
- faktiske SHA-256-filer mot manifestets SHA-256-felt;
- eksakte duplikater og lokale DCT-pHash-kandidater. Nærduplikater er alltid
  kandidater for manuell vurdering, aldri automatisk sammenslått;
- klassefordeling, samforekomst og geometrisk overlapp mellom YOLO-bokser og
  unionen av konfigurerte masker. `mask_box_overlap.candidates` viser bilde,
  split, gruppe, klasse, labelrad, koordinater og maskert andel. Beregningen
  tar hensyn til ImageDraws pikselavrunding før resize; geometrisk overlapp er
  ikke en faglig vurdering av hvor mye faktisk skadeinformasjon som er skjult.

`dry-run --smoke` bruker bare én **syntetisk** hode-oppdatering. Den trener ikke
på inspeksjonsbilder og laster ikke ResNet- eller DINO-vekter. Legg eventuelt til
`--check-backbone` for ett reelt forward-pass dersom vektene allerede ligger i
lokal Torch-cache. Manglende vekter meldes uten nedlasting.

## Full trening er bevisst blokkert som standard

Kilden har et kjent manifest-/filhash-avvik og utilstrekkelig bevis på fysisk
rør-/inspeksjonsproveniens og tekstoverlegg. Derfor krever `train` alle disse:

1. `--confirm-full-training`.
2. En gyldig manuell overlay-attestasjon.
3. En gyldig fysisk-gruppe-attestasjon.
4. En gyldig hash-semantikk-attestasjon som forklarer dokumentert avvik mellom
   manifestets SHA-256 og dagens bildefiler.
5. Statistiske minimumskrav, eller den eksplisitte og rapporterte
   `--allow-insufficient-data`-overstyringen.
6. Hvis aktiv maskering overlapper noen annoterte bokser: en særskilt manuell
   visuell gjennomgang av **alle** kandidater. Manglende/ufullstendig audit
   blokkerer også trening. Dette kravet kan ikke slås av med config eller
   `--allow-insufficient-data`.

En attestasjon er en menneskeskrevet JSON-fil; verktøyet lager aldri en. Den må
minst inneholde:

```json
{
  "kind": "manual_overlay_audit",
  "source_fingerprint": "<fra audit.json>",
  "preprocessing_fingerprint": "<fra readiness.json: preprocessing_identity.fingerprint>",
  "approved_for_full_training": true,
  "reviewer": "navn/rolle",
  "reviewed_at": "2026-12-09",
  "notes": "Hva som ble gjennomgått og hvorfor det er trygt."
}
```

Bruk `kind: "physical_group_provenance"` for gruppe-attestasjonen. For
hash-attestasjonen brukes `kind: "source_hash_semantics"` og feltet
`accepted_manifest_file_hash_mode` må forklare den dokumenterte semantikken.
Feltet `preprocessing_fingerprint` er påkrevd for overlay-attestasjonen og
gjelder hele preprocessing-konfigurasjonen, implementasjonen i `dataset.py`
og identifiserte Python-, Pillow/JPEG-, NumPy- og PyTorch-versjoner. Endringer
krever ny menneskelig vurdering; gamle attestasjoner uten feltet er ugyldige.
Ingen attestasjon er automatisk godkjenning av innholdet.

Maskeboks-gjennomgangen er atskilt fra vurderingen av tekstlekkasje. Den må
utføres av en fagperson som vurderer `mask_box_overlap.candidates` i den
lokale auditen, uten å endre etiketter eller anta at boksareal er lik faktisk
skadeareal. Når alle kandidater er vurdert, kan en menneskeskrevet JSON med
`kind: "manual_mask_box_review"`, `source_fingerprint`,
`preprocessing_fingerprint`, `overlap_fingerprint` fra auditrapporten,
`review_scope: "all_overlapping_boxes"`, `reviewed_box_count` lik
`candidate_count`, `approved_for_full_training: true`, `reviewer`,
`reviewed_at` og beskrivende `notes` leveres via `--mask-box-attestation`.
Attestasjonen ugyldiggjøres ved endret kilde, masker eller kandidatliste.
Auditen lager aldri en attestasjon eller avgjør faglig korrekthet.

Når alle porter er godkjent i en senere separat beslutning, er kommandoen:

```powershell
..\..\server\venv\Scripts\python.exe scripts\run_ml002.py train `
  --config configs\resnet50_imagenet_v1.yaml `
  --output runs\resnet50_full_v1 `
  --confirm-full-training `
  --overlay-attestation C:\sikker\overlay.json `
  --mask-box-attestation C:\sikker\mask-box.json `
  --group-attestation C:\sikker\groups.json `
  --source-hash-attestation C:\sikker\hashes.json
```

## Resultater og cache

En komplett, godkjent kjøring skriver blant annet `config.yaml`,
`manifest.jsonl`, `audit.json`, `readiness.json`, `thresholds.json`,
`metrics_val.json`, `metrics_test.json`, modellmetadata, treningstid,
GPU-minne og inferenshastighet. Metrikkfilene inneholder Macro F1, precision,
recall, PR-AUC og binære forvekslingsmatriser per klasse. PR-AUC uten positive
eksempler rapporteres som null; makrogjennomsnittet oppgir antall og navn på
inkluderte og utelatte klasser, slik at det ikke forveksles med alle klassene.

DINO-cachen opprettes først når den fryste modellen finnes lokalt:

```powershell
..\..\server\venv\Scripts\python.exe scripts\run_ml002.py cache-embeddings `
  --config configs\dinov2_vits14_frozen_v1.yaml `
  --output runs\dinov2_cache_v1
```

Cachefilene lagres under `embedding_cache/` med en content-addressed nøkkel som
inkluderer faktisk kildefingeravtrykk, preprocessing-hash (konfigurasjon,
implementasjon og relevante runtimeversjoner), den semantiske
modell-/klassekonfigurasjonen, SHA-256 for den lokale DINO-checkpointen og en
innholdshash for den lokale Torch-Hub-koden. En endring i bildebytes, labels,
split/grupper, klassetaksonomi, maskering, DINO-kode eller DINO-vekter gir
dermed en ny cachebane. Begge DINO-ressursene må kunne fingeravtrykkes lokalt;
ellers stopper cachekommandoen før den skriver noe. Cachefilene inneholder én
splitt om gangen slik at validering og test ikke kan blandes inn i trening.
For å bruke en ferdig cache i en senere godkjent DINO-treningskjøring, sett
`training.use_embedding_cache: true` i en ny versjonert konfigurasjon. Standard
er `false`. Før innlesing kontrolleres fullføringsmarkør, filhasher, identitet,
etiketter, bilderekkefølge, grupper og split. Hodetreningstiden rapporteres
separat; inferenshastigheten måles gjennom hele modellen. En eksisterende eller
ufullstendig cachemappe overskrives ikke automatisk. Reell DINO-cache og trening
med pretrained vekter er ennå ikke verifisert i dette miljøet.

## ML-004: ASL sammenlignet med uvektet BCE

`configs/dinov2_asl_v1.yaml` og `configs/dinov2_bce_unweighted_v1.yaml` er
et kontrollert eksperimentpar. De bruker de samme kanoniske bildekildene,
splittene, forhåndsbehandlingen, fryste DINO-modellen, cachekilden og
treningsinnstillingene. Begge setter `pos_weight: none`; kun tapet er ulikt.
Prosjektets tidligere train-vektede BCE er en separat referanse og må ikke
forveksles med dette paret. ASL-parametrene i configen er forsøksverdier, ikke
dokumenterte optimum. Ufullstendige/ukjente etiketter støttes ikke av loss og
må ikke behandles som bekreftede negative eksempler.

`training.embedding_cache_experiment_id` velger eksplisitt cache fra ML-002.
Run-ID-er og loss er separate, mens innlesing fortsatt verifiserer kildehash,
modellvekter, kode, preprocessing, labels, grupper, split og filintegritet.
Ingen embeddings lastes automatisk ned eller opprettes ved smoke-test. Et senere
eksperiment skal kun trene på train, velge terskler kun på val og først deretter
evaluere test. Den nåværende kildebasen er for liten til solide konklusjoner.
Individuelt terskelvalg er ikke sannsynlighetskalibrering. Begge
konfigurasjonene har derfor `evaluation.calibration.kind: none` som standard.
Et senere forsøk kan eksplisitt velge `platt` og `l2: 0.01`; da tilpasses én
regulert kalibrator per klasse på val, parametrene lagres før test leses, og
frosne parametre brukes på test. Brier og uniform-bin ECE rapporteres. Både
kalibrering og terskelvalg på samme lille valsett kan overtilpasses sterkt;
val-resultatene er ikke en uavhengig vurdering av kalibreringen. Brier og ECE
for de opprinnelige sannsynlighetene rapporteres også når kalibrering er slått
av; slike mål har stor usikkerhet på små datasett.

Lokal smoke-test uten modellvekter og uten trening på inspeksjonsbilder:

```powershell
..\..\server\venv\Scripts\python.exe scripts\run_ml002.py dry-run `
  --config configs\dinov2_asl_v1.yaml --smoke --check-backbone `
  --output runs\ml004_asl_smoke
```

Full trening krever fortsatt separat godkjenning og beståtte readiness-porter.
