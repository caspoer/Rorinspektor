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
  "artifactRoot": "C:\\Users\\caspe\\AppData\\Local\\Temp\\ri-review-acceptance-iyygMx",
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
  "cutoverAt": "2026-08-20T19:11:22.161Z",
  "finalLog": "Cutover fullført: 115 poster, 91 ventende.",
  "realDatabaseChanged": false
}
```

Akseptansen kontrollerte at:

- alle 115 faktiske bildefiler kunne lastes opp;
- serverens bildehash etter opplasting samsvarte med manifestet;
- alle 115 review-ID-er kunne importeres;
- serverens cutover-tellinger samsvarte eksakt med manifestet;
- de tre boksufullstendige klassifiseringene forble `PENDING` med `suggestedDecision`;
- ingen `PENDING`- eller `EXCLUDE`-post ble gjort til treningsfasit;
- køens lagrede kildehash samsvarte med CSV-snapshoten;
- ekte appdatabase ikke ble endret.

Den midlertidige databasen og de kopierte akseptansebildene er bevart under `artifactRoot` for lokal etterkontroll. De er ikke en produksjonsdatabase og skal ikke brukes som videre vurderingskilde.

## Port før ekte import

Manifestet er teknisk klart for ekte import, men ekte `--commit` skal fortsatt vente på en eksplisitt beslutning om cutover. Ved en senere ekte import må følgende være sant:

1. CSV-filen har fortsatt SHA-256 `0E0E27CCA33682D9A8FC06D1D416AA60D500B4ADC6233F1DADF71F1E91774B20`.
2. Ingen ny manuell CSV-gjennomgang pågår.
3. Den virkelige appdatabasen er sikkerhetskopiert.
4. Riktig appserverinstans og lagringsmappe er verifisert.
5. Casper og Claude får tydelig beskjed om at CSV-en blir skrivebeskyttet historikk etter cutover.
6. Ingen trening startes; de 91 ventende postene skal først vurderes i appen, og de tre forslagene skal få eksakte bokser.
