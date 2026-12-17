# Zapit-manifest: isolert serverakseptanse

Dato: 20.08.2026

Manifest:

```text
D:\rorinspektor\.codex_review\zapit_tk_re_import_manifest_regenerated_20260820.json
```

## Formål

Denne testen beviser mer enn dry-run: den kjører den faktiske opplastings-, import- og cutover-stien mot en ny, isolert appserverdatabase. Den virkelige appdatabasen og den autoritative CSV-en berøres ikke.

Kommando:

```powershell
npm run accept:review-manifest -- D:\rorinspektor\.codex_review\zapit_tk_re_import_manifest_regenerated_20260820.json
```

## Resultat

```json
{
  "mode": "isolated-acceptance",
  "artifactRoot": "C:\\Users\\<bruker>\\AppData\\Local\\Temp\\ri-review-acceptance-6ToO3J",
  "queueVersion": "zapit_tk_re_review_queue_v2_20260820",
  "sourceCsvSha256": "0E0E27CCA33682D9A8FC06D1D416AA60D500B4ADC6233F1DADF71F1E91774B20",
  "counts": {
    "item_count": 115,
    "pending_count": 91,
    "suggested_count": 3,
    "exclude_count": 23,
    "final_re_count": 1,
    "final_tk_count": 0
  },
  "cutoverAt": "2026-08-20T23:05:29.324Z",
  "importBackup": {
    "fileName": "review-import-20260820230525772-1fbfa4e1732d-d1eaeaa8-bf52-4647-9fca-a017ef5b8aed.sqlite",
    "sha256": "914A336D886357EFB7E5CBAADD212C55B7465938ED99DEBF1C8BC84AE106B61C",
    "sizeBytes": 204800,
    "createdAt": "2026-08-20T23:05:25.772Z"
  },
  "cutoverBackup": {
    "fileName": "review-cutover-20260820230529324-c7355724ac8e-fef206bc-4d72-422a-a5d6-b33564317b49.sqlite",
    "sha256": "4956A9A164A84DC6C73F3B9223ED4C00B2B959AA2B88D9BAC31817966A224001",
    "sizeBytes": 376832,
    "createdAt": "2026-08-20T23:05:29.324Z"
  },
  "finalLog": "Cutover fullført: 115 poster, 91 ventende.",
  "realDatabaseChanged": false
}
```

Akseptansen kontrollerte at:

- alle 115 faktiske bildefiler kunne lastes opp;
- serveren tok og registrerte en full databasebackup før review-køen ble opprettet;
- serverens bildehash etter opplasting samsvarte med manifestet;
- alle 115 review-ID-er kunne importeres;
- serverens cutover-tellinger samsvarte eksakt med manifestet;
- de tre boksufullstendige klassifiseringene forble `PENDING` med `suggestedDecision`;
- ingen `PENDING`- eller `EXCLUDE`-post ble gjort til treningsfasit;
- køens lagrede kildehash samsvarte med CSV-snapshoten;
- serveren verifiserte før-import-backupens filstørrelse og SHA-256 før cutover;
- serveren tok en ny full databasebackup umiddelbart før `cutover_at` ble satt;
- en manipulert før-import-backup stoppet cutover uten å sette `cutover_at`;
- ekte appdatabase ikke ble endret.

Den midlertidige databasen og de kopierte akseptansebildene er bevart under `artifactRoot` for lokal etterkontroll. De er ikke en produksjonsdatabase og skal ikke brukes som videre vurderingskilde.

## Port før ekte import

Manifestet er teknisk klart for ekte import, men ekte `--commit` skal fortsatt vente på en eksplisitt beslutning om cutover. Ved en senere ekte import må følgende være sant:

1. CSV-filen har fortsatt SHA-256 `0E0E27CCA33682D9A8FC06D1D416AA60D500B4ADC6233F1DADF71F1E91774B20`.
2. Ingen ny manuell CSV-gjennomgang pågår.
3. `APP_BACKUP_DIR` peker på varig lagring med nok plass. Hvis variabelen ikke er satt, brukes `backups` ved siden av `APP_DB_PATH`.
4. Riktig appserverinstans, database, opplastingsmappe og backupmappe er verifisert.
5. Casper og Claude får tydelig beskjed om at CSV-en blir skrivebeskyttet historikk etter cutover.
6. Ingen trening startes; de 91 ventende postene skal først vurderes i appen, og de tre forslagene skal få eksakte bokser.

Ved ekte import håndhever serveren nå to separate gjenopprettingspunkter:

- `review-import-*.sqlite` tas før den nye køen registreres og dermed før bilder eller køposter kan importeres;
- `review-cutover-*.sqlite` tas etter at alle filer og tellinger er kontrollert, men før køen aktiveres.

Begge backupene får SHA-256, størrelse og tidspunkt lagret på review-køen. Manglende eller endret før-import-backup blokkerer cutover.
