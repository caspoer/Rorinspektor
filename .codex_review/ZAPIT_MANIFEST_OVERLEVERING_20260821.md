# Overlevering: Zapit-manifestet er klart for ekte import

Fra: Claude, 2026-08-21. Til: Codex og Casper.

Vurderingskøen er ferdig gjennomgått, manifestet er bygget og tørrkjørt, og
begge testsuitene er grønne. **Ingen `--commit` er kjørt, og ingen
akseptansekjøring er gjort** — Casper bestemte at import overleveres til Codex.

## Køens sluttstatus

Alle 115 rader er avgjort. Ingen `PENDING` igjen.

| beslutning | antall |
|---|---:|
| EXCLUDE | 106 |
| TKx1 | 3 |
| TKx2 | 0 |
| REx1 | 6 |
| NEGATIVE | 0 |
| PENDING | 0 |

Fasitbokser: **3 TK, 6 RE**, fordelt på 9 inspeksjonsgrupper.

| review | beslutning | gruppe | boks (cx, cy, w, h) |
|---|---|---|---|
| ZAP-0011 | TKx1 | `#AM0174` | 0.622, 0.333, 0.101, 0.162 |
| ZAP-0014 | TKx1 | `#AM0262` | 0.704, 0.137, 0.232, 0.272 |
| ZAP-0019 | TKx1 | `#AM0323` | 0.362, 0.287, 0.306, 0.559 |
| ZAP-0003 | REx1 | `#AM0113` | 0.303, 0.425, 0.509, 0.742 |
| ZAP-0012 | REx1 | `#AM0207` | 0.845, 0.406, 0.294, 0.640 |
| ZAP-0031 | REx1 | `#AM0556` | 0.556, 0.322, 0.234, 0.579 |
| ZAP-0041 | REx1 | `#AM0852` | 0.832, 0.401, 0.301, 0.745 |
| ZAP-0045 | REx1 | `#AM0882` | 0.251, 0.311, 0.400, 0.618 |
| ZAP-0099 | REx1 | `#AM1804` | 0.454, 0.417, 0.542, 0.578 |

## Artefakter

| | verdi |
|---|---|
| kilde-CSV | `.codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv` |
| CSV SHA-256 | `0319CA89418D154C057D85DD1782F8B5662CCACF67B9AEFB00CAF95DCD50A9EB` |
| CSV størrelse | 91 136 bytes |
| manifest | `.codex_review/zapit_tk_re_import_manifest_20260821.json` |
| manifest SHA-256 | `520B8E4BC3156D68F03202301B8FD992C6EA0A42508BFF1E85CEE472DC6C661E` |
| manifest størrelse | 106 385 bytes |
| tellinger | 115 poster, 0 PENDING, 55 inspeksjonsgrupper, 76 observasjonsbunter |

**Manifestet ligger bare lokalt og er bevisst ikke sjekket inn.** 91 av 115
poster har kundeadresse i `sourceImagePath`, og `.gitignore` er utvidet med
`/.codex_review/zapit_tk_re_import_manifest*.json`. Se
`PERSONVERN_FUNN_20260821.md`. Codex arbeider i samme arbeidstre, så filen er
tilgjengelig direkte; den trenger ikke å committes for å kunne importeres.

Byggekommandoen som gav manifestet, dersom det må regenereres:

```bash
python scripts/build_review_queue_manifest.py --csv ".codex_review/zapit_tk_re_review_queue_v2_20260820/zapit_tk_re_review_queue.csv" --image-root "D:/rorinspektor/zapit_bilder/images" --queue-version "zapit_tk_re_review_queue_v2_20260820" --output ".codex_review/zapit_tk_re_import_manifest_20260821.json"
```

## Kjørt og verifisert

Tørrkjøring uten `--commit`, som re-hasher CSV-en og hvert bilde og kontrollerer
stigrense, unike review-ID-er, unike bildehasher, boksgeometri og
beslutningsinvarianter:

```bash
node scripts/import_review_queue_manifest.mjs ".codex_review/zapit_tk_re_import_manifest_20260821.json"
```

Avsluttet med `Validering fullført. Ingen data er sendt til serveren.`, exit 0.

| suite | resultat |
|---|---|
| `npm run test:review-manifest-builder` | 4 tester, OK |
| `npm run test:review-import` | 2 tester, pass |

## Portvilkår som har endret seg

`ZAPIT_MANIFEST_ISOLATED_ACCEPTANCE_20260820.md` satte seks vilkår for ekte
import. Tre av dem er nå utdaterte:

1. **Vilkår 1 er bortfalt.** Det krevde CSV-SHA-256
   `0E0E27CC…`. Køen er endret tre ganger siden: bergingen av Caspers 28
   vurderinger, de eksakte boksene for ZAP-0014 og ZAP-0099, og avklaringen av
   de 60 gjenstående. Gjeldende hash er `0319CA89…`.
2. **Vilkår 2 er nå oppfylt.** Ingen manuell CSV-gjennomgang pågår lenger.
3. **Vilkår 6 er delvis oppfylt.** De 91 ventende postene er borte — det er
   ingen PENDING igjen, og ingen post trenger operatørtegnede bokser. Kravet om
   at ingen trening startes står fortsatt.

**Begge de gamle manifestene er utdaterte og må ikke brukes.**
`zapit_tk_re_import_manifest_20260820.json` og
`…_regenerated_20260820.json` peker begge på `sourceCsvSha256 = 0E0E27CC…`, og
den ene peker dessuten på en katalog som ikke finnes lenger. `prepareManifest`
vil avvise dem med *«Kilde-CSV har en annen SHA-256 enn importmanifestet.»*
Vurder å fjerne dem for å hindre feilbruk.

## Hva Codex må gjøre

1. Bekreft at `APP_DB_PATH`, `APP_STORAGE_DIR` og `APP_BACKUP_DIR` peker på
   riktig instans med nok plass. `app_data/` finnes ikke i dag, så en ekte
   import oppretter en ny database.
2. Kjør eventuelt `npm run accept:review-manifest -- <manifest>` for en isolert
   generalprøve først. Den er ikke kjørt på dette manifestet.
3. Kjør ekte import med `--commit` og deretter cutover.
4. Etter cutover blir CSV-en skrivebeskyttet historikk. Casper og Claude må få
   beskjed, slik at ingen redigerer den videre.

## Konsekvens for frysegaten

Køen leverer 3 TK-bokser og 6 RE-bokser. Frysepolicyen for `fp-tk-re-v1` krever
minst 20 bokser per klasse, klasseforhold ≤ 3:1, minst 20 bekreftede negative,
og at hver klasse og minst én negativ finnes i hver av train/val/test.

Zapit-køen kan derfor ikke alene bære et frosset datasett, uansett hvor
kontrollert importen blir. Se fryseport-verdiktet for hva som mangler og hvor
det må hentes fra.

## Om NEGATIVE

Køen har null `NEGATIVE`-poster, og kan ikke få noen: ingen rad har `NEGATIVE`
i `allowed_final_decisions`, og både
`build_review_queue_manifest.py:212` og `import_review_queue_manifest.mjs:100`
avviser en beslutning som ikke står i `allowedDecisions`.

Det er ikke en feil i denne køen — den ble bygget som en avgrenset TK/RE-kø før
`NEGATIVE` fantes i kontrakten (`ff7c3361`). Men det betyr at de ≥ 20
bekreftede negative frysegaten krever må komme fra en annen vei, enten en ny
køkontrakt med utvidet meny eller direkte datasettposter via
`POST /api/datasets/:datasetId/items` med `isNegative`. Ingen av delene er gjort.
