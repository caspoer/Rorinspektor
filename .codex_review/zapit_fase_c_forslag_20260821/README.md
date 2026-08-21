# Zapit fase C — gjennomgang av de 60 uavklarte

Dato: 2026-08-21. Utført av Claude med Caspers avgjørelser.

## Resultat

Alle 60 gjenstående `PENDING`-rader er avklart. **Samtlige ble `EXCLUDE`.**
Køen har etter dette ingen uavklarte rader igjen.

| | før | etter |
|---|---:|---:|
| PENDING | 60 | 0 |
| EXCLUDE | 46 | 106 |
| TKx1 | 3 | 3 |
| TKx2 | 0 | 0 |
| REx1 | 6 | 6 |
| NEGATIVE | 0 | 0 |
| **sum** | **115** | **115** |

Fasitbokser i køen: **3 TK** og **6 RE**, fordelt på 9 inspeksjonsgrupper.

## Metode

De 60 radene fordelte seg på 44 visuelle enheter: 33 ferdige buntpakker i
`zapit_review_packets_v2_20260820/` (hver med nabokontekst minus30s / midt /
pluss30s) og 11 enkeltstående skjermbilder. Alle 44 ble gjennomgått visuelt.

For hver rad ble det ført et forslag med tillitsgrad og begrunnelse i
`forslag.csv`. 46 rader ble foreslått `EXCLUDE` med høy eller middels tillit.
De 14 der utfallet avhang av en tolkning ble lagt fram for Casper på
`kandidater_kontaktark.jpg`.

Alle 46 rutineforslag ble bekreftet. Alle 14 flaggede endte som `EXCLUDE`.

## Avgjørelser som styrte utfallet

**RE er forbeholdt ekte retningsendring.** Boksregelteksten i køen sier «lokal
retnings-/rørovergang», men den interne klassen er `retningsendring`. Casper
avgjorde at en dimensjons- eller materialovergang — muffe med smalere rør inni,
rør-i-rør, foringsende — ikke gir RE i `fp-tk-re-v1`. Slike funn hører hjemme i
den senere FS/RB-utvidelsen. Dette avgjorde ZAP-0056, 0075, 0079, 0080 og 0108.

**TK-kandidatene ble ikke godtatt.** ZAP-0055, 0072, 0103 og 0104 ble avvist.
ZAP-0073 var den klareste: en liten rørmunning med synlig muffekant, tydelig
atskilt fra hovedborehullet. Eksakt boks `TK@(0.233,0.713,0.165,0.375)` ble målt
opp og lagt fram, men Casper valgte `EXCLUDE` framfor å ta den inn som fasit.

**RE-kandidatene ble ikke godtatt.** ZAP-0057, 0078, 0098 og 0115 ble avvist.

## Skjermbildene

De 11 skjermbildene hadde filnavnet sitt som inspeksjonsgruppe, altså 11
syntetiske engangsgrupper. Overleggene i bildene viser at de i virkeligheten
stammer fra bare 6 inspeksjoner. Gruppene er slått sammen deretter:

| gruppe | rader | kilde |
|---|---|---|
| `#SKJERM-20240829` | ZAP-0110, 0111, 0112, 0113 | 0,00 / 4,90 / 9,00 / 11,30 m |
| `#SKJERM-20250306` | ZAP-0105, 0106 | 1,50 / 2,70 m |
| `#SKJERM-VIDEO-01` | ZAP-0114, 0115 | «fra open ende – til kum», 0,10 / 9,16 m |
| `#SKJERM-20250924` | ZAP-0108 | 0,10 m |
| `#SKJERM-20260630` | ZAP-0107 | 0,30 m |
| `#SKJERM-20260217` | ZAP-0109 | 2,40 m |

Gruppenavnene er utledet av datoen i bildeoverlegget, ikke av adressen, slik at
ingen ny kundeidentifikasjon legges inn i køen. `#SKJERM-VIDEO-01` mangler
datooverlegg og er derfor gitt et nøytralt løpenummer.

Siden alle 11 endte som `EXCLUDE` påvirker sammenslåingen ikke gruppesplitten i
treningsdatasettet — ingen `EXCLUDE`-rad promoteres. Den gjør likevel køen
etterrettelig og fjerner 5 falske engangsgrupper fra tellingen.

## Observasjoner for senere arbeid

**Menyen sperrer for TK på enkelte rader.** ZAP-0062 (ren rund rørmunning i
grusbunn) og ZAP-0091 (sirkulær struktur med lys ring) kunne vært
TK-kandidater, men begge er `REVIEW_FALSE_POSITIVE_FOR_RE`-rader med menyen
`RE | EXCLUDE`. TK var aldri et mulig utfall for dem.

**FS-kandidater å hente ved RB/FS-utvidelsen.** ZAP-0092 (muffe med forskjøvet
innerrør), ZAP-0085 og ZAP-0079/0080 viser forskjøvet skjøt eller
dimensjonsovergang. De er ekskludert fra `fp-tk-re-v1`, men er reelle funn som
bør vurderes på nytt under `pipe-findings-v2-draft`.

**Konsekvens for frysegaten.** Køen leverer 3 TK-bokser og 6 RE-bokser.
Frysepolicyen for `fp-tk-re-v1` krever minst 20 bokser per klasse. Zapit-køen
kan altså ikke alene bære et frosset datasett. Se fryseport-verdiktet.

## Filer

- `forslag.csv` — én rad per uavklart bilde med forslag, tillit, begrunnelse,
  endelig beslutning og eventuelt avvik fra forslaget.
- `kandidater_kontaktark.jpg` — de 14 radene som ble lagt fram for avgjørelse.
