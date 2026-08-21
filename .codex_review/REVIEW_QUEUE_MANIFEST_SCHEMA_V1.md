# Vurderingskø: importmanifest schemaVersion 1

Dato: 20.08.2026  
Eier av import/cutover: Codex  
Tillatt produsent av manifest: Claude eller et kontrollert lokalt script

## Formål

Manifestet er den eneste tillatte broen fra den eksisterende, manuelle CSV-køen til appserverens vurderingskø. Importen er énveis. Etter eksplisitt cutover er serverdatabasen autoritativ, og kilde-CSV-en blir skrivebeskyttet historikk.

Manifestet oppretter ikke treningsdata direkte. Positive poster og eksplisitt bekreftede `NEGATIVE`-poster må først vurderes i appen og deretter promoteres eksplisitt til et datasettutkast. `PENDING` og `EXCLUDE` kan ikke promoteres.

Denne køtypen er taksonomibundet til `fp-tk-re-v1`. Verken positive poster eller `NEGATIVE`-poster kan promoteres til et flerklassedatasett: et bilde som er kontrollert for TK/RE er ikke dermed kontrollert for RB, FS eller senere klasser. Slike datasett krever en ny full vurdering av alle aktive klasser.

## Komplett eksempel

```json
{
  "schemaVersion": 1,
  "queueVersion": "zapit_tk_re_review_queue_v2_20260820",
  "sourceCsvPath": "D:\\rorinspektor\\.codex_review\\zapit_tk_re_review_queue_v2_20260820\\zapit_tk_re_review_queue.csv",
  "sourceCsvSha256": "0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF",
  "imageRoot": "D:\\rorinspektor\\zapit_bilder\\images",
  "items": [
    {
      "reviewId": "ZAP-0001",
      "inspectionGroup": "#AM0174",
      "observationBundle": "#AM0174::9e1d8af698",
      "sourceImagePath": "D:\\rorinspektor\\zapit_bilder\\images\\eksempel.jpg",
      "sourceImageSha256": "FEDCBA9876543210FEDCBA9876543210FEDCBA9876543210FEDCBA9876543210",
      "allowedDecisions": ["TKx1", "TKx2", "REx1", "NEGATIVE", "EXCLUDE"],
      "boxRule": "Marker bare selve tilkoblingspunktet.",
      "decision": "PENDING",
      "suggestedDecision": "TKx1",
      "annotations": [],
      "reviewerNote": ""
    }
  ]
}
```

SHA-verdiene i eksemplet er plassholdere og skal erstattes med faktiske SHA-256-fingeravtrykk.

## Rotfelter

| Felt | Type | Krav |
|---|---|---|
| `schemaVersion` | heltall | Må være nøyaktig `1` |
| `queueVersion` | tekst | Påkrevd, stabilt og versjonert kønavn |
| `sourceCsvPath` | tekst | Påkrevd filsti til CSV-en manifestet ble bygget fra |
| `sourceCsvSha256` | tekst | Påkrevd SHA-256, 64 heksadesimale tegn |
| `imageRoot` | tekst | Påkrevd rotmappe; alle kildebilder må ligge under denne |
| `items` | liste | Påkrevd og ikke tom; nøyaktig én post per CSV-rad/review-ID |

Relative stier løses relativt til mappen som inneholder manifestfilen. Absolutte stier anbefales for den første kontrollerte Zapit-importen for å unngå tvetydighet.

## Felt per køpost

| Felt | Type | Krav |
|---|---|---|
| `reviewId` | tekst | Påkrevd og unik i manifestet; idempotensnøkkel |
| `inspectionGroup` | tekst | Påkrevd; må bevare inspeksjonsidentiteten fra køen |
| `observationBundle` | tekst | Kan være tom; bevares uten sammenslåing av bilder |
| `sourceImagePath` | tekst | Påkrevd; må eksistere og ligge under `imageRoot` |
| `sourceImageSha256` | tekst | Påkrevd, korrekt og unik i manifestet |
| `allowedDecisions` | liste | Ikke tom delmengde av `TKx1`, `TKx2`, `REx1`, `NEGATIVE`, `EXCLUDE` |
| `boxRule` | tekst | Bevar køens regel/instruksjon for bildet |
| `decision` | tekst | `PENDING`, `TKx1`, `TKx2`, `REx1`, `NEGATIVE` eller `EXCLUDE` |
| `suggestedDecision` | tekst | Valgfri. Brukes bare for å bevare en brukeravklart klasse når eksakt boks mangler; tom eller en tillatt, ikke-`PENDING` beslutning |
| `annotations` | liste | Må samsvare eksakt med beslutningen |
| `reviewerNote` | tekst | Bevar eksisterende vurderingsnotat; kan være tomt |

