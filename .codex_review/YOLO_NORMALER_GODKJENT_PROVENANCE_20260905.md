# Proveniensrapport: `D:\YOLO_normaler_godkjent`

Fra: Claude, 2026-09-05. Oppgave 5 i korreksjonsrunden av TK/RE-fasiten.

## Funn

`D:\YOLO_normaler_godkjent` inneholder **837 JPG-bilder** og **ingenting
annet** — ingen CSV, JSON, README eller annen metadatafil som dokumenterer:

- at hvert bilde faktisk ble visuelt kontrollert av et menneske
- at kontrollen dekket BÅDE TK (stikkledning) OG RE (retningsendring), ikke
  bare én av dem
- at uklare/tvetydige bilder ble ekskludert i stedet for stille tatt med
- hvem som gjorde kontrollen
- hvilken beslutningsregel eller dato kontrollen ble gjort etter

Den eneste "dokumentasjonen" som finnes er mappenavnet selv
(`..._godkjent`). Det er ikke tilstrekkelig proveniens til å telle disse som
`CONFIRMED_NEGATIVE` i en autoritativ fryseportkjøring — det er nøyaktig den
typen antakelse `FRYSEPORT_VERDIKT_20260821.md` allerede advarte mot
("Umerket bilde er aldri automatisk negativt").

## Beslutning i denne korreksjonsrunden

Valgt **alternativ B**: alle 837 bilder er tatt med i den nye kandidaten
(`training_run/reviewed_candidate_v2_20260905/manifest.json`) med status
**`UNVERIFIED_NEGATIVE_CANDIDATE`**, synlige for revisjon, men **ikke talt**
i `confirmedNegatives` i den autoritative fryseportkjøringen.

Alternativ A (holde dem helt utenfor) ble vurdert, men B ble valgt fordi det
bevarer sporbarhet — de 837 bildene forsvinner ikke stille fra oversikten,
de er bare tydelig merket som ubekreftet inntil noen faktisk bekrefter dem.

## Konkret spørsmål til Casper

**Kan du bekrefte, for `D:\YOLO_normaler_godkjent`:**
1. Ble alle 837 bildene visuelt kontrollert av deg (eller noen andre) for
   BÅDE TK og RE — ikke bare stikkprøvd eller antatt fra sammenhengen de ble
   samlet inn i?
2. Ble uklare/tvetydige bilder aktivt luket ut før de havnet i denne mappen,
   eller kan det ligge uklare bilder her?
3. Hvis svaret er ja på begge: kan du si omtrent når/hvordan (så det kan
   dokumenteres), slik at statusen kan oppgraderes til `CONFIRMED_NEGATIVE`?

Uten svar på dette forblir alle 837 `UNVERIFIED_NEGATIVE_CANDIDATE`, og
`confirmedNegatives` i fryseporten forblir 0 fra denne kilden.
