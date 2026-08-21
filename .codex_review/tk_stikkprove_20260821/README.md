# TK-stikkprøve, 2026-08-21

Utført for å svare på om TK-annotasjonene i `D:\Ny mappe` kan brukes som fasit
uten gjennomgang. Fryseporten passerer på antall — spørsmålet er om tallene
representerer reelle funn.

## Konklusjon

**Nei.** Ingen av de seks TK-boksene som ble undersøkt i full oppløsning sitter
på en synlig tilkobling. Én av dem dekker tidsstempelet i bildet.

Tegnekoden er kontrollert mot reannoteringskøen med samme kode: der sitter
`AM0323` og `AM0790` presist rundt åpenbare rørmunninger. Feilplasseringen i
`D:\Ny mappe` er altså reell, ikke en visningsfeil.

## Filer

| fil | innhold |
|---|---|
| `tk_stikkprove.jpg` | 30 tilfeldige TK-bokser, én per inspeksjonsgruppe, frø 42 |
| `tk_fullopplosning.jpg` | 6 av dem i full oppløsning, spredt over arealfordelingen |
| `tk_kontroll_reannotering.jpg` | kontrollutvalg fra reannoteringskøen, samme tegnekode |

## Hva de seks viser

| bilde | areal | vurdering |
|---|---:|---|
| `AM5300` | 0,295 | boksen dekker vegg til venstre; den konsentriske strukturen i midten faller utenfor |
| `AM2869` | 0,195 | boks i øvre venstre hjørne på ren rørvegg; den opplyste åpningen ligger utenfor |
| `AM3014` | 0,127 | boks på veggtekstur til høyre; det utstikkende objektet midt i bildet er ikke dekket |
| `AM1550` | 0,255 | boks langs høyre billedkant; rørmunningen ligger midt til venstre, utenfor |
| `AM0532` | 0,302 | **boksen dekker dato- og adresseoverlegget**, ikke en observasjon |
| `AM4615` | 0,267 | boks på veggtekstur med avleiringer, ingen synlig tilkobling |

Reannoteringskøens `README.md` sier eksplisitt at boksen ikke skal legges på
«dato/klokke/metertall». `AM0532` gjør nettopp det, og er ikke reannotert.

## Understøttende tall

Over alle 353 TK-boksene i `D:\Ny mappe` som ikke er reannotert og som passerer
geometrigaten:

- median areal 0,142; 33 % over 0,20; 10 % over 0,30
- **41 % tangerer billedkanten** — forventet for tilfeldig plasserte bokser,
  ikke for bokser tegnet rundt en observasjon midt i røret
- 23 bokser er under 0,02 i areal

Uavhengig av dette: 38 rammer i `zapit_bilder/yoloyolo/YOLO_Trainer_Project/`
har en TK-boks, og de 16 som har vært gjennom Zapit-vurderingskøen overlevde
**ingen** som TK. Fire ble `REx1`, tolv `EXCLUDE`.

## Kontrollutvalget

Reannoteringskøen er bedre, men ikke jevnt god:

| bilde | areal | vurdering |
|---|---:|---|
| `AM0323` | 0,400 | tett rundt en tydelig rørmunning — riktig |
| `AM0790` | 0,365 | tett rundt en rund åpning med vann — riktig |
| `AM0336` | 0,145 | lyst felt på rørveggen, ikke åpenbart en tilkobling |
| `AM0113` ×3 | 0,023–0,113 | tre smale bokser på mørke borepartier i samme inspeksjon, vanskelige å bekrefte |

To av seks er utvetydig riktige. Det er langt bedre enn null av seks, men det
sier også at heller ikke reannoteringskøen kan overtas ukritisk.

## Følge for arbeidet

Fryseporten passerer på antall, men antallet måler ikke riktighet. Å fryse og
trene på dette grunnlaget vil sannsynligvis gjenta TK-kollapsen fra v3, denne
gangen med 361 bokser i stedet for 23 — altså uten at feilen blir synlig som
datamangel.

Steg 11 i arbeidslisten bør leses om: det som mangler er ikke mer TK-data, men
**gjennomgang av den TK-dataen som finnes**.
