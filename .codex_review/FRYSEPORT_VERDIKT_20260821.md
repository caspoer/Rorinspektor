# Fryseport-verdikt for `fp-tk-re-v1`

Fra: Claude, 2026-08-21. **Revidert samme dag etter fullstendig kildekartlegging.**

Kjørt uten database. `app_data/` finnes ikke, så `POST /api/datasets/:id/freeze`
kan ikke kjøres. Gaten er reprodusert offline med
`training/simulate_freeze_gate.py`, som leser policyen fra
`server/dataset_taxonomies.json` og bruker serverens egen splittregel
`sha256(f"{seed}:{group}") % 100` med 70/15/15.

## Rettelse av første versjon

Den første utgaven av dette verdiktet konkluderte med at det bare fantes 23
TK-bokser i 14 grupper, og at porten derfor ikke burde passeres. **Den
konklusjonen var feil.** Den bygget på én enkelt kilde,
`D:\YOLO_reannotation_broad_boxes_v1`, fordi det var den eneste eksterne
kilden noe i repoet pekte på. Jeg kartla aldri disken.

Casper spurte om `D:\Ny mappe` var sjekket. Det var den ikke. Den viste seg å
være **originalprosjektet** som reannoteringskøen ble klippet ut av, med 713
labelfiler og 375 TK-bokser. På samme disk lå også `YOLO_normaler_godkjent`
med 837 operatørgodkjente normalbilder — nettopp de bekreftede negativene
første utgave meldte som manglende.

## Kortversjonen

**Gaten passerer, komfortabelt.** Alle 1000 testede frø består. Klassene er
nesten i balanse, og både val og test har solid TK-dekning.

| | verdi | krav |
|---|---:|---|
| stikkledning (TK) | **379 bokser** i 136 grupper | ≥ 20 |
| retningsendring (RE) | **252 bokser** i 137 grupper | ≥ 20 |
| klasseforhold | **1,50:1** | ≤ 3:1 |
| bekreftede normalbilder | **837** i 362 grupper | ≥ 20 |
| frø som består (0:1000) | **1000 av 1000** | — |

Splitten ved frø 42:

| split | bilder | grupper | normale | TK | RE |
|---|---:|---:|---:|---:|---:|
| train | 957 | 337 | 578 | 248 | 180 |
| val | 253 | 82 | 163 | 71 | 41 |
| test | 176 | 50 | 96 | 60 | 31 |

71 TK-bokser i val og 60 i test er et helt annet grunnlag enn v3-kjøringen,
som hadde 3 i hver og traff 0 av 3. Ingen frø-jakt er nødvendig; standardfrøet
holder.

## Kildene og hvordan de settes sammen

| kilde | rolle |
|---|---|
| `D:\Ny mappe` | originalprosjektet, 713 labelfiler, 12-klasseskjema |
| `D:\YOLO_reannotation_broad_boxes_v1` | reannoteringskø for 331 av dem, autoritativ for sine filer |
| `.codex_review/zapit_tk_re_import_manifest_20260821.json` | Zapit-køen, 9 menneskevurderte poster |
| `D:\YOLO_normaler_godkjent` | 837 operatørgodkjente normalbilder |

Reannoteringskøen har forrang. Dens `README.md` beskriver en menneskelig
gjennomgang: slett den gamle store boksen, tegn én tett boks rundt den faktiske
observasjonen, og hvis det ikke er en observasjon, slett boksen og la bildet stå
uten label. Alle 331 filnavn finnes i originalprosjektet.

Det betyr at en **tom** labelfil i reannoteringskøen er en beslutning, ikke et
hull: operatøren fjernet boksen med vilje. Simulatoren respekterer dette — en
kilde med forrang legger beslag på alle filnavn den har en labelfil for, også de
tomme, slik at originalens slettede boks ikke kan snike seg inn igjen. Uten den
regelen ble beholdningen feilaktig 381 TK i stedet for 379.

20 av TK-boksene i originalprosjektet faller på geometrigaten (`w,h ≤ 0.9`,
`areal ≤ 0.45`, helt innenfor bildet) og telles ikke med.

Duplikatkontrollen slo ikke ut: ingen byte-identiske bilder på tvers av kildene.

## To ting som må bekreftes før frysing

