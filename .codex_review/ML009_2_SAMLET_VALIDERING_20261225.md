# ML-009.2 – samlet valideringsgren og portstatus (25.12.2026, issue #41)

Grenen samler de åpne ML-009.2-PR-ene slik at én kjøring kan bruke alle portene.
Den er laget for validering. PR-ene gjennomgås og merges hver for seg.
Ingen trening, ingen modellaktivering, ingen endring av originaldata.
Dokumentet har bare tall og pseudonyme ID-er.

## Avhengigheter (kontrollert med prøvesammenslåing)

```
#12 -> #15 -> #16 -> #24 -> #34
                 |-> #33
                 |-> #32
                 `-> #20 (Codex; grenet av ett punkt før siste commit i #16)
```

| Par | Resultat |
|---|---|
| #32 mot #24 og #34 | konflikt i `training/ml009_2_lokal_validering.py`, to steder. Begge sider er additive og beholdes. |
| Alle andre par av #16, #20, #24, #32, #33, #34 | ingen tekstkonflikt |
| #16 mot `main` | konflikt i `.gitignore` |

Foreslått rekkefølge: #12, #15, #16, #24, #34, #33, #32 (løs konflikten som her), #20.
#34 bygger på #24. #20 står sist fordi den rører appserver, database og grensesnitt.

## Endret ut over PR-ene

`build_report_tk_candidates.py`: en kandidat som var avvist på inspeksjonsdato, ble
likevel eksportert til manuell OCR-kontroll. Bildene og `ocr_video_positions_m` pekte
da på ulike kandidater. Nå eksporteres bare kandidatene OCR vurderte, i samme
rekkefølge. Funnet kom fra Codex-gjennomgangen av #15. Ny test feilet før rettelsen.

## Kontrollert mot ekte data (bare lesing, kjøringen 17.12.2026 17:15)

Kjøringen brukte commit 8726fd9 (#20). Den hadde ikke #24, #32, #33 og #34.

| Port | Status | Grunnlag |
|---|---|---|
| Inventar | bestått | 768 unike videoer |
| Videoidentitet i køen | bestått | 12 av 12 rader |
| Avstemming | bestått | 12 i kø + 90 utelatt + 6 manuell = 108 TK/RE-funn |
| Obligatorisk OCR | bestått | toleranse 0,5 m |
| Originaldata uendret | bestått | 6113 filer, størrelse og endringstid |
| Minst 95 % blant OCR-godkjente | bestått, lite grunnlag | 12 av 12 vurdert «ja»; nedre 95 %-grense 0,757 |
| Datokontroll | ikke konkludert | dato sammenlignet for 4 av 12 rader |
| Minst 24 nye vurderte funn | **ikke bestått** | 0 av 24 vurdert |
| Ingen gjenbruk av de 15 | **ikke bestått** | 2 av 12 bilder er byte-like to av de 15 |
| Lekkasje på tvers av kilder | **ikke bestått** når Zapit-køen er med | 3 komponenter, 6 grupper, 8 rader |

### De to gjenbrukte bildene

De to bildene er byttet om mellom to TK-funn i samme rapport, på 0,10 m og 0,20 m.
Begge er vurdert «ja» i den nye køen. OCR leser 0,0 m for begge og kan ikke skille dem.
Bildene kan altså være riktige for motsatt funn, men kravet i #41 er at de ikke
gjenbrukes. Sperren i #32 blokkerer dem.

OCR-toleransen skiller generelt ikke funn som ligger tett: for 5 av 12 rader ligger et
annet TK/RE-funn i samme strekk innenfor 0,5 m fra den leste meterstanden. For slike
rader avgjør bare en person hvilken tilkobling bildet viser.

### Lekkasjen

De tre komponentene har samme inspeksjonskode med `#` i Zapit-køen og uten `#` i den
kontrollerte gruppesplitten. Serverens formel (frø 20260820) gir den ene en annen
splitt enn den andre: train+test (2) og train+val (1). Splitten for Zapit-gruppene er
**forventet**, ikke faktisk: køen er ikke bygd inn i et datasett. Retting: gi Zapit-
gruppene samme gruppe og splitt som den kontrollerte gruppesplitten. Ikke bytt frø.

Appdatabasen i valideringsmappen har én datasettversjon med status `draft` og frø
20260820, og ingen importert vurderingskø. Der finnes altså ingen frosset versjon, og
de 15 trenger ikke markeres i den databasen. Andre databaser er ikke kontrollert.

## Tall

| Klasse | Rapportfunn | I kø | Utelatt | Manuell kontroll |
|---|---|---|---|---|
| TK | 92 | 8 | 79 | 5 |
| RE | 16 | 4 | 11 | 1 |
| RB | 2 | – | – | – |
| FS | 21 | – | – | – |

Bekreftede negative 0, ekskluderte 0, uavklarte (PENDING) 18. RB og FS er ikke med i
`fp-tk-re-v1` og telles bare som rapportfunn.
Bildepar-kobling: 69 av 238 rapportfunn har videoframe, 12 av 108 TK/RE-funn er
OCR-godkjent. Dette er kobling mellom rapport og video, ikke modellpresisjon.
Manglende videoidentitet: 166 av 238 funn. 18 av 33 rapporter har ingen video, og for
16 av dem finnes ingen video med samme gatenavn i inventaret.

## Gjenstår

1. Registrere de 15 og kjøre `kjor` fra denne grenen, med Zapit-køen som krevd kilde.
2. Manuell vurdering av 24 nye funn, alle OCR-godkjente og de manuelle OCR-radene.
3. Kilden `videobatch` er ikke funnet i de to mappene som er kontrollert.
