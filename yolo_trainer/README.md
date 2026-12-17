# YOLO-treningsserver for rørinspeksjon

Egen FastAPI-tjeneste som skanner inspeksjonsvideoer, trekker ut kandidatframes,
lager YOLO Trainer-prosjekter, bygger frosne datasett og starter trening på
RTX-maskinen. Tjenesten deler taksonomikontrakten med Node-appen og
inferensserveren via `server/dataset_taxonomies.json`.

## Arkitektur

- `main.py` — HTTP-API (FastAPI). Importerer ikke torch/ultralytics.
- `worker.py` — egen prosess som kjører Ultralytics-treningen og skriver
  `progress.json`, `validation_metrics.json` og `log.txt`.
- `video_ingest.py` — videoskanning, frame-uttrekk, dHash-duplikater, blur-EXCLUDE.
- `project.py` — YOLO Trainer-prosjekt med hardlenkede kandidatframes.
- `dataset.py` — videogruppert splitt, fryseport, fingeravtrykk og låste filer.
- `training.py` — start/stopp/overvåk kjøringer; nekter trening uten bestått port.
- `cli.py` — samme arbeidsflyt fra kommandolinjen.

Arbeidsmappen `yolo_trainer/workspace/` er gitignorert og inneholder `frames/`,
`projects/`, `datasets/` og `runs/`.

## Installasjon

```powershell
powershell -ExecutionPolicy Bypass -File yolo_trainer\setup.ps1
```

Skriptet lager `yolo_trainer\.venv` med PyTorch cu128 (Blackwell/RTX 50-serien),
Ultralytics, OpenCV og FastAPI. Alternativt manuelt:

```powershell
python -m venv yolo_trainer\.venv
yolo_trainer\.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
yolo_trainer\.venv\Scripts\python -m pip install -r yolo_trainer\requirements.txt
```

## Start serveren

```powershell
yolo_trainer\start_trainer.bat
```

eller:

```powershell
npm run trainer
```

Standardadresse er `http://127.0.0.1:8010` (dokumentasjon på `/docs`). Sett
`YOLO_TRAINER_TOKEN` for å kreve `X-Trainer-Token` på endepunkter som endrer
data, og `YOLO_TRAINER_HOST`/`YOLO_TRAINER_PORT` for å overstyre adressen.

## Arbeidsflyt

1. Skann videomappen:

   ```powershell
   python -m yolo_trainer.cli scan --root "D:\videoer\zapit"
   python -m yolo_trainer.cli extract --root "D:\videoer\zapit" --stride-seconds 2
   ```

   Ved store eller delvise batcher kan samme kommando kjøres med `--resume`:
   da hoppes videoer som allerede har status `ok`/`partial` i
   `workspace/videos.jsonl` over. Uklare frames blir `exclude_blur`, like
   naboframes blir `duplicate`. Et utrukket frame er en kandidat, aldri et
   negativt eksempel.

2. Lag prosjekt og merk i YOLO Trainer:

   ```powershell
   python -m yolo_trainer.cli project --name zapit-batch-1
   ```

   Prosjektet ligger i `yolo_trainer/workspace/projects/zapit-batch-1` med
   `images/`, `labels/`, `annotations/confirmed_negatives.txt` og
   `annotations/inspection_groups.csv`. Nye
   kandidatframes kan legges til samme prosjekt uten å røre merkede bilder:

   ```powershell
   python -m yolo_trainer.cli project --name zapit-batch-1 --add
   ```

   Tillegget er idempotent: bare frames som ikke allerede finnes i
   `manifest.csv` lenkes inn.