**1. At `YOLO_normaler_godkjent` faktisk er godkjente negative.**
Mappenavnet sier det, og prosjektet skiller tydelig: `YOLO_rorobservasjoner_v3_positive`
har en `unreviewed_negative_candidates.csv` der hver rad har status
`UNREVIEWED_DO_NOT_TRAIN_AS_NEGATIVE` og peker tilbake på `D:\Ny mappe\images`.
Skillet mellom godkjent og uvurdert er altså etablert praksis her. Men
prosjektregelen er at et umerket bilde aldri automatisk er negativt, så dette
bør bekreftes eksplisitt før de 837 brukes som fasit.

Simulatoren teller derfor **ikke** tomme labelfiler som negative. Det krever
`--empty-label-as-negative`, som er av som standard.

**2. Hvor grundig originalprosjektets labels er gjennomgått.**
`D:\Ny mappe` har ingen README, bare `project.json`. At reannoteringskøen bare
plukket ut filene med en boks som dekket 50 % eller mer, tilsier at resten ble
ansett som brukbare — men det er en slutning, ikke et dokumentert kvalitetsstempel.

Det finnes ett moteksempel verdt å ta med: 38 rammer i
`zapit_bilder/yoloyolo/YOLO_Trainer_Project/labels/` har en TK-boks, og de 16 av
dem som har vært gjennom Zapit-vurderingskøen overlevde **ingen** som TK — fire
ble `REx1` og tolv `EXCLUDE`. Det var et annet prosjekt med et annet
annoteringsopplegg, men det viser at rå TK-merking i dette materialet har vært
upålitelig minst én gang.

Med 379 TK-bokser er det uansett rom for å stikkprøve. En gjennomgang av for
eksempel 30 tilfeldige TK-bokser fra originalprosjektet vil si mye om
kvaliteten før man binder seg.

## Kilder som ikke er kartlagt

Kartleggingen av `D:\` avdekket flere prosjekter som ikke er undersøkt, og som
kan inneholde mer materiale:

- `YOLO_rorobservasjoner_v1_full`, `v2`, `v3`, `v3_positive`, `v4` — v4 alene
  har 1484 labelfiler under `labels/train` og `labels/test`. `v3_positive` og
  `v1_full` bruker et enklasseskjema (`observasjon`), så de er neppe direkte
  brukbare for TK/RE.
- `YOLO_annotation_priority_v1` — 1063 bilder sortert i klassemapper, blant dem
  `RB`, `RE`, `Forskjøvet_skjøt`, `Hindring`, `Rust_Korrosjon`, `Deformasjon`.
  Ser mest relevant ut for den senere RB/FS-utvidelsen.
- `YOLO_Trainer_Projectq323`, `Zapit_midframes_*`, `Zapit_random_frame_candidates_*`.

De er ikke nødvendige for å passere gaten nå, men bør kartlegges før man
konkluderer om hva prosjektet totalt har av data.

## Anbefaling

Gaten er ikke lenger blokkeringen. Rekkefølgen bør være:

1. Bekreft at `YOLO_normaler_godkjent` er eksplisitt godkjente negative.
2. Stikkprøv TK-kvaliteten i originalprosjektet før datasettet fryses.
3. Bygg datasettutkastet av de fire kildene med reannoteringskøen først, frys
   med frø 42, og tren.

Steg 11 i arbeidslisten — «samle mer TK-data hvis porten eller gruppefordelingen
er for svak» — er ikke lenger nødvendig for å komme gjennom porten.

## Reproduksjon

```bash
python training/simulate_freeze_gate.py --yolo-source "D:/YOLO_reannotation_broad_boxes_v1" --yolo-source "D:/Ny mappe" --first-source-wins --source-class 3=stikkledning --source-class 5=retningsendring --manifest ".codex_review/zapit_tk_re_import_manifest_20260821.json" --negatives "D:/YOLO_normaler_godkjent" --seed 42 --seed-sweep 0:1000
```

Simulatoren skriver ingenting. Den henter policyen fra taksonomikontrakten, så
den kan ikke drifte fra `frozenDatasetManifest` i `app_server/server.mjs` uten
at kontrakten selv endres. Splittregelen er den samme som i
`server/dataset_preparation.py:157-164` og `app_server/server.mjs:409-414`.
