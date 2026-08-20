# Resultat: flerklasse-YOLO, 19. august 2026

## Konklusjon

Datasettet kan bygges, splittes og trenes ende-til-ende på GPU. Modellen er likevel ikke klar for praktisk bruk. På det låste testsettet fikk den `mAP50 = 0.0350` og `mAP50-95 = 0.0128`. Ved vanlig konfidensgrense finner den nesten ingen observasjoner; ved lavere grense får særlig RE høy gjenfinning, men svært mange falske positive.

Dette er derfor en vellykket test av arbeidsflyten, men ikke en vellykket produksjonsmodell.

## Ferdigstilt datasett

- 352 bilder i manifestet
- 9 bilder ekskludert som usikre
- 343 treningskandidater
- 305 bilder med én eller flere observasjoner
- 38 bekreftede negative bilder med tom label-fil
- 339 bokser totalt
- Ingen manglende label-filer eller ugyldige YOLO-koordinater blant treningskandidatene

Klassefordeling i hele det ferdige datasettet:

| Klasse | Antall bokser |
|---|---:|
| KM | 27 |
| TK | 27 |
| RB | 6 |
| RE | 232 |
| Hindring | 8 |
| Rust_Korrosjon | 26 |
| VN | 1 |
| Forskjøvet-skjøt | 2 |
| BMF | 6 |
| ME | 4 |

## Datasplitt

Bildene ble gruppert etter inspeksjon (`AMxxxx`) før splitting, slik at bilder fra samme inspeksjon ikke lekker mellom settene.

| Sett | Bilder | Grupper | Negative | Bokser |
|---|---:|---:|---:|---:|
| Trening | 245 | 112 | 28 | 241 |
| Validering | 45 | 25 | 4 | 46 |
| Låst test | 53 | 28 | 6 | 52 |

## Trening

- Modell: YOLO26n
- Bildeoppløsning: 640 px
- Batch: 16
- GPU: NVIDIA GeForce RTX 5070 Laptop GPU
- Maksimum: 60 epoker
- Tidlig stopp: epoke 42
- Beste kontrollpunkt: epoke 2
- Kjøretid: omtrent 3 minutter

At beste kontrollpunkt kom allerede i epoke 2, mens treningstapet fortsatte å falle og valideringstapet ikke forbedret seg, er et tydelig tegn på overtilpasning og utilstrekkelig generalisering.

## Låst testresultat

| Mål | Resultat |
|---|---:|
| Presisjon | 0.00340 |
| Gjenfinning | 0.33804 |
| mAP50 | 0.03500 |
| mAP50-95 | 0.01279 |

Testsettet er nå brukt én gang og bør ikke brukes til videre modellvalg eller finjustering.

## Hovedårsaker

1. Klassefordelingen er ekstremt skjev: RE har 232 bokser, mens flere klasser bare har 1–8.
2. Det finnes for få uavhengige inspeksjoner for de sjeldne klassene til å lage representative trenings-, validerings- og testsett.
3. RE beskriver en retningsendring i hovedrøret. Dette er ofte et globalt/geometrisk fenomen, ikke et tydelig avgrenset objekt. En vanlig objektboks er derfor vanskelig å lære dersom boksregelen ikke er helt ensartet.
4. Valideringssettet inneholder bare én RB-observasjon. Denne ga høy score tidlig og påvirket valg av beste kontrollpunkt uforholdsmessig mye.
5. Modellen trenger flere vanskelige negative eksempler: normale kurver, skygger, sidekoblinger, kamerabevegelse og uklare partier som kan ligne RE.

## Anbefalt neste iterasjon

1. Frys det nåværende testsettet. Ikke se på eller bruk testresultatet igjen før en ny kandidatmodell er ferdig.
2. Standardiser RE-regelen: boksen skal dekke selve overgangspartiet fra første tydelige retningsendring til siste tydelige retningsendring, uten å dekke store deler av røret eller mørk bakgrunn.
3. Vurder å gjøre RE til en egen oppgave, for eksempel bilde-/segmentklassifisering eller kurve-/senterlinjeanalyse, dersom fenomenet ikke lar seg lokalisere stabilt med én boks.
4. Samle flere uavhengige observasjoner. Som praktisk minimum bør hver klasse ha omtrent 50–100 positive treningsbilder og 15–20 uavhengige observasjoner i både validering og test. 200+ treningseksempler per klasse er bedre for variasjonene i rørinspeksjon.
5. Tren først en avgrenset modell på de mest brukbare klassene, eksempelvis RE, KM, TK og Rust_Korrosjon, eller start med én binær modell for «observasjon / ingen observasjon».
6. Bruk klassebalansering eller oversampling først når det faktisk finnes nok varierte originaleksempler; kopiering alene kan ikke erstatte nye inspeksjoner.

## Viktige filer

- Modell: `D:/rorinspektor/runs/reannotation_multiclass/yolo26n_640_e60_20260819/weights/best.pt`
- Valideringsmålinger: `D:/rorinspektor/runs/reannotation_multiclass/yolo26n_640_e60_20260819/validation_metrics.json`
- Låst test: `D:/rorinspektor/runs/reannotation_multiclass/yolo26n_640_e60_20260819/locked_test_metrics.json`
- Datasettstatistikk: `D:/rorinspektor/training_run/reannotation_multiclass_v3/dataset_stats.json`
- Sluttkontroll av labels: `D:/rorinspektor/.codex_review/final_label_validation.json`
- Ekskluderte bilder: `D:/rorinspektor/.codex_review/training_exclusions.csv`
- Sikkerhetskopi av tidligere labels: `D:/rorinspektor/.codex_review/labels_before_final_merge_20260819`
