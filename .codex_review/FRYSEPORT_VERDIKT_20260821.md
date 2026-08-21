# Fryseport-verdikt for `fp-tk-re-v1`

Fra: Claude, 2026-08-21.

Kjørt uten database. `app_data/` finnes ikke, så `POST /api/datasets/:id/freeze`
kan ikke kjøres. Gaten er i stedet reprodusert offline med
`training/simulate_freeze_gate.py`, som leser policyen fra
`server/dataset_taxonomies.json` og bruker serverens egen splittregel
`sha256(f"{seed}:{group}") % 100` med 70/15/15.

## Kortversjonen

**Gaten kan passere.** Med alt tilgjengelig gjennomgått materiale slått sammen
og RE begrenset til 69 bokser består 721 av 1000 frø.

**Men den bør ikke passeres ennå,** av to grunner:

1. De 42 normalbildene er *kandidater*, ikke eksplisitt bekreftede. Policyen
   krever bekreftede negative, og prosjektregelen er at et umerket bilde
   aldri automatisk er negativt. Dette er den eneste harde gjenstående
   blokkeringen.
2. TK har 23 bokser totalt. Splitten tvinger fram et valg mellom skjør
   evaluering og utsultet trening. Ingen av delene gir en modell som kan
   aktiveres.

## Beholdning etter full gjennomgang

| kilde | TK-bokser | RE-bokser | normalbilder | status |
|---|---:|---:|---:|---|
| `D:\YOLO_reannotation_broad_boxes_v1` | 20 | 227 | 42 | menneskelig reannotert |
| Zapit-køen (manifest 20260821) | 3 | 6 | 0 | menneskelig vurdert |
| **sum** | **23** | **233** | **42** | |

TK ligger i 14 inspeksjonsgrupper, RE i 129. Ingen byte-identiske bilder på
tvers av de to kildene — duplikatkontrollen i simuleringen slo ikke ut.

Den eksterne kilden er ikke rå maskinannotering. `README.md` der beskriver en
reannoteringskø der operatøren skulle slette den gamle store boksen og tegne én
tett boks rundt den faktiske observasjonen, eller slette boksen helt hvis det
ikke var en observasjon. De 20 TK-boksene er altså kvalitetssikret.

## Gatens regnestykke

Policyen er `minBoxesPerClass: 20`, `maxClassRatio: 3`,
`minConfirmedNegatives: 20`, `requireEveryClassInEverySplit: true`,
`requireNegativesInEverySplit: true`.

TK er over minimum med 23. Den eneste bindende skranken er forholdstallet:
233 RE mot 23 TK er 10,13:1, langt over 3:1. Løsningen er ikke mer RE, men
**mindre** RE — taket blir 3 × 23 = 69.

Kappingen dropper hele inspeksjonsgrupper, aldri deler av en gruppe, og
beskytter alle grupper som inneholder en menneskevurdert Zapit-post
(`--protect-origin manifest`). Uten den beskyttelsen ble `AM1804`, altså
ZAP-0099, kappet bort.

Med frø 42:

| split | bilder | grupper | normale | TK | RE |
|---|---:|---:|---:|---:|---:|
| train | 77 | 58 | 12 | 17 | 51 |
| val | 18 | 16 | 6 | 3 | 9 |
| test | 36 | 7 | 24 | 3 | 9 |

Forhold 3,00:1, 42 normalbilder, alle klasser og normalbilder til stede i alle
tre splitter. **Gaten består.**

## Hvorfor den likevel ikke bør passeres

### TK-volumet tvinger fram et umulig valg

Med bare 23 TK-bokser kan man ikke få både brukbar trening og brukbar
evaluering. Frø-sveipet viser hele spekteret:

| frø | TK train | TK val | TK test |
|---:|---:|---:|---:|
| 42 (standard) | 17 | 3 | 3 |
| 8 | 9 | 7 | 7 |
| 387 | 7 | 7 | 9 |
| 643 | 6 | 8 | 9 |

Av 721 beståtte frø gir bare ett eneste 8 TK-bokser i både val og test, og det
frøet lar modellen lære TK fra 6 bokser. Motsatt gir standardfordelingen 17
bokser å lære av, men bare 3 å måle på i hver splitt.

