# ML-010 – første avgrensede leveranse

Basert på ML-009.2 PR #16. Egen gren; ingen merging, trening, kundedata eller endring av originale videoer. Casper godkjente et avgrenset unntak for JobDetail.jsx for automatisk utfylling; øvrige låste filer er urørt.

## Bruk
- Eksisterende segment: **Rediger** åpner et utkast basert på bekreftede observasjoner. **Fyll ut fra analyse** fyller det som fortsatt er tomt der grunnlag finnes. Eksisterende manuell tekst overskrives ikke. Lagre manuelt etter kontroll.
- Teksten er regelbasert og bruker AI-observasjoner som operatøren har bekreftet. Ingen ny språkmodellforespørsel og ingen gjetting av dimensjoner, rørbruk, kunde, endepunkter eller lengde. Tall fra gammel analyse kan være beregnet, derfor markert som registrerte posisjoner som må kontrolleres mot DVR.
- VLM analyserer som før, men leser DVR-overlegget i hvert bilde med funnforslag, og returnerer OCR-status, signert meterstand og dato. Minst to bildevarianter må være enige. Uleselig/konflikt gir ukjent posisjon. Negativ DVR-verdi krever at operatøren avklarer lengdereferansen; den konverteres aldri automatisk til positiv. Review har synlig foto og posisjonsfelt, og krever bekreftelse før lagring. Dato er et synlig forslag i Review, ikke en endring av oppdragets dato. OCR-proveniens blir ikke bevart i serverens observasjonstabell ennå.
- Ved ugyldig VLM-JSON gis en tydelig feil, ikke et falskt tomt resultat.
- Modell kan startes med miljøvariabel RI_MODEL_PATH uten runtime-monkeypatch. Én adapteroperasjon om gangen, og delvis modellinnlasting publiseres ikke.
- Innstillinger tilbyr 1 sekund for kontrollanalyse, ikke ny standard. Tidsintervall gir verken kontinuerlig videodekning eller kvalitetstall.

## Underregistrering og videre arbeid
1. Kjør samme kortere, manuelt annoterte video med 3 og 1 sekund mellom frames. Tell TP/FP/FN per hendelse, ikke per nesten identiske frame. Mål recall, precision og behandlingstid. Ikke bruk treningsvideoer som uavhengig test.
2. Logg alle frames og parsefeil, sammenlikn mot operatorens fasit. Ikke klassifiser tomt modellresultat som negativ etikett.
3. Før temporal deduplisering/fusjon må det finnes en verifisert test for to nærliggende reelle avvik. Ikke slå sammen på klasse alene.
4. For automatisk utfylling av lengde, dato og filmreferanse fra hele videoen trengs start/slutt-overlegg og dokumentert referanse, kildeidentitet samt godkjent lagring; ikke bruk største funnposisjon som lengde. Det er ikke implementert her.
5. ML-009.2: eksisterende training/overlegg.py har et fortegnsproblem (_RE_METER matcher tegnet uten å ta det med ved konvertering); undersøk med ekte bilder og ny kjøring før endring. Denne leveransen endrer ikke ML-009.2-køens kriterier.
6. Låste filer som kan trenge separat godkjenning: NewJob.jsx (automatisk utfylling ved første analyse og metadata), reportSnapshot.js/exportPdf.js (rå/signed posisjon, lengdereferanse og bildeformat), app_server schema/server (bevare OCR-proveniens). Ingen endring i disse.

## Kontroll
- python -m unittest vlm_server.test_live_overlay -v
- node --test src/lib/segmentAutofill.test.mjs src/lib/livePosition.test.mjs
- python -m py_compile vlm_server/main.py vlm_server/live_overlay.py
- Kjør npm run build og eksisterende testpakker på komplett checkout. Verifiser ekte video, operatørkontroll, database og PDF på lokal maskin før bruk/finalisering.
