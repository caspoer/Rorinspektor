# Zapit-manifest: dry-run og regenereringskrav

Dato: 20.08.2026

Kontrollert av: Codex

Manifest: `D:\rorinspektor\.codex_review\zapit_tk_re_import_manifest_20260820.json`

Kilde-CSV: `D:\rorinspektor\.codex_review\zapit_tk_re_review_queue_v2_20260820\zapit_tk_re_review_queue.csv`

## Resultat

### Oppfølging etter kontraktoppdateringen

Codex bygget en ny manifestkandidat deterministisk fra den nå validerte CSV-snapshoten, uten å endre Claudes opprinnelige manifest:

```text
D:\rorinspektor\.codex_review\zapit_tk_re_import_manifest_regenerated_20260820.json
```

Den nye kandidaten passerte den offisielle dry-run-importøren:

```json
{
  "mode": "dry-run",
  "queueVersion": "zapit_tk_re_review_queue_v2_20260820",
  "sourceCsvSha256": "0E0E27CCA33682D9A8FC06D1D416AA60D500B4ADC6233F1DADF71F1E91774B20",
  "imageRoot": "D:\\rorinspektor\\zapit_bilder\\images",
  "counts": {
    "itemCount": 115,
    "pendingCount": 91,
    "inspectionGroupCount": 60,
    "observationBundleCount": 81
  }
}
```

De 91 ventende postene består av 88 opprinnelig ventende rader og tre brukeravklarte positive rader som mangler eksakt boks. De tre er bevart som `suggestedDecision`, ikke som ferdig fasit. Resultatet avsluttet med `Validering fullført. Ingen data er sendt til serveren.`

Denne kandidaten er nå teknisk importklar, men `--commit` og cutover er fortsatt ikke utført. CSV-en må forbli uendret fra hashverdien over dersom kandidaten senere skal importeres.

### Opprinnelig levert manifest

Dry-run ble kjørt på nytt etter at importkontrakten ble utvidet med `suggestedDecision`:

```powershell
node scripts/import_review_queue_manifest.mjs D:\rorinspektor\.codex_review\zapit_tk_re_import_manifest_20260820.json
```

Resultat:

```text
Import av vurderingskø mislyktes: sourceCsvPath mangler.
```

Dette er en sikker valideringsstopp. Kommandoen ble kjørt uten `--commit`; ingen bilder ble lastet opp, ingen databaseposter ble opprettet, ingen cutover ble utført og CSV-en er fortsatt autoritativ.

## Det som er konsistent

- Manifestet har 115 poster og dagens CSV har 115 rader.
- Ingen dupliserte `reviewId`-er.
- Ingen dupliserte bildefingeravtrykk.
- Ingen review-ID mangler i noen av kildene.
- Alle 115 kildebilder finnes.
- Alle bilder ligger under forventet rot `D:\rorinspektor\zapit_bilder\images`.
- Alle 115 bildehashene samsvarer med de faktiske filbytene.

Bildefiler og stabile identiteter kan derfor gjenbrukes ved regenerering; de skal ikke kopieres, endres eller rehashes til andre bytes.

## Blokkerende avvik

### 1. Manglende rotfelter

Manifestet inneholder bare:

```text
schemaVersion, queueVersion, sourceCsvSha256, items
```

Følgende påkrevde rotfelter mangler:

```json
"sourceCsvPath": "D:\\rorinspektor\\.codex_review\\zapit_tk_re_review_queue_v2_20260820\\zapit_tk_re_review_queue.csv",
"imageRoot": "D:\\rorinspektor\\zapit_bilder\\images"
```

### 2. Manifestet er bygget fra en eldre CSV-revisjon

- Hash i manifestet: `726596A727FF03131D94A242209F65EE39A80F4E893102D494D04612403877B2`
- Faktisk hash for dagens CSV: `0E0E27CCA33682D9A8FC06D1D416AA60D500B4ADC6233F1DADF71F1E91774B20`

Manifestets beslutninger:

| Beslutning | Antall |
|---|---:|
| `PENDING` | 98 |
| `EXCLUDE` | 15 |
| `TKx1` | 1 |
| `REx1` | 1 |

Dagens CSV:

| Beslutning | Antall |
|---|---:|
| `PENDING` | 88 |
| `EXCLUDE` | 23 |
| `TKx1` | 2 |
| `REx1` | 2 |

De ti beslutningsendringene som mangler i manifestet er:

