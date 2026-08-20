# FP – fornyingspunkt: treningsresultat 19. august 2026

## Oppgave

TK og RE ble slått sammen til én avledet YOLO-klasse, `FP_Fornyingspunkt`. Masterlabelene er uendret, og opprinnelig subtype er bevart for separat evaluering.

## Datasett

| Sett | Unike bilder | Treningsrader | FP-bokser | TK | RE | Negative bilder |
|---|---:|---:|---:|---:|---:|---:|
| Trening | 245 | 284 | 232 | 64 etter oppvekting, 16 originale | 168 | 70 |
| Validering | 45 | 45 | 38 | 5 | 33 | 9 |
| Sammenlignings-holdout | 53 | 53 | 37 | 6 | 31 | 16 |

Det finnes ingen inspeksjonsgruppe-lekkasje. TK-positive treningsbilder ble vist fire ganger i treningsdelen med vanlig bildeaugmentering. Validering og holdout ble ikke repetert eller balansert.

## Trening

- Modell: YOLO26n
- Oppløsning: 640
- Batch: 16
- GPU: NVIDIA GeForce RTX 5070 Laptop GPU
- Planlagt: 80 epoker
- Tidlig stopp: 78 epoker
- Beste kontrollpunkt: epoke 38
- Valideringsvalgt confidence: `0.16016016016016016`

## Validering

| Måling | Resultat |
|---|---:|
| Presisjon | 0.4010 |
| Recall | 0.3421 |
| mAP50 | 0.2569 |
| mAP50–95 | 0.0739 |

## Sammenlignings-holdout

Holdouten er den samme som i tidligere flerklasseforsøk. Den er fortsatt treningsfri, men er ikke lenger en urørt slutt-test fordi resultatene fra forrige modell allerede var inspisert.

| Måling | Resultat |
|---|---:|
| Presisjon, PR-kurve | 0.3388 |
| Recall, PR-kurve | 0.5135 |
| mAP50 | 0.3106 |
| mAP50–95 | 0.1163 |

Ved den frosne valideringsterskelen og IoU minst 0.5:

| Måling | Resultat |
|---|---:|
| Prediksjoner | 41 |
| Sanne treff | 15 |
| Falske positive | 26 |
| Presisjon | 0.3659 |
| Recall | 0.4054 |
| Falske positive per bilde | 0.4906 |

Subtypekontroll:

| Subtype | Bokser | Treff | Boks-recall | Grupper | Grupper med treff |
|---|---:|---:|---:|---:|---:|
| TK | 6 | 0 | 0.000 | 4 | 0 |
| RE | 31 | 15 | 0.484 | 20 | 10 |

## Konklusjon

FP-sammenslåingen forbedret samlet deteksjon betydelig sammenlignet med flerklassemodellen, men forbedringen kommer fra RE. Modellen har ingen offisielle TK-treff. En diagnostisk kjøring ved confidence `0.001` fant ett plausibelt TK-signal under terskelen, fire responser på feil struktur og én inkonsistent/bred TK-fasitboks.

FP-modellen er derfor ikke klar til å registrere og telle tilkoblinger som separate rapporteringsobservasjoner. Neste versjon bør bruke to interne treningsklasser, TK og RE, aggregert til FP etter inferens, og balansere unike TK-inspeksjonsgrupper i stedet for primært å duplisere enkeltbilder.

## Filer

- Modell: `D:/rorinspektor/runs/fp_fornyingspunkt/yolo26n_fp_640_e80_20260819/weights/best.pt`
- Validering: `D:/rorinspektor/runs/fp_fornyingspunkt/yolo26n_fp_640_e80_20260819/validation_metrics.json`
- Subtyperapport: `D:/rorinspektor/runs/fp_fornyingspunkt/yolo26n_fp_640_e80_20260819_subtype_eval/fp_subtype_metrics.json`
- TK-diagnostikk: `D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/TK_MISS_VISUAL_REVIEW.md`
- Avledet datasett: `D:/rorinspektor/training_run/fp_fornyingspunkt_v1`
- Datasettbygger: `D:/rorinspektor/training/build_fp_dataset_v1.py`
- Subtype-evaluator: `D:/rorinspektor/training/evaluate_fp_subtypes.py`
- TK-diagnostikkgenerator: `D:/rorinspektor/training/render_tk_miss_diagnostics.py`
