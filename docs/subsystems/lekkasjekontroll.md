---
title: Lekkasjekontroll og splitt
type: subsystem
created: 2026-12-17
updated: 2026-12-17
sources:
  - code: app_server/server.mjs
  - code: server/dataset_preparation.py
  - code: training/simulate_freeze_gate.py
  - code: yolo_trainer/dataset.py
  - code: prepare_dataset.py
  - code: training/audit_cross_source_duplicates.py
  - code: training/check_val_contamination.py
verified_at: 9c53f16
---

# Lekkasjekontroll og splitt

Et datasett lekker når samme bilde, samme video eller samme inspeksjon havner på begge sider av train/val/test. Da måler valideringen memorering, ikke generalisering. Repoet har fire steder som splitter data, og de bruker ikke samme regel. Arbeidsreglene for agentene står i `AGENTS.md`, modul 3.

## Splittreglene

| Sted | Gruppe | Regel |
|---|---|---|
| `app_server/server.mjs:428` | inspeksjonsgruppe | `sha256("seed:group") % 100`: under 70 er train, under 85 er val, resten test |
| `server/dataset_preparation.py:159` | inspeksjonsgruppe | samme regel som Node-serveren (speilet) |
| `training/simulate_freeze_gate.py:78` | inspeksjonsgruppe | samme regel, offline uten database |
| `yolo_trainer/dataset.py:104` | `video_id` | gruppene stokkes med `random.Random(seed)` og deles etter brøk; krever minst 3 grupper |
| `prepare_dataset.py:346` | `_group` (inspeksjons-ID fra filnavnet, `prepare_dataset.py:79`) | hele grupper holdes ut til val før oversampling |

> ⚠️ `yolo_trainer` bruker ikke sha256-bucket-regelen. Den stokker `video_id`-grupper med seed og deler etter brøk (`yolo_trainer/dataset.py:104`). Samme seed gir derfor ikke samme splitt i `yolo_trainer` og i appserveren. Sammenlign aldri modeller på tvers av de to uten å sjekke at testgruppene er de samme.

> ⚠️ Bucket-regelen finnes i tre kopier (`app_server/server.mjs:428`, `server/dataset_preparation.py:159`, `training/simulate_freeze_gate.py:78`). Endres én av dem, må de to andre endres i samme commit, ellers gir porten offline et annet svar enn serveren. `app_server/server.mjs` og `server/dataset_preparation.py` er låst for Claude i `CLAUDE.md`.

> ⚠️ I `prepare_dataset.py` skal val holdes ut **før** oversampling (`prepare_dataset.py:346`). Oversampler man først, havner nesten like bilder på begge sider.

## Duplikater med SHA-256

`yolo_trainer/dataset.py:206` hasher hvert valgt bilde og finner hasher som finnes i mer enn én `video_id`. Bygget stoppes da med 409 og de tre første treffene (`yolo_trainer/dataset.py:319`). Samme opptak lastet opp to ganger blir dermed ikke en lekkasje.

`training/audit_cross_source_duplicates.py` sammenligner to bildekilder med SHA-256 over filinnholdet og skriver et manifest. Det sletter og flytter aldri filer; valget av kanonisk kopi tas i et senere byggesteg.

> ⚠️ SHA-256 fanger bare byte-identiske filer. Et nytt uttrekk av samme frame, eller samme bilde lagret på nytt som JPEG, får en annen hash. Splitt per gruppe er derfor hovedvernet, og hash-kontrollen er et ekstra vern.

## Når splitten endres

`training/check_val_contamination.py` finner bilder i et nytt valideringssett som en gammel modell så under trening, og kan skrive et rent delsett. Den forutsetter at `prepare_dataset.py` gir deterministiske filnavn for samme kildedata.

> ⚠️ Har kildedataene endret seg mellom de to kjøringene, kan ikke filnavnene sammenlignes. Da er hele sammenligningen mellom gammel og ny modell ugyldig, ikke bare unøyaktig.

Se også `docs/index.md` for resten av wikien.