Samme bildefingeravtrykk kan ikke registreres under flere review-ID-er. Hvis to CSV-rader faktisk peker på identiske bytes, skal dette rapporteres som en konflikt til Casper/Codex, ikke omgås ved å endre filen eller hashen.

`suggestedDecision` er ikke fasit. En post med brukeravklart TK/RE, men uten eksakte bokser, skal importeres som `decision: "PENDING"`, med beslutningen i `suggestedDecision` og `annotations: []`. Vurderingsflaten forhåndsvelger da klassen, men krever fortsatt at operatøren tegner riktig antall bokser og lagrer før posten blir endelig. Når en endelig vurdering lagres, fjernes forslaget.

## Annotasjoner og boksregler

Hver annotasjon har denne formen:

```json
{
  "className": "stikkledning",
  "bbox": {
    "cx": 0.40,
    "cy": 0.35,
    "w": 0.16,
    "h": 0.13
  }
}
```

Tillatte `className`-verdier i schemaVersion 1:

- `stikkledning` for TK;
- `retningsendring` for RE.

Beslutningsinvarianter:

| Beslutning | Påkrevde annotasjoner |
|---|---|
| `PENDING` | Ingen bokser |
| `TKx1` | Nøyaktig én `stikkledning`-boks |
| `TKx2` | Nøyaktig to `stikkledning`-bokser |
| `REx1` | Nøyaktig én `retningsendring`-boks |
| `NEGATIVE` | Ingen bokser; bildet er visuelt kontrollert og inneholder ingen treningsklasse |
| `EXCLUDE` | Ingen bokser |

Alle koordinater er normaliserte YOLO-koordinater. Boksen må ligge helt inne i bildet. Importverktøyet avviser bredde/høyde over `0.9`, areal over `0.45`, null/negative dimensjoner og bokser som går utenfor bildekanten. Dette er en teknisk minsteport; visuell semantikk må fortsatt kontrolleres av operatøren.

Semantiske regler:

- TK dekker bare selve tilkoblingspunktet, ikke hele grenrøret, veggen eller skyggen.
- RE dekker bare den lokaliserte overgangen, ikke hele røret eller bildet.
- To uavhengige sidegrener er `TKx2`.
- To åpninger som viser hovedløpets fortsettelse gjennom en retningsendring er `REx1`.
- Et tydelig og visuelt kontrollert bilde uten TK eller RE er `NEGATIVE`; det kan promoteres som et eksplisitt hardt negativt bilde.
- Uklart bilde er `EXCLUDE`, aldri automatisk negativt.
- Umerket eller manglende label er aldri automatisk negativt.

## Validering og import

Dry-run, uten serverendringer:

```powershell
node scripts/import_review_queue_manifest.mjs D:\sti\til\manifest.json
```

Forventet sluttmelding:

```text
Validering fullført. Ingen data er sendt til serveren.
```

Importverktøyet beregner fire cutover-tellinger fra manifestet:

- `itemCount`;
- `pendingCount`;
- `inspectionGroupCount`;
- `observationBundleCount`.

De fire tellingene må samsvare nøyaktig med serverens importkladd før cutover godtas.

`--commit` krever en eksplisitt, autorisert Codex-operasjon og autentisering via `RI_IMPORT_EMAIL` og `RI_IMPORT_PASSWORD`. Claude og Casper skal ikke kjøre `--commit` på egen hånd i denne fasen.

## Idempotens og gjenopptak

- Køen identifiseres idempotent med kilde-CSV-ens SHA-256.
- En review-ID kan importeres på nytt bare når hele det uforanderlige kildegrunnlaget er identisk.
- Beslutning, forslag, bokser, boksregel og notat inngår i idempotenskontrollen før cutover; avvik avvises i stedet for å bli oversett.
- Identiske bildebytes for samme bruker gjenbruker samme serverfil og lager ikke en ny opplasting.
- En avbrutt import kan startes på nytt; ferdige poster gjenbrukes og resten importeres.
- Når cutover allerede er fullført, verifiseres den eksisterende køen mot manifestet og ingen data endres.

Dette er verifisert i `scripts/import_review_queue_manifest.test.mjs`.

## Status før ekte Zapit-import

Per 20.08.2026 er verktøyet og testene klare, men den ekte Zapit-køen er ikke importert og ingen ekte cutover er utført. CSV/chat er derfor fortsatt aktiv arbeidsflyt til Codex uttrykkelig melder overgang.
