# Claude-forslag til de 20 prioriterte TK-kandidatene — 2026-09-13

Dette er et visuelt arbeidsforslag fra Claude på stillbilder (boks-render med
to utsnitt). Det er ikke fasit, ikke verifisering og ikke bekreftet TK.
Ingen rad i `priority_tk_batch.csv` er endret; `operator_decision`-feltene er
fortsatt tomme og skal fylles ut av Casper.

Ingen video er brukt. Retning og tilkobling i rørets lengderetning kan ikke
avgjøres fra ett stillbilde, så alle `USER_REVIEW`-forslag må sjekkes i video
før avgjørelse.

Forslagskategorier:
- `USER_REVIEW` — plausibel tilkobling, men trenger video eller ny vurdering
- `USER_REVIEW + ADJUST` — tilkobling sannsynlig, men boksen ligger feil eller er for bred
- `EXCLUDE` — ingen tydelig tilkobling på stillbildet; boks sannsynligvis feil eller bildet uklart

Ingen kandidat ble foreslått som `KEEP`. Det er ikke nok grunnlag for det på
stillbilde alene.

| # | review_id | Gruppe | Forslag | Begrunnelse på stillbilde |
|---:|---|---|---|---|
| 1 | ZAP-0019#M1 | AM0323 | USER_REVIEW | Boks på kanten av en stor mørk åpning. Ikke tydelig om dette er tilkobling eller hovedløpets kant. |
| 2 | ZAP-0011#M1 | AM0174 | USER_REVIEW | Liten boks rundt mørk åpning med vertikal lys struktur. Kan være tilkobling, sprekk eller rot. Usikker. |
| 3 | AM0336_412c246b_6729e6fe#B2 | AM0336 | EXCLUDE | Boks på en lys avsats i rørveggen. Ingen åpning synlig. Gruppen har tidligere vist mange feil funn. |
| 4 | AM0852_29bbee08_ff3e86cd#B1 | AM0852 | EXCLUDE | Boks rundt en hel rund åpning sett rett frem. Ser ut som hovedrøret, ikke avgrenset tilkobling. Boksen er også for bred. |
| 5 | AM1012_c7b7c89e_474de688#B1 | AM1012 | USER_REVIEW + ADJUST | Mørk nisje øverst til høyre med lysere kant. Plausibel tilkobling, men boksen dekker også veggen rundt. |
| 6 | AM1029_43b76251_46482c46#B1 | AM1029 | EXCLUDE | Boks på grov, rusten vegg. Den mørke sirkelen til høyre ser ut som hovedløpet. Boksen ligger sannsynligvis feil. |
| 7 | AM1065_c7cde10b_86793910#B1 | AM1065 | EXCLUDE | Boks på flate og kant ved rund åpning. Ser ut som rørende eller flens, ikke tilkobling. |
| 8 | AM1182_06de8fde_e1db976e#B1 | AM1182 | USER_REVIEW + ADJUST | Overlay «k1 inn mot hus» tyder på kameraretning fra kum mot hus. Boksen dekker hele åpningen, ikke bare tilkoblingspunktet. |
| 9 | AM1214_b3c39529_424bf561#B1 | AM1214 | USER_REVIEW + ADJUST | Den mørke sylinderen midt i bildet er mer sannsynlig åpningen. Boksen dekker mest venstre vegg. |
| 10 | AM1403_10d404f9_22f4954c#B1 | AM1403 | USER_REVIEW + ADJUST | Boksen dekker lys vegg til venstre. Den mørke sirkulære åpningen midt-høyre er sannsynlig kandidat. |
| 11 | AM1804_bb79c38f_9eceef3d#B1 | AM1804 | USER_REVIEW | Tydelig mørk rund åpning med boks rundt den. Ser ut som avgrenset tilkobling. Retning må sjekkes i video. Sterkeste av de uklare. |
| 12 | AM1851_6c69e7e0_a69dc940#B1 | AM1851 | EXCLUDE | Boks på rusten vegg og lys avsats. Ingen åpning tydelig. |
| 13 | AM2030_fe092746_07f23024#B1 | AM2030 | USER_REVIEW | Mørk åpning til høyre, men boksen ligger helt i kanten og er delvis kuttet av bildet. |
| 14 | AM2089_f37bc63b_4b4d8433#B1 | AM2089 | USER_REVIEW | Boks følger en mørk bue i høyre kant. Plausibel åpning. |
| 15 | AM2322_1a380aa8_43a7754f#B1 | AM2322 | USER_REVIEW + ADJUST | Boks på veggen øverst til høyre. Den runde åpningen til venstre er sannsynlig kandidat. |
| 16 | AM3165_3c8d6ef8_1e2879aa#B1 | AM3165 | USER_REVIEW | Gul avleiring og mørk kant øverst til høyre. Usikkert om dette er tilkobling eller avleiring. |
| 17 | AM3274_8c2cc074_ae1f13a9#B1 | AM3274 | USER_REVIEW | Mørk halvsirkel til venstre. Lav bildekvalitet, men plausibel åpning. |
| 18 | AM4283_3fa3ff84_624827fc#B1 | AM4283 | EXCLUDE | Boks dekker en lys stripe som ser ut som refleks eller vann, ikke en åpning. |
| 19 | AM4715_a43c9dab_06683938#B1 | AM4715 | USER_REVIEW | Lysere avrundet formasjon til venstre for mørk åpning. Kan være tilkobling eller klump. |
| 20 | AM4932_5875780c_7c7c5f9d#B1 | AM4932 | USER_REVIEW | Mørk avrundet åpning til venstre med lysere rand. Plausibel stikkledning sett fra siden. |

## Oppsummering

- USER_REVIEW: 14 (#1, #2, #5, #8, #9, #10, #11, #13, #14, #15, #16, #17, #19, #20)
  - herav 5 med ADJUST-behov: #5, #8, #9, #10, #15
- EXCLUDE: 6 (#3, #4, #6, #7, #12, #18)
- KEEP: 0

Mest verdt å sjekke med video først: #11 AM1804, #20 AM4932, #14 AM2089
og #1 ZAP-0019. For ZAP-0019 viser `video_link_status.csv` to kandidatvideoer
for gruppen, men ingen ramme er koblet. Jeg har ikke kontrollert videoen for
#2 ZAP-0011.

## Merknader

- Kolonnen «Gruppe» er inspeksjonsgruppe. Flere forslag fra samme gruppe kan
  gi overlappende informasjon, men alle 20 er fra ulike grupper.
- Forslagene bygger på visuell tolkning av stillbildene og ikke på
  eksisterende begrunnelsestekst. Fasitstatus endres ikke før Casper har
  avgjort kandidatene i CSV-en.
- Gruppen AM0336 er allerede kjent for å gi flere feil funn i tidligere
  vurderinger. Det er grunnen til at #3 foreslås utelukket fremfor å
  vurderes på nytt.
- Nye bokser i `vurdering_claude_tk_20260913.csv` står i kolonnen
  `claude_ny_bbox_cx_cy_w_h` som normaliserte `cx;cy;w;h` separert med
  semikolon (ikke komma, for å unngå CSV-konflikt). Fem rader har boks:
  #5, #8, #9, #10 og #15. Boksene er anslått visuelt og kontrollert med
  `bbox_check_20260913/`.
