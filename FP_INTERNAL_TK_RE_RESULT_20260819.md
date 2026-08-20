# Ekte trening: intern TK/RE-variant – 19. august 2026

## Konklusjon

Varianten forbedrer samlet operativ FP-deteksjon på det korrigerte sammenligningssettet, men løser ikke TK. Med hver modells valideringsfrosne terskel øker operative treff fra 15 til 17 uten flere falske positive. TK er fortsatt 0 treff.

| Måling på korrigert sammenligningstest | Baseline | Intern TK/RE-variant |
|---|---:|---:|
| Frosset terskel | `0.1601601602` | `0.1760745794` |
| GT-bokser | 33 | 33 |
| Prediksjoner | 38 | 40 |
| Treff | 15 | 17 |
| Falske positive | 23 | 23 |
| Precision | 0.3947 | 0.4250 |
| Recall | 0.4545 | 0.5152 |
| F1 | 0.4225 | 0.4658 |
| RE-bokser truffet | 15/31 | 17/31 |
| RE-grupper truffet | 10/20 | 11/20 |
| TK-bokser truffet | 0/2 | 0/2 |
| TK-grupper truffet | 0/1 | 0/1 |

F1 øker med `0.0432` absolutte poeng. Recall øker med `0.0606`, precision med `0.0303`, og antall falske positive er uendret.

## Trening

- Modell: YOLO26n, startet fra samme `yolo26n.pt` som baseline
- Bildeformat: 640
- Batch: 16
- Planlagte/gjennomførte epoker: 80/80
- Beste checkpoint: epoke 40
- Seed: 42, deterministic
- Interne klasser: `0=TK`, `1=RE`
- Operativ aggregasjon: `TK + RE = FP_Fornyingspunkt`
- Train: 245 unike bilder, 336 treningsrader, 112 grupper
- Gruppebasert TK-repeat: 8, beregnet fra 11 TK-grupper mot 86 RE-grupper
- Effektive treningsbokser: TK 128, RE 168
- Val/test ble ikke oversamplet
- Samme frosne gruppe-split som baseline

## Validering

- Internklasse-mAP50: `0.1573`
- Internklasse-mAP50–95: `0.0365`
- TK: 5 bokser, intern recall `0`, mAP50 `0.0093`
- RE: 33 bokser, intern recall `0.3636`, mAP50 `0.305`
- Operativ FP-terskel valgt på validering: `0.1760745793581009`
- Operativ validerings-F1 ved terskelen: `0.3429`
- Testdata ble ikke brukt til terskelvalg eller balansering

## TK-diagnose

Etter fasitkontrollen gjenstår to TK-bokser, begge fra gruppen `AM0336`:

1. Én miss er feil struktur: modellen predikerer RE på hovedrøret med confidence `0.7047` og IoU `0.0167`.
2. Én miss har et svakt TK-signal ved diagnostisk terskel: confidence `0.0014`, IoU `0.4774`, men ingen prediksjon ved offisiell terskel.

## Beslutning

Varianten er en bedre samlet FP-modell enn baseline på det korrigerte sammenligningssettet, men den skal ikke omtales som en fungerende TK-detektor. Mer oversampling av de samme bildene anbefales ikke. TK-boksene må være konsistente rundt den faktiske synlige tilkoblingen, uavhengig av hvorfor den rapporteres eller hvilket tiltak som eventuelt velges senere.
