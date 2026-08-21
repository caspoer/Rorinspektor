# Fryseport-verdikt for `fp-tk-re-v1`

Fra: Claude, 2026-08-21. **Revidert to ganger samme dag** — først etter
fullstendig kildekartlegging, deretter etter en TK-stikkprøve.

Kjørt uten database. `app_data/` finnes ikke, så `POST /api/datasets/:id/freeze`
kan ikke kjøres. Gaten er reprodusert offline med
`training/simulate_freeze_gate.py`, som leser policyen fra
`server/dataset_taxonomies.json` og bruker serverens egen splittregel
`sha256(f"{seed}:{group}") % 100` med 70/15/15.

## Kortversjonen

**Gaten passerer på antall. Datasettet bør likevel ikke fryses.**

Alle 1000 testede frø består med god margin. Men en stikkprøve av TK-boksene
viser at tallene ikke representerer reelle funn: ingen av seks undersøkte
bokser fra `D:\Ny mappe` sitter på en synlig tilkobling, og én dekker
tidsstempelet i bildet.

Å fryse på dette grunnlaget vil sannsynligvis gjenta TK-kollapsen fra v3 —
denne gangen med 361 bokser i stedet for 23, altså uten at feilen viser seg
som datamangel.

| | verdi | krav |
|---|---:|---|
| stikkledning (TK) | 361 bokser i 134 grupper | ≥ 20 |
| retningsendring (RE) | 229 bokser i 131 grupper | ≥ 20 |
| klasseforhold | 1,58:1 | ≤ 3:1 |
| bekreftede normalbilder | 837 i 362 grupper | ≥ 20 |
| frø som består (0:1000) | 1000 av 1000 | — |

Splitten ved frø 42:

| split | bilder | grupper | normale | TK | RE |
|---|---:|---:|---:|---:|---:|
| train | 935 | 334 | 578 | 238 | 165 |
| val | 245 | 82 | 163 | 67 | 35 |
| test | 170 | 50 | 96 | 56 | 29 |

## To rettelser underveis

**Første utgave** konkluderte med 23 TK-bokser i 14 grupper og at porten ikke
burde passeres av datamangel. Den bygget på én enkelt kilde,
`D:\YOLO_reannotation_broad_boxes_v1`, fordi det var den eneste eksterne kilden
noe i repoet pekte på. Disken ble aldri kartlagt. `D:\Ny mappe` viste seg å
være originalprosjektet som reannoteringskøen ble klippet ut av, med 713
labelfiler, og `YOLO_normaler_godkjent` inneholdt 837 godkjente normalbilder.

**Andre utgave** talte bokser uten å bruke geometrigaten. Simulatoren bruker nå
de samme grensene som `normalize_bbox` i manifestbyggeren og `MAX_BOX_AREA` /
`MAX_BOX_SIDE` i `server/dataset_preparation.py`. Det er ingen liten detalj:
**237 av 255 RE-bokser i `D:\Ny mappe` avvises for stort areal.** Det er hele
grunnen til at reannoteringskøen finnes — den plukket ut filene der en boks
dekket 50 % eller mer.

## Kildene og hvordan de settes sammen

| kilde | rolle | etter geometrigaten |
|---|---|---|
| `D:\YOLO_reannotation_broad_boxes_v1` | reannoteringskø for 331 filer, har forrang | TK 14 av 20, RE 209 av 227 |
| `D:\Ny mappe` | originalprosjektet, 713 labelfiler | TK 355 av 375, RE 16 av 255 |
| `zapit_tk_re_import_manifest_20260821.json` | Zapit-køen, menneskevurdert | TK 3, RE 6 |
| `D:\YOLO_normaler_godkjent` | 837 godkjente normalbilder | — |

En **tom** labelfil i reannoteringskøen er en beslutning, ikke et hull:
operatøren fjernet boksen med vilje. Simulatoren lar derfor en kilde med
forrang legge beslag på alle filnavn den har en labelfil for, også de tomme,
slik at originalens slettede boks ikke kan snike seg inn igjen.

Tomme labelfiler telles ikke som bekreftede negative. Det krever
`--empty-label-as-negative`, som er av som standard, i tråd med regelen om at
et umerket bilde aldri automatisk er negativt.

Duplikatkontrollen slo ikke ut: ingen byte-identiske bilder på tvers av kildene.

## Stikkprøven

