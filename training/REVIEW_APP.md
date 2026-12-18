# Lokal bildegjennomgang

På Windows kan du dobbeltklikke `KJOR_VURDERINGSAPP.bat` i prosjektmappen. La terminalvinduet stå åpent mens du vurderer bilder. Start fra prosjektmappen i PowerShell hvis du heller vil bruke en kommando:

```powershell
python training/review_app.py --intake .codex_review/video_review_batch_20261124 --intake .codex_review/video_review_batch_02_20261124 --inventory C:\Users\Casperer\AppData\Local\Rorinspektor\private\zapit_review_inventory_20261124_091057.csv
```

Åpne `http://127.0.0.1:8765` eller `http://localhost:8765` i nettleseren. Appen lytter bare på denne PC-en. Den avviser forespørsler med fremmed `Host` eller `Origin`, og lagring krever JSON. Det beskytter mot at andre nettsider i samme nettleser leser eller endrer vurderingene. Beslutninger lagres fortløpende i `.codex_review/video_review_app_state.local`. Denne filen er ignorert av Git og må sikkerhetskopieres separat. «Last ned beslutninger» eksporterer en CSV med én rad per boks; bilder uten bokser får én rad.

Bruk «Legg til flere bilder eller videoer» med en lokal fil- eller mappesti. Appen peker til eksisterende bildefiler og lager nye JPG-vurderingsbilder fra videoer med tre sekunders mellomrom, inntil grensen per runde. Kjør samme mappe flere ganger for å ta neste del. Offline skyfiler hoppes over. En ny video uten oppføring i den private inventarlisten får en midlertidig `G-UNKNOWN`-gruppe, som må korrigeres før datasplitt. Stiene i inventarlisten er relative til videomappen. Den er `D:\zapit_videoer` som standard og kan endres med `--video-root`. Ved oppstart varsler appen hvis videomappen mangler, og den teller bilder med tom eller `G-UNKNOWN`-gruppe. Etter «Legg til» viser meldingen hvor mange av de nye bildene som fikk ukjent gruppe.

For en mappe med en ferdig `video_manifest.csv` bruker appen de utvalgte stillbildene og kobler hvert bilde til originalopptaket, tidspunktet og inspeksjonsgruppen. Bruk `V` for å spille av fra tre sekunder før bildet og `C` når du har kontrollert sammenhengen i opptaket. Nye bilder starter uavklart. Ved uklart stillbilde kan du sjekke sekvensen før du vurderer bildet.

Filteret **«Sjekk videokontekst»** viser merkede TK, RE og negative med video som fortsatt venter på kildekontroll. Trykk `C` etter kontrollen. Når valget er lagret, går appen videre til neste bilde i lista.

Hvert bilde kan få flere bokser, for eksempel to separate TK. Dra en boks, velg klasse, og registrer beslutningen. Spill video rundt tidsstempelet når et stillbilde er uklart. `EXCLUDE` brukes for uklare bilder; ingen bilder blir automatisk negative. `CONFIRMED_NEGATIVE` krever kontroll av hele bildet for aktive målklasser. RB og FS er foreløpige kategorier og inngår ikke i aktiv `fp-tk-re-v1`-trening.

Velg `EXCLUDE` med tast `7` for å ta bildet ut av det aktive settet. Appen går videre når beslutningen er lagret. Bruk filteret **«Ekskluderte»** for å se bildet igjen. Velg en ny beslutning der, eller trykk `8` for å legge bildet tilbake som uavklart. Originalbildet og vurderingen er tilgjengelige i appen.

Alle handlingsknappene ligger samlet øverst. Hurtigtastene vises på knappene: `1`–`8` velger beslutning, piltastene blar, `Backspace` fjerner siste boks, `V` spiller video, `A` legger til fra angitt sti og `E` laster ned CSV. `B` bytter boksklasse, `F` bytter filter, `C` veksler videokontekst, og `G`, `N`, `P` fokuserer gruppe, merknad og filsti. Snarveiene er slått av mens du skriver i et felt.

Eksporten er et vurderingsgrunnlag. Den lager ikke YOLO-labels og starter ingen trening. Kontroller beslutninger, bokser, duplikater og inspeksjonsgrupper før frysegaten kjøres.

Etter LCA-kandidatrunden: velg **«LCA: avklar kilde»** for eventuelle positive eller bekreftede negative som fortsatt trenger kildekontroll. Kilden for de 20 nye TK-bildene ble bekreftet av operatøren 25.11.2026, og de er ført med pseudonyme kildegrupper i det frosne datasettet. Velg **«Bokser må justeres»** for bokser som overskrider datasettets grenser; tegn en ny, lokal boks rundt funnet. Frysegaten teller ikke en for stor boks.

**«BDB: uavklarte»** viser BDB-bilder som venter på en beslutning. Vurder hvert bilde etter aktiv TK/RE-regel, og bruk `EXCLUDE` for uklare bilder. **«BDB: oppfølging»** viser TK, RE og bekreftede negative som fortsatt mangler kildekontroll, inspeksjonsgruppe eller en gyldig boks for funnet. Bruk samme gruppe for bilder fra samme inspeksjon på tvers av køene.
