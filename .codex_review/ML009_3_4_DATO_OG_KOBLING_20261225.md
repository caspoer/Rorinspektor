# ML-009.3 og ML-009.4 – datolesing og rapport–videokobling

Dato: 25.12.2026. Bygger på valideringsgrenen i PR #42. Ingen trening, ingen endring av originaldata,
splitt eller låste filer. **Ikke kjørt på ekte data:** PC-en var ikke tilgjengelig.

## Feil som er rettet

| Feil | Følge | Rettelse |
|---|---|---|
| `overlegg.py` leste datoen bare i gråtoner | Gul tekst på lys bakgrunn ga meterstand, men ingen dato | De andre forbehandlingene prøves når gråtonebildet ikke har dato. Er de uenige, er datoen uleselig. |
| Skråstrek manglet i datomønsteret | `24/03/2025` ble aldri lest | Skråstrek godtas |
| «Testveien 1» uten sted traff «Testveien 12» | Rapport kunne kobles til video fra feil adresse | Husnummeret må slutte samme sted i filnavnet |
| Tette funn var ikke merket | OCR ±0,5 m kan ikke skille dem | Ny kolonne `position_neighbours`, telling i `summary.json` og «NABO?» på kontaktarket |

Datoporten er **ikke** gjort mildere: alle rader må fortsatt ha dato sammenlignet i rapportfoto og videoframe.
Nabomerkingen avviser ingenting; en person avgjør.

En eksisterende test godtok at «Testveien 1» traff «Testveien 12». Den er endret med vilje.

## Målt på syntetiske overlegg (Tesseract 5.3.4, 48 bilder)

| | Før | Etter |
|---|---|---|
| Riktig dato, alle | 30/48 | 48/48 |
| Gul tekst på lys bakgrunn | 0/8 | 8/8 |
| Dato med skråstrek | 0/12 | 12/12 |
| Feillest dato | 0 | 0 |

Bildene er enkle og viser at feilene er rettet, ikke hvor godt lesingen virker på ekte DVR-bilder.

## Ikke løst

- Hvor mange av de 8 radene uten sammenlignet dato som nå kan leses, er ukjent til køen bygges på nytt.
- 18 av 33 rapporter har ingen video, og 16 av dem har ingen video med samme gatenavn. Det er manglende data.
- Husnummer med bokstav («1» mot «1B») skilles ikke når rapportadressen mangler sted.
- Færre rapporter kan få video etter husnummerrettelsen. De vises i `video_mangler.local.csv`.

## Neste kjøring på PC-en

Kjør `kjor` i `training/ml009_2_lokal_validering.py` fra denne grenen til en **ny** `--ut`, med registeret over de
15 ugyldige kandidatene og Zapit-køen som kilde. Sammenlign `date_compared_in_queue` med 4 av 12.

TK, RE, RB, FS, negative, ekskluderte og uavklarte: 0 endret.