Full dokumentasjon i `tk_stikkprove_20260821/`.

Seks TK-bokser fra `D:\Ny mappe`, spredt over arealfordelingen, undersøkt i full
oppløsning. **Ingen sitter på en synlig tilkobling.** `AM0532` dekker dato- og
adresseoverlegget — nettopp det reannoteringskøens README advarer mot.

Tegnekoden er kontrollert mot reannoteringskøen med samme kode. Der sitter
`AM0323` og `AM0790` presist rundt åpenbare rørmunninger, så feilplasseringen er
reell og ikke en visningsfeil.

Understøttende tall over alle 353 ikke-reannoterte TK-bokser som passerer
geometrigaten: median areal 0,142, 33 % over 0,20, og **41 % tangerer
billedkanten** — som forventes av tilfeldig plasserte bokser, ikke av bokser
tegnet rundt en observasjon inne i røret.

Uavhengig bekreftelse: 38 rammer i `zapit_bilder/yoloyolo/YOLO_Trainer_Project/`
har en TK-boks, og de 16 som har vært gjennom Zapit-vurderingskøen overlevde
**ingen** som TK. Fire ble `REx1`, tolv `EXCLUDE`.

Kontrollutvalget viser at heller ikke reannoteringskøen kan overtas ukritisk:
to av seks er utvetydig riktige, resten er tvilsomme eller vanskelige å bekrefte.

## Anbefaling

Ikke frys, og ikke tren. Fryseporten er ikke lenger blokkeringen — kvaliteten
på fasiten er det.

1. **Bekreft at `YOLO_normaler_godkjent` er eksplisitt godkjente negative.**
   Mappenavnet sier det, og prosjektet skiller tydelig:
   `YOLO_rorobservasjoner_v3_positive/unreviewed_negative_candidates.csv` gir
   hver rad status `UNREVIEWED_DO_NOT_TRAIN_AS_NEGATIVE`. Men regelen krever en
   eksplisitt bekreftelse, ikke en slutning fra et mappenavn.

2. **Gjennomgå TK-fasiten.** Med 41 % kantberøring og 0 av 6 i stikkprøven bør
   hele TK-settet vurderes, ikke stikkprøves videre. 361 bokser over 134
   grupper er en betydelig, men håndterbar jobb — Zapit-køen på 115 rader ble
   gjennomgått på én økt. Verktøyet finnes: `training/render_proposed_boxes.py`
   tegner kandidatbokser med samme validering som importen.

3. **Vurder om RE trenger samme behandling.** Reannoteringskøen leverer 209 av
   de 229 RE-boksene, og den er gjennomgått. Men kontrollutvalget antyder at
   gjennomgangen ikke var jevn.

Steg 11 i arbeidslisten bør leses om: det som mangler er ikke mer TK-data, men
gjennomgang av den TK-dataen som finnes.

## Ukartlagte kilder

`YOLO_rorobservasjoner_v1_full/v2/v3/v3_positive/v4` — v4 alene har 1484
labelfiler under `labels/train` og `labels/test`. `v3_positive` og `v1_full`
bruker et enklasseskjema (`observasjon`) og er neppe direkte brukbare for TK/RE.
`YOLO_annotation_priority_v1` har 1063 bilder i klassemapper, blant dem `RB`,
`RE`, `Forskjøvet_skjøt`, `Hindring`, `Rust_Korrosjon` og `Deformasjon` — mest
relevant for RB/FS-utvidelsen. I tillegg `YOLO_Trainer_Projectq323`,
`Zapit_midframes_*` og `Zapit_random_frame_candidates_*`.

## Reproduksjon

```bash
python training/simulate_freeze_gate.py --yolo-source "D:/YOLO_reannotation_broad_boxes_v1" --yolo-source "D:/Ny mappe" --first-source-wins --source-class 3=stikkledning --source-class 5=retningsendring --manifest ".codex_review/zapit_tk_re_import_manifest_20260821.json" --negatives "D:/YOLO_normaler_godkjent" --seed 42 --seed-sweep 0:1000
```

Simulatoren skriver ingenting. Den henter policyen fra taksonomikontrakten, så
den kan ikke drifte fra `frozenDatasetManifest` i `app_server/server.mjs` uten
at kontrakten selv endres. Splittregelen er den samme som i
`server/dataset_preparation.py:157-164` og `app_server/server.mjs:409-414`.