| Review-ID | Manifest | Dagens CSV |
|---|---|---|
| `ZAP-0015` | `PENDING` | `TKx1` |
| `ZAP-0016` | `PENDING` | `EXCLUDE` |
| `ZAP-0017` | `PENDING` | `EXCLUDE` |
| `ZAP-0022` | `PENDING` | `EXCLUDE` |
| `ZAP-0023` | `PENDING` | `EXCLUDE` |
| `ZAP-0024` | `PENDING` | `EXCLUDE` |
| `ZAP-0099` | `PENDING` | `REx1` |
| `ZAP-0100` | `PENDING` | `EXCLUDE` |
| `ZAP-0101` | `PENDING` | `EXCLUDE` |
| `ZAP-0102` | `PENDING` | `EXCLUDE` |

### 3. Ugyldig beslutningsnavn

61 manifestposter bruker `RE` i `allowedDecisions`. Køkontrakten bruker beslutningsnavnet `REx1`; `RE` er ikke en gyldig beslutning.

Dette er en ren navnemapping i manifestet:

```text
RE -> REx1
```

Det er ikke en tillatelse til å omklassifisere bildet.

### 4. Annotasjonene har feil format

17 poster bruker den eldre formen:

```json
{
  "structure": "RE",
  "boxesYolo": "RE@(cx,cy,w,h)"
}
```

Importkontrakten krever:

```json
{
  "className": "retningsendring",
  "bbox": { "cx": 0.3, "cy": 0.4, "w": 0.2, "h": 0.1 }
}
```

Alle 15 `EXCLUDE`-postene i det leverte manifestet har en falsk `NONE`-annotasjon. `EXCLUDE` skal alltid ha:

```json
"annotations": []
```

### 5. Tre brukeravklarte positive rader mangler eksakte bokser

Dagens CSV har disse endelige klassifiseringene uten `final_boxes_yolo`:

- `ZAP-0014`: `TKx1`
- `ZAP-0015`: `TKx1`
- `ZAP-0099`: `REx1`

De må ikke importeres som ferdig fasit uten bokser. Den nye, støttede representasjonen er:

```json
{
  "decision": "PENDING",
  "suggestedDecision": "TKx1",
  "annotations": []
}
```

For `ZAP-0099` brukes tilsvarende `suggestedDecision: "REx1"`. Appen vil forhåndsvelge klassen, vise at boksen mangler og kreve at Casper tegner riktig boks før vurderingen kan lagres som fasit.

`ZAP-0003` har derimot en eksakt RE-boks i CSV-en og kan konverteres deterministisk:

```json
{
  "decision": "REx1",
  "suggestedDecision": "",
  "annotations": [
    {
      "className": "retningsendring",
      "bbox": {
        "cx": 0.302604,
        "cy": 0.425000,
        "w": 0.509375,
        "h": 0.741667
      }
    }
  ]
}
```

Denne boksen passerer den tekniske størrelsesporten, men må fortsatt kontrolleres visuelt før eventuell promotering.

## Eksakte regenereringskrav til Claude

1. Bygg manifestet på nytt fra dagens 115 CSV-rader, ikke fra den eldre manifestkopien.
2. Legg inn de to påkrevde rotfeltene `sourceCsvPath` og `imageRoot` med stiene over.
3. Beregn `sourceCsvSha256` fra dagens CSV etter at CSV-gjennomgangen er stoppet for den aktuelle revisjonen.
4. Bevar de eksisterende 115 `reviewId`-ene, bildefilene og bildehashene uendret.
5. Map bare beslutningsnavnet `RE` til `REx1` i `allowedDecisions`.
6. Bruk `annotations: []` for alle `PENDING`- og `EXCLUDE`-poster.
7. Konverter bare komplette positive YOLO-bokser til `{className,bbox}`.
8. Representer `ZAP-0014`, `ZAP-0015` og `ZAP-0099` som `PENDING` med korrekt `suggestedDecision` og tom annotasjonsliste.
9. Bevar `boxRule`, inspeksjonsgruppe, observasjonsbunt og vurderingsnotat uten semantisk omskriving.
10. Lever det regenererte manifestet til ny Codex-dry-run. Ikke bruk `--commit`, ikke skriv til databasen og ikke start trening.

Autoritativt manifestformat er dokumentert i `D:\rorinspektor\.codex_review\REVIEW_QUEUE_MANIFEST_SCHEMA_V1.md`.
