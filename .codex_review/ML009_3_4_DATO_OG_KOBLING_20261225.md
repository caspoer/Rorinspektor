# ML-009.3 og ML-009.4 – datolesing og rapport–videokobling

Dato: 25.12.2026. Bygger på valideringsgrenen i PR #42. Ingen trening, ingen endring av originaldata,
splitt eller låste filer. Kjørt på ekte data på Caspers PC 25.12.2026 kl. 22:16 (commit `12e5864`).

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

## Resultat på ekte data

Samme inndata, kjørt med koden fra #42 (`5a5164a`, avbrutt før sluttrapporten) og med denne grenen. Køen har de
samme 11 funnene (TK 7, RE 4) i begge.

| | #42 | Denne grenen |
|---|---|---|
| Rader med dato sammenlignet | 4 av 11 | **10 av 11** |
| Mangler dato i rapportfoto | 7 | 0 |
| Mangler dato i videoframe | 0 (rapportfotoet manglet først) | 1 |
| Datoavvik | 0 | 0 |
| Rader merket med nabofunn | ikke målt | 4 |
| Rapporter uten video | 18 | 18 |

Husnummerrettelsen endret ingen koblinger i dette datasettet.

### Porter: 13 bestått, 6 åpne

| Port | Status | Årsak |
|---|---|---|
| `inventar_unike_videoer` | ikke bestått | Den pseudonymiserte filen `V-D96E8C75163EB6A3` mangler på disk. Den fantes 17.12. Originalen finnes med riktig størrelse; SHA-256 er ikke kontrollert. Videoen er ikke koblet til noe funn. |
| `ingen_lekkasje_mellom_splitter` | ikke bestått | De samme 3 komponentene mellom Zapit og frosset splitt (6 grupper, 8 rader) |
| `datokontroll` | ikke konkludert | `RTK-0003` mangler lesbar dato i videoframen |
| `regresjonstester` | ikke konkludert | Ikke kjørt på PC-en; kjørt i skymiljø |
| `stikkprove_minst_24_vurdert` | venter | Manuell vurdering |
| `minst_95_prosent_riktig_blant_godkjente` | venter | Manuell vurdering |

`RTK-0003` bør vurderes først: rapporten sier 0,10 m, videoframen viser 0,60 m og rapportfotoet 0,00 m.
Et annet funn ligger på 0,20 m. Klokkeslettene er 14 sekunder fra hverandre.

Gjenbruk av de 15 ugyldige kandidatene er 0 i køen, i manuell OCR-kontroll og blant de godkjente.

## Ikke løst

- 18 av 33 rapporter har ingen video, og 16 av dem har ingen video med samme gatenavn. Det er manglende data.
- Husnummer med bokstav («1» mot «1B») skilles ikke når rapportadressen mangler sted.

## Tall

TK 7 og RE 4 i kø, 6 til manuell OCR-kontroll. RB 2 og FS 21 bare som rapportfunn. Negative 0, ekskluderte 0,
uavklarte 17. Ingen etiketter, originaldata, splitter eller modeller er endret.
