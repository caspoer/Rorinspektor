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
- klassefordeling, samforekomst og maskeringspolitikk.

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

Når alle porter er godkjent i en senere separat beslutning, er kommandoen:

```powershell
..\..\server\venv\Scripts\python.exe scripts\run_ml002.py train `
  --config configs\resnet50_imagenet_v1.yaml `
  --output runs\resnet50_full_v1 `
  --confirm-full-training `
  --overlay-attestation C:\sikker\overlay.json `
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
