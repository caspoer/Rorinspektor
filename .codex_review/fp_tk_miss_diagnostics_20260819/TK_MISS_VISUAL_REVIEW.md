# Visuell TK-misskontroll – FP-modell, 19. august 2026

## Protokoll

- Offisiell, frosset confidence: `0.16016016016016016`
- Diagnostisk lav confidence: `0.001`
- Offisielt treffkrav: IoU minst `0.5`
- Den lave terskelen brukes bare for å undersøke om et TK-signal finnes. Den er ikke brukt til terskelvalg.
- Fasit er grønn, frosne prediksjoner er blå, lavterskelprediksjoner er oransje, og prediksjonen med høyest IoU til TK-fasit er magenta.

## Konklusjon

Ingen av de seks TK-fasitboksene er et offisielt treff. Kontrollen fant heller ingen evaluatorfeil.

| Bilde | Frozen nærmest (conf / IoU) | Low nærmest (conf / IoU) | Klassifisering |
|---|---:|---:|---|
| AM0336_d794281d_364aa21d | 0.6594 / 0.1786 | 0.0115 / 0.1930 | 4 – Feil struktur |
| AM0336_e6c8799b_5f1b37d5 | 0.1681 / 0.0636 | 0.0019 / 0.0756 | 4 – Feil struktur |
| AM0336_ea1a1eca_9b62f516 | 0.2683 / 0.1325 | 0.0026 / 0.6053 | 6 – Fasitproblem |
| AM0974_51946ac6_7b3fd7a5 | ingen | 0.0011 / 0.2758 | 4 – Feil struktur |
| AM1068_d7d27b3c_29332ee5 | ingen | 0.0015 / 0.4427 | 2 – Lav confidence |
| AM3685_b5f4a72d_c05d598d | 0.7091 / 0.2245 | 0.0045 / 0.3196 | 4 – Feil struktur |

Fordeling:

- 1 – Ingen respons: 0
- 2 – Lav confidence: 1
- 3 – Lokaliseringsfeil: 0 som primærårsak
- 4 – Feil struktur: 4
- 5 – Evaluatorfeil: 0
- 6 – Fasitproblem: 1

## 1. AM0336_d794281d_364aa21d – kategori 4, feil struktur

![TK-diagnose 1](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_01_AM0336_d794281d_364aa21d.jpg)

Den frosne modellen svarer sterkt (`conf=0.6594`), men boksen dekker den store mørke fortsettelsen av hovedrøret. TK-fasit ligger lokalt til venstre. Lavterskelkjøringen gir flere varianter av den samme brede rørfortsettelsen; beste IoU er bare `0.1930`. Dette er ikke et skjult TK-treff, men respons på feil struktur.

## 2. AM0336_e6c8799b_5f1b37d5 – kategori 4, feil struktur

![TK-diagnose 2](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_02_AM0336_e6c8799b_5f1b37d5.jpg)

TK-fasit ligger i det lyse partiet over den mørke åpningen. Både frossen og lav terskel markerer i stedet den store mørke hovedrørsåpningen under fasit. Nærmeste IoU er `0.0636` offisielt og `0.0756` diagnostisk. Dette er feil struktur, ikke bare dårlig kalibrering.

## 3. AM0336_ea1a1eca_9b62f516 – kategori 6, fasitproblem

![TK-diagnose 3](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_03_AM0336_ea1a1eca_9b62f516.jpg)

TK-fasit dekker omtrent hele bildebredden og nesten tre firedeler av høyden. Den er ikke konsistent med de mer lokale TK-boksene i de andre bildene. Lavterskelprediksjonen får `IoU=0.6053`, men dette skyldes i stor grad at fasitboksen er svært bred; overlayet viser ikke et sikkert lokalisert TK-treff. Bildet bør gjennomgås og få en lokal TK-boks eller omklassifiseres før resultatet brukes videre.

## 4. AM0974_51946ac6_7b3fd7a5 – kategori 4, feil struktur

![TK-diagnose 4](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_04_AM0974_51946ac6_7b3fd7a5.jpg)

Det finnes ingen prediksjon ved den frosne terskelen. Ved `0.001` tegner modellen en bred boks langs bunnen/rørgulvet i stedet for den lokale TK-fasitboksen til venstre. Confidence er bare `0.0011`, og IoU er `0.2758`. Dette vurderes som respons på feil struktur, ikke riktig TK med lav confidence.

## 5. AM1068_d7d27b3c_29332ee5 – kategori 2, lav confidence

![TK-diagnose 5](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_05_AM1068_d7d27b3c_29332ee5.jpg)

Det finnes ingen offisiell prediksjon, men lavterskelkjøringen reagerer på det samme lyse området som TK-fasit. Nærmeste prediksjon har `conf=0.0015` og `IoU=0.4427`. IoU er fortsatt under `0.5`, så lokaliseringen er ikke god nok, men den primære feilen er at signalet ligger langt under den frosne terskelen. Dette er det eneste av seks bilder som gir rimelig evidens for et svakt lært TK-signal.

## 6. AM3685_b5f4a72d_c05d598d – kategori 4, feil struktur

![TK-diagnose 6](D:/rorinspektor/.codex_review/fp_tk_miss_diagnostics_20260819/tk_06_AM3685_b5f4a72d_c05d598d.jpg)

Modellen har høy offisiell confidence (`0.7091`), men boksen følger den store mørke hovedrørsåpningen til venstre. TK-fasit ligger i et smalere område på høyre side. Lavterskelkjøringen utvider den samme feilstrukturen og når bare `IoU=0.3196`. Dette er et tydelig eksempel på at modellen har lært RE-/hovedrørsgeometri bedre enn TK.

## Beslutning før ny trening

Sammenslåingen til FP forbedrer samlet RE-/fornyingspunktdeteksjon, men den har ikke gitt en pålitelig TK-detektor. Neste treningskjøring bør ikke bare øke antall epoker. Først bør vi:

1. Avklare og korrigere TK-fasit for `AM0336_ea1a1eca_9b62f516.jpg`.
2. Kontrollere om TK-boksen i `AM1068_d7d27b3c_29332ee5.jpg` skal strammes inn rundt det operative tilkoblingsområdet.
3. Standardisere alle TK-bokser til selve åpningen/konturen, ikke hovedrøret eller hele situasjonen.
4. Balansere på inspeksjonsgruppenivå. Duplicering av 13 TK-bilder hjalp ikke nok; modellen trenger flere unike TK-grupper.
5. Trene TK og RE som to interne klasser, men aggregere begge til `FP` i sluttresultatet. Da får modellen et eksplisitt tap som straffer forveksling mellom TK og RE/hovedrørsfortsettelse.
6. Beholde dagens frosne terskel som offisiell måling for denne modellen. Lavterskelresultatene skal ikke brukes til å endre den.