Det er nøyaktig samme grunnlag som v3-kjøringen, som hadde TK 3 i val og 3 i
test — og traff **0 av 3** på test. `FP_INTERNAL_TK_RE_RESULT_20260819.md` og
`TRAINING_RESULT_20260819.md` viser det samme: TK har aldri produsert en
eneste offisiell deteksjon i noen kjøring.

Det er ikke en tilfeldighet som en ny trening kan rette opp. Aktivering krever
at både TK og RE har minst ett treff (`app_server/server.mjs:2018-2027`), så en
modell trent på dette grunnlaget vil etter all sannsynlighet være
aktiveringsudyktig av samme grunn som forrige gang.

### Normalbildene er ikke bekreftet

Simuleringen teller 42 normalbilder fordi de har tom labelfil. Serveren teller
bare poster med `is_negative = 1`, satt gjennom en eksplisitt operatørhandling.
Tom label er ikke bekreftelse. Før frysing må minst 20 av de 42 bekreftes
enkeltvis, og minst ett i hver splitt.

Merk også at fordelingen er skjev: ved frø 42 havner 24 av 42 normalbilder i
test og bare 12 i train. Det bør vurderes ved valg av frø.

## Hvor mer TK kan hentes

Målet bør være rundt **70 TK-bokser fordelt på minst 30 grupper**. Det gir
omtrent 50 i train og 10 i hver av val og test ved 70/15/15 — nok til at et
TK-treff er mulig og at metrikken ikke er degenerert. Det er omtrent en
tredobling fra dagens 23.

Tre kilder, med ærlige forventninger:

**1. 22 uvurderte TK-merkede rammer i 14 grupper.**
`zapit_bilder/yoloyolo/YOLO_Trainer_Project/labels/` har 97 labelfiler i
13-klasseskjemaet, hvorav 38 har en TK-boks. De overlapper ikke i det hele tatt
med reannoteringskilden. Alle 97 har matchende bilder i `zapit_bilder/images/`.

Men treffraten er dårlig dokumentert på verste måte: 16 av de 38 TK-merkede
rammene har allerede vært gjennom vurderingskøen, og **ingen av dem overlevde
som TK**. Fire ble omgjort til `REx1` og tolv til `EXCLUDE`. De resterende 22
bør vurderes, men forventet utbytte er lavt.

Disse 97 filene lå i `_to_delete_20260821_022259/` og har aldri vært sporet i
git. Hadde karantenemappen blitt slettet, ville de vært tapt uten
gjenopprettingsvei.

**2. Fire ekte inspeksjonsvideoer** i `D:\Ny mappe (2)` — tre `.avi` og én
`.mp4`, til sammen omtrent 550 MB. `/extract-frames` i `server/main.py` håndterer
`.avi` via OpenCV. Dette er den eneste kilden til reelt nytt materiale.

**3. Det brede Zapit-arkivet.** `zapit_bilder/` inneholder 9806 bilder, men bare
625 ligger i `images/`, og vurderingskøen dekket 115 rammer. Resten er ikke
kartlagt for TK.

## Anbefaling

Ikke frys datasettet nå, og ikke start trening. Rekkefølgen bør være:

1. Bekreft normalbildene eksplisitt — minst 20 av de 42 kandidatene.
2. Vurder de 22 uvurderte TK-rammene, med lav forventning.
3. Hent nytt TK-materiale fra videoene, som er den eneste reelle kilden til
   volum.
4. Kjør denne simuleringen på nytt. Frys først når TK er nær 70 bokser og
   både val og test får minst 10.

Hvis dere likevel vil fryse på dagens grunnlag, er frø 42 det minst dårlige
valget: det bevarer 17 TK-bokser til trening. Da må det være uttalt at
evalueringen hviler på 3 TK-bokser per splitt og at aktivering sannsynligvis
ikke vil være mulig.

## Reproduksjon

```bash
python training/simulate_freeze_gate.py --yolo-source "D:/YOLO_reannotation_broad_boxes_v1" --source-class 3=stikkledning --source-class 5=retningsendring --manifest ".codex_review/zapit_tk_re_import_manifest_20260821.json" --cap retningsendring=69 --protect-origin manifest --seed 42 --seed-sweep 0:1000
```

Simulatoren skriver ingenting. Den henter policyen fra taksonomikontrakten, så
den kan ikke drifte fra `frozenDatasetManifest` i `app_server/server.mjs` uten
at kontrakten selv endres. Splittregelen er den samme som i
`server/dataset_preparation.py:157-164` og `app_server/server.mjs:409-414`.
