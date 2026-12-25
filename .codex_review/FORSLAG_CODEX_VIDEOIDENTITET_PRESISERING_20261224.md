# Forslag til Codex: presisering av videoidentitet (ML-009.2), trinn 1–4

Fra Claude, 24.12.2026. Bygger på `FORSLAG_CODEX_VIDEOIDENTITET_20261217.md`
(PR #16) og Caspers gjennomgang av det forslaget 24.12.2026.

Forslaget gjelder låste filer. Ingen av dem er endret. Status nedenfor er
kontrollert ved å lese koden i `codex/ml009-2-video-split-integration`
(PR #20, commit 8726fd9). PR #20 er ikke merget, og den er bare testet med
syntetiske data.

## Sammendrag

**Finnes allerede i PR #20. Behold det:**

- Sperre mot tvetydig videokobling på serveren: import, PATCH, promote og
  frysing, pluss `server/dataset_preparation.py`.
- Transitiv og deterministisk sammenslåing (union-find) i
  `app_server/video_identity.mjs` og `server/dataset_preparation.py`.
- Sjekk av at VideoID og SHA-256 stemmer 1:1 når en rad har begge.
- Hard lekkasjeport før frysing og i Python-eksporten.
- `invalidated_reason` for de 15 gamle kandidatene, filtrert bort i frysing,
  eksport og promote.

**Hull som gjenstår:**

| # | Hull | Trinn |
|---|---|---|
| 0 | ID-begrepet er feil beskrevet, og VideoID og SHA-256 blandes som nøkler | alle |
| 1 | 1:1 håndheves først ved frysing, ikke når radene skrives | 1 |
| 2 | Bekreftelsen av tvetydig kobling lagres bare som 0/1. «Rørstrekk» er ikke definert | 2 |
| 3 | Rader uten noen videoidentitet slipper gjennom og blir bare talt | 3 |
| 4 | Nye data kan flytte bilder mellom splitter, uten at det vises | 3 |
| 5 | Gamle kandidater kan komme inn igjen via en ny kø | 4 |
| 6 | Tester mangler for flere av punktene | alle |

Rekkefølgen følger Caspers forslag: skjema, import og validering → server-sperre
for tvetydig kobling → splitt- og lekkasjeport → gamle kandidater. Hvert trinn
kan gjennomgås og rulles ut for seg.

## 0. ID-begrepet (gjelder alle trinn)

- **SHA-256 er identiteten** til videoinnholdet: 64 heks-tegn, sammenliknes med
  små bokstaver.
- **VideoID (`V-<16 heks>`) er et unikt alias,** ikke en identitet. 16 heks er
  64 bit og SHA-256 er 256 bit, så de kan ikke være 1:1 i seg selv. Paret er
  1:1 bare fordi koblingstabellen nekter brudd. Ordlyden «1:1 med SHA-256» i
  forslaget fra 17.12 er unøyaktig og erstattes av dette.
- **Hvordan VideoID lages, er ikke kontrollert.** Kommentaren i
  `video_identity.mjs` sier «not a hash prefix», men skriptet som lager ID-ene
  (`scripts/pseudonymize_zapit_media.py`) finnes ikke i repoet.
- **Sannsynligheten for kollisjon er ikke problemet.** For tilfeldige eller
  hash-avledede 64-bits ID-er er den omtrent n²/2⁶⁵: rundt 1,6·10⁻¹⁴ for 768
  videoer og 2,7·10⁻⁸ for én million. Kravet er at en kollisjon gir feil, aldri
  sammenslåing. Det oppfylles når radene har begge feltene. Trinn 1 sørger for
  at det gjelder alltid.

### Nøkkelblanding (verifisert ved å lese koden)

`videoSplitGroups` (`video_identity.mjs`, linje 60) og `_merge_video_groups`
(`dataset_preparation.py`, linje 167) bruker `sha:` og `id:` som separate
nøkler. En rad med bare VideoID og en rad med bare SHA-256 for samme video blir
derfor ikke slått sammen, med mindre en tredje rad har begge feltene. Da kan
samme video havne i to splitter.

**Regel å innføre**, samme som i `training/video_identity.py` i denne grenen:

1. En rad med bare VideoID oversettes til SHA-256 via `video_identities`
   (trinn 1) eller via rader som har begge feltene.
2. Etter oversettelsen må alle nøkler være av samme type. En blanding som ikke
   lar seg oversette, gir 409.
3. Når koblingstabellen er gitt, gir en ukjent VideoID 409.

**Delte testvektorer:** `training/tests/fixtures/videoidentitet_vektorer.json`
har 14 tilfeller med forventet resultat eller feilkategori (`format`,
`ikke_1_1`, `blandet`, `ukjent`, `mangler_gruppe`). Kjør samme fil i
`app_server/video_identity.test.mjs` og `server/test_dataset_preparation.py`,
slik at de tre implementasjonene ikke glir fra hverandre.

Vektorene er kjørt mot PR #20 (8726fd9) på to måter:

- `videoSplitGroups` i Node 22.24.0;
- `_video_identity` og `_merge_video_groups` i Python 3.13, via et lite
  testoppsett. Der sjekker testoppsettet selv at gruppen ikke er tom.

Begge gir samme resultat som referansen i 10 av 14 tilfeller, og avviker i de
samme 4:

| Tilfelle | Resultat i PR #20 | Forventet |
|---|---|---|
| `blandet_uten_oversettelse` | A og B i hver sin gruppe | feil `blandet` |
| `koblingstabell_oversetter_videoid` | G-0001 og RPT-0009 i hver sin gruppe | slått sammen |
| `rad_motsier_koblingstabell` | ingen feil | feil `ikke_1_1` |
| `ukjent_videoid_med_koblingstabell` | ingen feil | feil `ukjent` |

Det første er hullet med nøkkelblanding. De tre andre krever
koblingstabellen fra trinn 1, som ikke finnes i PR #20. Der ble tabellen i
vektoren ignorert.

## Trinn 1 – skjema, import og validering

Låste filer: `app_server/schema.sql`, `app_server/db.mjs`,
`app_server/server.mjs` og `scripts/import_review_queue_manifest.mjs`.

### 1.1 Egen tabell for videoidentitet

SQL-en under er kjørt i SQLite 3.55.0 (Python) og i `node:sqlite` med
SQLite 3.54.1 (Node 22.24.0). Den er ikke kjørt på Windows eller mot ekte
database. Resultatet:

- CHECK avviser SHA-256 med store bokstaver, 63 tegn eller tegn som ikke er
  heks.
- CHECK avviser VideoID med små bokstaver, feil lengde eller feil prefiks.
- UNIQUE avviser dobbel VideoID og dobbelt SHA-256.
- Triggerne avviser UPDATE, og DELETE av en identitet som er i bruk.

```sql
CREATE TABLE IF NOT EXISTS video_identities (
  video_sha256 TEXT PRIMARY KEY
    CHECK (length(video_sha256) = 64 AND video_sha256 NOT GLOB '*[^0-9a-f]*'),
  video_id TEXT NOT NULL UNIQUE
    CHECK (length(video_id) = 18 AND substr(video_id, 1, 2) = 'V-' AND substr(video_id, 3) NOT GLOB '*[^0-9A-F]*'),
  registered_by_user_id TEXT NOT NULL,
  registered_at TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS video_identities_no_update BEFORE UPDATE ON video_identities
BEGIN SELECT RAISE(ABORT, 'video_identities kan ikke endres'); END;
CREATE TRIGGER IF NOT EXISTS video_identities_no_delete_in_use BEFORE DELETE ON video_identities
WHEN EXISTS (SELECT 1 FROM review_queue_items WHERE video_sha256 = OLD.video_sha256)
  OR EXISTS (SELECT 1 FROM dataset_items WHERE video_sha256 = OLD.video_sha256)
BEGIN SELECT RAISE(ABORT, 'videoidentiteten er i bruk og kan ikke slettes'); END;
CREATE INDEX IF NOT EXISTS idx_review_queue_items_video_sha256 ON review_queue_items(video_sha256);
CREATE INDEX IF NOT EXISTS idx_dataset_items_video_sha256 ON dataset_items(video_sha256);
```

Valg og begrunnelse:

- **Ingen oppdatering:** en identitet endres aldri. En feil kobling rettes
  ved å ugyldiggjøre radene som bruker den, ikke ved å skrive om historikken.
- **Sletting er tillatt når identiteten ikke er i bruk.** Issue #7 krever en
  slette- og eksportflyt for kundedata. En tabell som aldri kan slettes fra,
  ville stått i veien for den.
- **Kolonnene i radene beholdes** som et øyeblikksbilde av verdien ved import,
  til revisjon. Tabellen er kontrollen.
- **Ingen UNIQUE på video per rad.** Samme video kan stå i mange rader og
  rapporter.
- **Ingen fremmednøkkel fra eksisterende tabeller nå.** Det krever at
  tabellene bygges på nytt i SQLite. Konsistensen kontrolleres i stedet i
  serveren, i samme transaksjon som skrivingen.

### 1.2 Kontroll når radene skrives

Gjelder import, PATCH og PUT av datasettpost.

- **Rad med både VideoID og SHA-256:** slå opp paret i `video_identities`.
  - Finnes ingen av dem: sett inn paret, med innlogget bruker og tidspunkt.
  - Finnes paret: godta.
  - Finnes bare den ene, eller paret er et annet: 409, «VideoID og SHA-256
    er ikke 1:1».
- **Rad med bare én av dem:** slå opp den andre. Finnes den, lagres begge.
  Finnes den ikke, lagres raden. Frysingen stopper da med regelen i punkt 0.
- **Rapportrader** (`reportGroup` satt) krever fortsatt begge feltene, slik
  PR #20 gjør i dag.

## Trinn 2 – tvetydig kobling: sperre på serveren og revisjon

### Finnes allerede i PR #20

| Sted | Oppførsel |
|---|---|
| Import | Tvetydig rad med godkjennende beslutning avvises (400) |
| PATCH av køpost | Krever `videoLinkConfirmed: true` (400), API-test finnes |
| Promote | 409 uten bekreftelse |
| Frysing | 409 uten bekreftelse |
| `dataset_preparation.py` | `tvetydig videokobling mangler operatørbekreftelse` |

### Mangler

- Bekreftelsen lagres som 0/1 i `video_link_confirmed`. Hvem og når finnes
  bare indirekte, via `reviewed_by_user_id` og `reviewed_at`, og de
  overskrives ved neste revisjon.
- PUT av datasettpost (`server.mjs`, linje 1922 og 1927) setter flagget fra
  request-body uten bruker og tidspunkt.
- Hva som ble bekreftet, lagres ikke.

### Forslag

1. **Nye kolonner** i `review_queue_items` og `dataset_items`:
   - `video_link_confirmed_by_user_id TEXT NOT NULL DEFAULT ''`
   - `video_link_confirmed_at TEXT NOT NULL DEFAULT ''`
   - `video_link_confirmation_basis TEXT NOT NULL DEFAULT ''`
2. **Settes bare ved bekreftelse,** med innlogget bruker fra sesjonen, aldri
   fra request-body. `confirmation_basis` er versjonen av definisjonen under,
   for eksempel `rorstrekk-v1`.
3. **Endres beslutningen,** men er fortsatt godkjennende (TK ↔ RE): behold
   bekreftelsen. **Går beslutningen tilbake til PENDING eller EXCLUDE:** tøm
   alle tre feltene. Da må en ny godkjenning bekreftes på nytt.
4. **Promote kopierer alle tre.** Frysing og promote krever alle tre feltene,
   ikke bare flagget.
5. **Eksporten og splittmanifestet tar med feltene,** til revisjon.

### Definisjon av «rørstrekk» (utkast – krever Caspers godkjenning)

> Bildet hører til rapportens rørstrekk når begge disse er oppfylt:
>
> 1. Bildet er fra den videoen (VideoID) som rapporten kobler til strekningen
>    under overskriften «Foto fra …», der funnet står.
> 2. Meterstanden i bildet stemmer med funnets meterangivelse innenfor
>    ±0,5 m. Meterstanden er lest av OCR eller manuelt når OCR ikke kan lese
>    den.
>
> Evidens som lagres: VideoID, strekningsoverskrift (pseudonymisert),
> funnets meter, avlest meter og om avlesningen er OCR eller manuell.

Grunnlaget er matchingmetoden fra ML-009 (PR #15: `strekk_overskrift` og
`OCR_TOLERANSE_M = 0.5`). Det er en metode og ikke en faglig definisjon. Derfor
er dette bare et utkast.

## Trinn 3 – splitt- og lekkasjeport

### 3.1 Regel for manglende videoidentitet

I dag: rader uten noen identitetsfelt telles i `imagesWithoutIdentity`, men
frysingen går gjennom (`assertVideoSplit` og `dataset_preparation.py`, linje
483).

Forslag (venter på Caspers beslutning 1):

- **Nytt felt** i `dataset_versions`: `video_identity_policy`, med verdien
  `required` eller `legacy_exception`. Nye versjoner får `required`.
- **`required`:** frysing gir 409 når `imagesWithoutIdentity > 0`.
- **`legacy_exception`:** bare med begrunnelse, godkjent av en navngitt bruker
  med tidspunkt. Alt dette skrives i splittmanifestet sammen med antallet.
  Før frysing kjøres `training/kildelekkasje.py` lokalt, som i dag.
- **ML-009.2-data** skal alltid ha `required`.

### 3.2 Splittendring ved nye data (verifisert ved å lese koden)

Splitten regnes ut som `sha256(seed:gruppe) % 100`, både i
`splitForInspectionGroup` (`server.mjs`, linje 447) og i `split_for_group`
(`dataset_preparation.py`). Når nye data slår sammen grupper, kan det minste
gruppenavnet bli et annet. Da regnes splitten for hele gruppen ut på nytt, og
bilder kan flytte fra test til train.

Forslag:

- **Ved frysing:** finn siste frosne versjon med samme `name`, og tell bilder
  (etter `image_sha256`) og grupper som har byttet split.
- **Manifestet får `splitChangesFromPrevious`** med disse tallene.
- **Er tallet større enn 0:** vis det i appen, og skriv at modeller trent på
  de to versjonene ikke kan sammenliknes på testsettet.
- Ny versjon kreves allerede, fordi `UNIQUE(name, semantic_version)` gjelder.

### 3.3 Samme regel i JS og Python

Kjør de delte testvektorene (punkt 0) i begge testpakkene.

### 3.4 Lokal krysskildekontroll

`training/kildelekkasje.py` talte VideoID-er som ikke finnes i
koblingstabellen (`videoid_ukjent_i_koblingstabell`), men resultatet var
likevel `ok`. Dette er Claudes fil.

Det er rettet i PR #34 (grenen `claude/kildelekkasje-ukjent-videoid`). PR #34
bygger på PR #24, fordi PR #24 endrer den samme `ok`-linjen. Ingen av dem er
merget ennå. Etter PR #34 gjelder dette:

- **Med koblingstabell:** en ukjent VideoID gjør resultatet ikke ok.
- **Uten koblingstabell:** finnes det SHA-256 i noen kilde, må hver VideoID
  stå sammen med nøyaktig ett SHA-256 i minst én rad. Ellers er resultatet
  ikke ok (`blandet_videonokkel`, `videoid_uten_kobling_til_sha256`).
- **En rad med nøyaktig én VideoID og ett SHA-256** må stemme med
  koblingstabellen, eller 1:1 med de andre radene. Ellers er det en inndatafeil
  (exit 2), og meldingen viser ikke verdiene.
- **Antall per kilde** står i `videoid_uten_oppslag`.
- **Porten `ingen_lekkasje_mellom_splitter`** i
  `training/ml009_2_lokal_validering.py` er ikke bestått i samme tilfeller.
  Den leste ikke `ok`-feltet og ville ellers bestått.

Med koblingstabell er regelen den samme som i `video_identity.py` i denne
PR-en: en VideoID som ikke kan oversettes til SHA-256, gir ikke ok. Ingen
låste filer er endret, og Codex trenger ikke å gjøre noe for dette punktet.

## Trinn 4 – de 15 gamle TK-kandidatene

### Finnes allerede i PR #20

- `scripts/invalidate_ml009_candidates.mjs`:
  - krever nøyaktig 15 review-ID-er, riktig kilde-CSV-hash og riktig bilde-SHA;
  - kjører uten å skrive hvis ikke `--commit` er gitt.
- Serveren:
  - filtrerer bort ugyldiggjorte rader i frysing, eksport og promote;
  - nekter PATCH (409).
- En ny import med samme review-ID i samme kø gir 409. Det er lest i koden
  (`same` krever `!existing.invalidated_reason`), men ikke testet.

### Hull (verifisert ved å lese koden)

Duplikatsjekken ved import gjelder bare én kø (`server.mjs`, linje 1529:
`WHERE review_queue_id=? AND source_image_sha256=?`). Ugyldiggjøringen er
knyttet til rader, ikke til bildet. De samme bildene kan derfor importeres i
en ny kø med nye review-ID-er, uten markering, og deretter godkjennes.

### Forslag

1. **Ny tabell** `invalidated_images`:
   - `source_image_sha256 TEXT PRIMARY KEY`, med samme CHECK som i 1.1;
   - `reason TEXT NOT NULL`;
   - `invalidated_at TEXT NOT NULL`;
   - `manifest_sha256 TEXT NOT NULL`.
2. **Skriptet fyller tabellen** i samme transaksjon som det markerer radene.
3. **Bildene sperres overalt:** import, promote og frysing gir 409 for et bilde
   i `invalidated_images`, uansett kø.
4. **Radene får `invalidated_at`,** slik at det er sporbart når de ble markert.

## Tester som bør legges til

Status ut fra testnavn og søk i PR #20.

| Tilfelle | I PR #20 i dag |
|---|---|
| Samme video i to kilder, transitiv sammenslåing | Ja (`video_identity.test.mjs`, `test_dataset_preparation.py`) |
| Tvetydig rad forsøker godkjenning via API | Ja (`import_review_queue_manifest.test.mjs`) |
| Motstridende VideoID/SHA-256 | Ja (JS og Python) |
| Rad med bare VideoID og rad med bare SHA-256 for samme video | Nei – dekkes av vektorene |
| Ugyldig format på hash eller VideoID | Nei – valideringen finnes, men ingen test |
| Manglende identitet med `required` gir 409 | Nei – bare telling testes |
| Ugyldiggjorte rader er borte fra frysing, eksport og promote | Nei |
| Gamle bilder importert i ny kø blir sperret | Nei – hullet i trinn 4 |
| Bekreftelse lagrer bruker, tidspunkt og grunnlag | Nei – trinn 2 |
| `splitChangesFromPrevious` ved sammenslåing | Nei – trinn 3.2 |

## Beslutninger som venter på Casper

1. **Eldre data uten videoidentitet:** sperre, eller unntak med lagret
   begrunnelse? *Anbefaling:* `required` for ML-009.2 og nye versjoner. Eldre
   data bare med `legacy_exception`.
2. **Revisjon av bekreftelsen:** tre kolonner eller egen tabell? *Anbefaling:*
   tre kolonner nå. Det holder for én pilot.
3. **Definisjonen av «rørstrekk»** i trinn 2: godkjenn, eller endre utkastet.
4. **PR #20:** behold den, og gjennomgå den i rekkefølgen trinn 1–4. Ta hullene
   over som egne, små PR-er etterpå. *Anbefaling:* ja. Å dele opp #20 nå betyr
   omarbeid og en lengre kjede (#12 → #15 → #16 → #20).

## Hva Claude har endret i grenen `claude/brave-dirac-yzvbhr`

Ingen låste filer er endret.

- **`training/video_identity.py`:**
  - riktig ordlyd om VideoID og SHA-256;
  - `videonokkel()` nekter ugyldig format, uten å vise verdien;
  - nye funksjoner `kanoniske_videonokler()`, `aliaser_fra_rader()`,
    `videoaliaser()` og `splittgrupper_fra_rader()`;
  - `splittgrupper()` og `finn_splittlekkasje()` tar `aliaser`, og nekter
    blandet nøkkeltype og ukjent VideoID;
  - `kontroller-splitt` har fått `--koblingstabell`;
  - merknad om at nye data kan endre splitten.
- **`training/build_report_tk_candidates.py`:** bare docstring.
- **`training/tests/test_video_identity.py`:** 23 nye tester. 14 av dem er
  vektorer, de øvrige 9 er tester av funksjonene og CLI-en. Den gamle testen
  brukte ugyldige nøkler («a», «b») og bruker nå SHA-256.
- **`training/tests/fixtures/videoidentitet_vektorer.json`:** de delte
  vektorene.