3. Merkereglene:

   - én tett boks per synlig funn, med riktig klasse;
   - TK-boksen dekker bare tilkoblingspunktet, RE bare den lokale overgangen;
   - stem i `annotations/confirmed_negatives.txt` = bekreftet negativt bilde.
     Det er den eneste måten å bekrefte et negativt bilde på;
   - tom label-fil uten markering er **ikke** negativ. Den skiller ikke et
     vurdert bilde fra et som bare er lagret uten bokser. Slike bilder holdes
     utenfor, telles som `emptyLabelUnconfirmed` og listes i
     `empty_label_unconfirmed.txt` i datasettmappen;
   - bilde uten label-fil og uten markering er *umerket* og holdes utenfor;
   - uklart bilde skal EXCLUDE, aldri merkes negativt.

   **Prosjekter laget før 17.12.2026** fikk beskjed om at tom label-fil var
   nok. Bygg datasettet, gå gjennom `empty_label_unconfirmed.txt`, og før
   stemmene som virkelig er negative inn i `confirmed_negatives.txt`.

   **Inspeksjonsgrupper.** Før hver `video_id` fra prosjektets `manifest.csv`
   inn i `annotations/inspection_groups.csv`:

   ```csv
   video_id,inspeksjonsgruppe,video_key
   <video_id>,ZZ9001,<SHA-256 eller V-<16 heks>>
   ```

   `inspeksjonsgruppe` er f.eks. AM-koden (`ZZ9001` over er oppdiktet). `video_key` er valgfri, men gjør at
   kopier av samme video under ulike navn havner i samme gruppe. Grupper som
   deler en video (samme `video_id` eller `video_key`), slås sammen. Samme
   `video_id` med to ulike `video_key` avvises.

4. Bygg datasett:

   ```powershell
   python -m yolo_trainer.cli build --project zapit-batch-1 --seed 42
   ```

   Splitten skjer per inspeksjonsgruppe, aldri per videofil. Mangler en video
   gruppe, nektes byggingen (409). `--allow-video-split` bygger likevel for et
   eksperiment, men fryseporten feiler, så datasettet kan ikke trenes. Val og
   test låses med SHA-256 per datasett-ID. `split_manifest.json` har
   `videoGroups`, `groupAliases` og `splitGrouping`.

5. Sjekk fryseporten:

   ```powershell
   python -m yolo_trainer.cli gate --dataset <dataset-id>
   ```

   Porten krever minst 20 bokser per klasse, klasseforhold ≤ 3, minst 20
   bekreftede negativer, hver klasse og negativer i hver splitt, og at hver
   video har inspeksjonsgruppe. Trening nektes til porten er bestått.

6. Start trening:

   ```powershell
   python -m yolo_trainer.cli train --dataset <dataset-id> --epochs 180 --wait
   ```

   Arbeideren kjører alltid bare validering på `val`; `test` brukes ikke til
   modellvalg og røres ikke etter frysing.

## API

| Metode | Sti | Formål |
| --- | --- | --- |
| GET | `/health` | Status, aktiv kjøring og taksonomi |
| GET | `/taxonomies` | Tilgjengelige taksonomier |
| POST | `/videos/scan` | Skann mappe |
| GET | `/videos` | Siste skanneresultater |
| POST | `/frames/extract` | Trekk kandidatframes (sperret mot parallell kjøring) |
| GET | `/frames/summary` | Antall frames per status |
| GET/POST | `/projects` | List / lag prosjekt |
| GET/POST | `/datasets` | List / bygg datasett |
| GET | `/datasets/{id}` | Detaljer, splitt og port |
| GET | `/datasets/{id}/gate` | Fryseport |
| GET/POST | `/runs`, `/train` | Kjøringer / start trening |
| GET | `/runs/{id}` | Status, logg-hale og progresjon |
| POST | `/runs/{id}/stop` | Stopp kjøring |

## Feilsøking

- `torch.cuda.is_available()` er `False`: installer cu128-hjulet på nytt i
  `yolo_trainer\.venv`, og sjekk at NVIDIA-driveren er oppdatert.
- Videoene åpnes ikke (`cv2.VideoCapture` returnerer `False`, ffmpeg sier
  `Invalid argument`): filen er en OneDrive-placeholder som bare finnes i
  skyen (`RECALL_ON_DATA_ACCESS`). Start OneDrive, velg «Alltid behold på
  denne enheten», eller kopier videoene til en lokal disk før uttrekk.
  Serveren registrerer slike filmer som `unreadable` og fortsetter med neste.
- `Datasettet er endret etter frysing`: en fil i `val`/`test` er endret.
  Bygg et nytt datasett med ny ID; ikke rediger låste filer.
- `Fryseporten er ikke bestått`: se `failures` i `gate_report.json` eller
  `/datasets/{id}/gate`.
