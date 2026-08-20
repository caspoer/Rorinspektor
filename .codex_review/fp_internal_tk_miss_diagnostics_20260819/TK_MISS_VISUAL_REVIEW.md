# Visuell TK-misskontroll – intern TK/RE-variant, 19. august 2026

## Protokoll

- Offisiell, valideringsvalgt og deretter frosset confidence: `0.1760745793581009`
- Diagnostisk confidence: `0.001`
- Offisielt treffkrav: IoU minst `0.5`
- Testsettet ble først lastet etter at terskelen var valgt på validering.
- Den lave terskelen er bare diagnostisk og er ikke brukt til terskelvalg.
- Grønn er TK-fasit, blå er frosne prediksjoner, oransje er lavterskelprediksjoner, og magenta er prediksjonen med høyest IoU til TK-fasit.
- Intern klasse `0` er TK og intern klasse `1` er RE.

## Resultat

Etter fasitkontrollen finnes to gyldige TK-bokser i sammenligningstesten. Begge tilhører samme inspeksjonsgruppe, `AM0336`. Ingen av dem er et offisielt treff.

| Bilde | Frozen nærmest | Low nærmest | Klassifisering |
|---|---:|---:|---|
| `AM0336_e6c8799b_5f1b37d5` | RE, conf `0.7047`, IoU `0.0167` | RE, conf `0.0053`, IoU `0.0296` | 4 – Feil struktur |
| `AM0336_ea1a1eca_9b62f516` | ingen | TK, conf `0.0014`, IoU `0.4774` | 2 – Lav confidence |

## 1. Feil struktur

![TK-miss 1](D:/rorinspektor/.codex_review/fp_internal_tk_miss_diagnostics_20260819/tk_01_AM0336_e6c8799b_5f1b37d5.jpg)

Modellen gir en sterk RE-prediksjon på den mørke hovedrørsfortsettelsen under TK-fasiten. IoU er bare `0.0167`. Lavterskelkjøringen fortsetter å markere hovedrøret og gir ingen lokal TK-respons. Dette er kategori 4, feil struktur.

## 2. Lav confidence med sekundær lokaliseringsfeil

![TK-miss 2](D:/rorinspektor/.codex_review/fp_internal_tk_miss_diagnostics_20260819/tk_02_AM0336_ea1a1eca_9b62f516.jpg)

Ved den frosne terskelen finnes ingen prediksjon. Ved `0.001` produserer modellen en intern TK-prediksjon i riktig overordnede område med confidence `0.0014`. IoU er `0.4774`, rett under treffkravet. Primærklassifiseringen er kategori 2, lav confidence, med lokalisering som sekundært problem.

## Tolkning

Separat intern TK/RE-trening og gruppebasert TK-oversampling ga ikke et pålitelig TK-treff. Det finnes et svært svakt TK-signal i ett av de to gjenværende bildene, men ingen respons på det andre. Begge testeksemplene kommer fra samme inspeksjonsgruppe, så testgrunnlaget er for lite til en robust TK-konklusjon. Neste forbedring bør prioritere flere unike, tydelig annoterte TK-grupper framfor mer duplisering av de samme 11 treningsgruppene.
