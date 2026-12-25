# Videogjennomgang: startpunkt 24. november 2026

Dette er en lokal vurderingskø, ikke treningsfasit. Ingen slutt-trening er startet.

## Kildene

- `D:\zapit_videoer` inneholdt 776 videoer (774 MP4, 2 AVI), totalt 85,2 GB.
- Åtte par hadde samme størrelse og ble verifisert byteidentiske med SHA-256.
- Én kopi av hvert par ble beholdt. Åtte ekstra kopier ble sendt til Windows-papirkurven.
- 768 videoer står igjen. Filer og 682 mapper har nøytrale navn. Den private koblingsnøkkelen og en reverseringsjournal ligger utenfor repoet i `%LOCALAPPDATA%\Rorinspektor\private`.
- 25 beholdte videoer mangler en sikker inspeksjonskode i det gamle filnavnet. De har hver sin midlertidige gruppe og må kobles til riktig inspeksjon før splitt/trening.
- Filnavnene er pseudonymisert. Opptakenes synlige overlegg, lyd, bildeinnhold og eventuell metadata er ikke gjennomgått eller sladdet. De skal ikke omtales som anonymiserte eller deles som personvernrenset materiale.

## Første vurderingsbatch

`video_review_batch_20261124/` inneholder 160 bilder fra 12 lokalt tilgjengelige videoer i 12 ulike inspeksjonsgrupper. Bildene ligger i `frames/`, og `sheets/review_01.jpg` til `review_14.jpg` gir en rask oversikt. `video_manifest.csv` kobler hvert bilde til video og sekund. `operator_decisions_template.csv` er tomt med vilje.

`video_review_batch_02_20261124/` inneholder ytterligere 93 bilder fra seks nye inspeksjonsgrupper og åtte kontaktark. Totalt ligger 253 uverifiserte bilder fra 18 inspeksjonsgrupper klare til vurdering. Ett opptak ga H.264-dekoderadvarsler under kontaktarkrendering; vis disse bildene mot originalvideoen før en beslutning.

Neste avgrensede batch kan bygges med `training/build_next_video_review_batch.py`. Gi den den private `zapit_review_inventory_*.csv`, `D:\zapit_videoer`, en ny tom målmappe og begge tidligere `video_manifest.csv` som `--previous`. Skriptet hopper over offline skyplassholdere og grupper som allerede er brukt.

1. Åpne et kontaktark og merk potensielle avvik i beslutningskopien av CSV-filen. Tillatte foreløpige verdier: `TK`, `RE`, `RB`, `FS`, `ANNET_AVVIK`, `CONFIRMED_NEGATIVE`, `EXCLUDE`, `UNRESOLVED`.
2. Åpne originalvideoen rundt tidspunktet før endelig beslutning. Bruk `video_context_checked=true` bare når det faktisk er gjort.
3. Ved TK/RE: tegn en lokal boks rundt tilkoblingspunktet eller overgangen. Flere selvstendige sidegrener får hver sin TK. To åpninger som er hovedløpets fortsettelse/retningsendring er RE.
4. Et uklart bilde er `EXCLUDE` eller `UNRESOLVED`. Et umerket bilde er aldri automatisk negativt. `CONFIRMED_NEGATIVE` krever vurdering av hele bildet for alle aktive målklasser.
5. Behold alle bilder fra samme inspeksjonsgruppe i samme train/val/test-del. Slå sammen de 25 midlertidige gruppene når riktig inspeksjon er kjent.

## Videre vei til treningsgrunnlag

Gå gjennom denne batchen først og mål hvor mange sikre, uavhengige funn den gir. Deretter trekkes neste batch fra lokalt tilgjengelige videoer, prioritert mot svake klasser og variererte inspeksjoner. Bruk videokontekst ved uklare stillbilder. Et eksisterende YOLO-resultat kan rangere kandidater, men er ikke fasit. Opprett YOLO-labels først fra verifiserte observasjoner og kjør duplikat-, boks-, klassebalanse- og inspeksjonssplittkontroll.

Den aktive frysegaten for `fp-tk-re-v1` krever minst 20 bokser per klasse, maksimalt 3:1 klasseubalanse, minst 20 eksplisitt bekreftede normalbilder og representasjon av TK/RE/negative i splittene. Siste lagrede gate-resultat har TK 3, RE 48, bekreftede negative 0 og 0/1000 beståtte frø. RB og FS er separate forslag og inngår ikke i den aktive TK/RE-fasiten. Ingen slutt-trening før alle gatekontroller består.

Hvis færre enn nok sikre funn kommer fra kontaktarkene, må opptakene gjennomgås manuelt i korte sekvenser. Ett bilde hvert tredje sekund kan overse små eller kortvarige avvik; kandidatfravær er ikke bevis for normaltilstand.
