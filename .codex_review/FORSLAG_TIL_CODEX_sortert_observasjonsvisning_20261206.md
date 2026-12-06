# Forslag til Codex: sortert visning av jobbobservasjoner

Fra Claude, 06.12.2026. Dette er et forslag og ingen endring i appen. Det erstatter forslag 1 i `FORSLAG_TIL_CODEX_observasjonssortering_20261206.md`, som feilaktig pekte på `JobDetail.jsx` (se tabellen under).

## Avgjort av Casper

- Observasjonene sorteres først etter kategori (`type` / `observation_type`), i samme rekkefølge som `OBSERVATIONS` i `src/constants/observations.js`.
- Etter `OBSERVATIONS` kommer `normal`, så `MATERIAL_KLASSER`, så ukjente typer og til slutt observasjoner uten type.
- Innen hver kategori sorteres de etter avstand langs røret (`avstand`), stigende.
- Når nøkkelen er lik, beholdes opprinnelig rekkefølge.
- Ingenting slettes eller endres i lagrede data. Sorteringen gjelder bare visningen.

## Hvor observasjonene vises i dag

| Sted | Låst for Claude | I dag |
| --- | --- | --- |
| `src/pages/JobDetail.jsx:123`, `:192–196` | ja | Viser bare antallet («⚠ N avvik registrert»). Det finnes ingen liste her, så ingen endring trengs. |
| `src/pages/Manual.jsx:42–46`, `:246` | nei | `getConfirmed()` sorterer bekreftede observasjoner etter `(a.avstand \|\| 0)`, og listen vises på linje 246. |
| `src/pages/Review.jsx:133–136`, `:241` | nei | AI-funn hentes fra `sessionStorage` og vises i den rekkefølgen analysen leverte dem. `updateFinding(i, patch)` på linje 141 bruker indeksen i `findings`. |
| `src/pages/Report.jsx:89` | ja | Sorterer på `(a.avstand \|\| 0)`. Bør stå som den er. |
| `src/lib/storage.js:477–483` | ja | `jobFromServer` grupperer observasjonene per `segmentId`. De som mangler strekning, legges i første strekning. |
| `app_server/server.mjs:1134` | ja | `ORDER BY distance_m, created_at` for hele jobben. Bør stå som den er. |

## Funn som påvirker sorteringen

1. **Tom avstand blir 0 m.** `Manual.jsx:66` lagrer `parseFloat(form.avstand) || 0`. En manuell observasjon uten avstand kan derfor ikke skilles fra en ved 0 m. Den havner først i kategorien, og skriptets F3-flagg fanger den ikke. Serveren godtar `null` (`numberOrNull`, `server.mjs:82–87`), og `distance_m` kan være NULL (`schema.sql:103`).
2. **Lokale observasjoner mangler `createdAt`** til de er synkronisert. `Manual.jsx:63–68` setter bare `id`. Er nøkkelen lik, faller sorteringen derfor tilbake på rekkefølgen i listen.
3. **Observasjoner uten strekning havner i strekning 1** (`storage.js:483`). I den nye visningen blandes de inn i kategoriene til strekning 1. Skriptet `scripts/sort_observations_report.py` holder dem i en egen gruppe.
4. **`Review.jsx:160` erstatter strekningens `obs`** med `{ ...seg, obs: confirmed }`, altså bare funnene som ble bekreftet i denne gjennomgangen. Observasjoner som allerede lå på strekningen, for eksempel manuelle, er ikke med i den nye listen. Claude har ikke undersøkt om dette er tilsiktet. Det er ikke en del av dette forslaget, men det angår regelen om at ingenting skal slettes.

## Forslag

### 1. Ny hjelpefil `src/lib/observationOrder.js`

Hjelpefilen er en ren funksjon uten React og uten lagring. Kategorirekkefølgen leses fra de samme konstantene som skriptet bruker, så visningen og rapporten fra skriptet blir like.

```js
import { OBSERVATIONS, MATERIAL_KLASSER } from '../constants/observations.js'

// Kategorirekkefølge: OBSERVATIONS i definert rekkefølge, så normal, så MATERIAL_KLASSER,
// så ukjente typer, til slutt observasjoner uten type. Samme rekkefølge som
// scripts/sort_observations_report.py bruker.
const NORMAL_TYPE = 'normal'
const CATEGORY_RANK = new Map([
  ...OBSERVATIONS.map((observation, index) => [observation.id, index]),
  [NORMAL_TYPE, OBSERVATIONS.length],
  ...MATERIAL_KLASSER.map((material, index) => [material.id, OBSERVATIONS.length + 1 + index]),
])
const UNKNOWN_RANK = OBSERVATIONS.length + 1 + MATERIAL_KLASSER.length
const EMPTY_RANK = UNKNOWN_RANK + 1

export function categoryRank(type) {
  if (typeof type !== 'string' || type.trim() === '') return EMPTY_RANK
  return CATEGORY_RANK.has(type) ? CATEGORY_RANK.get(type) : UNKNOWN_RANK
}

// Bare endelige tall regnes som avstand. null, tom streng og tekst havner sist i kategorien.
function distanceOf(observation) {
  const value = observation?.avstand
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function createdAtOf(observation) {
  const value = observation?.createdAt
  return typeof value === 'string' && value !== '' ? value : null
}

function compareAt(list, left, right) {
  const a = list[left]
  const b = list[right]

  const rankDifference = categoryRank(a?.type) - categoryRank(b?.type)
  if (rankDifference !== 0) return rankDifference

  const distanceA = distanceOf(a)
  const distanceB = distanceOf(b)
  if (distanceA === null && distanceB !== null) return 1
  if (distanceA !== null && distanceB === null) return -1
  if (distanceA !== null && distanceA !== distanceB) return distanceA - distanceB

  const createdA = createdAtOf(a)
  const createdB = createdAtOf(b)
  if (createdA !== null && createdB !== null && createdA !== createdB) return createdA < createdB ? -1 : 1

  // Lik nøkkel: behold rekkefølgen observasjonene kom i.
  return left - right
}

// Returnerer indeksene i sortert rekkefølge. Listen endres ikke.
// Brukes der visningen må kjenne den opprinnelige indeksen (Review.jsx: updateFinding(i, patch)).
export function sortedObservationIndices(list) {
  if (!Array.isArray(list)) return []
  return list.map((_, index) => index).sort((left, right) => compareAt(list, left, right))
}

// Returnerer en ny, sortert liste med de samme objektene. Listen som sendes inn endres ikke.
export function sortObservations(list) {
  if (!Array.isArray(list)) return []
  return sortedObservationIndices(list).map(index => list[index])
}
```

Designvalg:

- **Bare `type` bestemmer kategorien.** `Manual.jsx:103` og `Review.jsx:154` slår også opp på `kode` når `type` ikke treffer. Her brukes bare `type`, slik som i skriptet, der et avvik mellom `type` og `kode` flagges som F7 i stedet for å bli rettet i stillhet.
- **Nøkkelen ender på indeksen i listen.** Sammenligningen gir dermed aldri likhet, og resultatet avhenger ikke av om JavaScript-motorens `sort` er stabil.
- **Ingen `useMemo` er nødvendig.** Listene er per strekning, og sorteringen er O(n log n) på objekter som allerede ligger i minnet.

### 2. Test `src/lib/observationOrder.test.mjs`

Legg den til i `package.json` som `"test:observation-order": "node --test src/lib/observationOrder.test.mjs"`, på samme måte som `test:model-registry`.

```js
import test from 'node:test'
import assert from 'node:assert/strict'

import { OBSERVATIONS, MATERIAL_KLASSER } from '../constants/observations.js'
import { categoryRank, sortObservations, sortedObservationIndices } from './observationOrder.js'

const ids = list => list.map(observation => observation.id)

test('kategorirekkefølgen følger OBSERVATIONS, så normal, materialer, ukjent og tom', () => {
  assert.equal(categoryRank(OBSERVATIONS[0].id), 0)
  assert.equal(categoryRank(OBSERVATIONS.at(-1).id), OBSERVATIONS.length - 1)
  assert.equal(categoryRank('normal'), OBSERVATIONS.length)
  assert.equal(categoryRank(MATERIAL_KLASSER[0].id), OBSERVATIONS.length + 1)
  assert.ok(categoryRank('finnes_ikke') > categoryRank(MATERIAL_KLASSER.at(-1).id))
  assert.ok(categoryRank('') > categoryRank('finnes_ikke'))
  assert.equal(categoryRank(undefined), categoryRank(''))
})

test('sorterer på kategori først og deretter avstand', () => {
  const list = [
    { id: 'rot-5', type: 'rotinntrenging', avstand: 5 },
    { id: 'crl-9', type: 'sprekk_lang', avstand: 9 },
    { id: 'crl-2', type: 'sprekk_lang', avstand: 2 },
    { id: 'crc-1', type: 'sprekk_tverr', avstand: 1 },
  ]
  assert.deepEqual(ids(sortObservations(list)), ['crl-2', 'crl-9', 'crc-1', 'rot-5'])
})

test('normal og materialklasser havner etter alle observasjonstyper', () => {
  const list = [
    { id: 'mat', type: MATERIAL_KLASSER[0].id, avstand: 0 },
    { id: 'normal', type: 'normal', avstand: 0 },
    { id: 'siste-type', type: OBSERVATIONS.at(-1).id, avstand: 50 },
  ]
  assert.deepEqual(ids(sortObservations(list)), ['siste-type', 'normal', 'mat'])
})

test('manglende eller ugyldig avstand havner sist i kategorien', () => {
  const list = [
    { id: 'tekst', type: 'sprekk_lang', avstand: '12,5' },
    { id: 'null', type: 'sprekk_lang', avstand: null },
    { id: 'ok', type: 'sprekk_lang', avstand: 3 },
    { id: 'nan', type: 'sprekk_lang', avstand: Number.NaN },
    { id: 'null-annen', type: 'sprekk_tverr', avstand: null },
  ]
  assert.deepEqual(ids(sortObservations(list)), ['ok', 'tekst', 'null', 'nan', 'null-annen'])
  assert.deepEqual(ids(sortObservations([list[1], list[2]])), ['ok', 'null'])
  assert.deepEqual(ids(sortObservations([list[2], list[1]])), ['ok', 'null'])
})

test('lik nøkkel sorteres på createdAt og ellers på opprinnelig rekkefølge', () => {
  const list = [
    { id: 'b', type: 'sprekk_lang', avstand: 2, createdAt: '2026-12-06T10:00:02Z' },
    { id: 'a', type: 'sprekk_lang', avstand: 2, createdAt: '2026-12-06T10:00:01Z' },
    { id: 'lokal-1', type: 'sprekk_tverr', avstand: 4 },
    { id: 'lokal-2', type: 'sprekk_tverr', avstand: 4 },
  ]
  assert.deepEqual(ids(sortObservations(list)), ['a', 'b', 'lokal-1', 'lokal-2'])
})

test('indeksene peker tilbake i den opprinnelige listen, og listen endres ikke', () => {
  const list = [
    { id: 'rot', type: 'rotinntrenging', avstand: 1 },
    { id: 'crl', type: 'sprekk_lang', avstand: 1 },
  ]
  const before = [...list]
  assert.deepEqual(sortedObservationIndices(list), [1, 0])
  assert.deepEqual(list, before)
})

test('tåler tom liste og annet enn en liste', () => {
  assert.deepEqual(sortObservations([]), [])
  assert.deepEqual(sortObservations(undefined), [])
  assert.deepEqual(sortedObservationIndices(null), [])
})
```

### 3. `Manual.jsx`: listen over registrerte observasjoner

Bytt avstandssorteringen i `getConfirmed()` (linje 42–46) med den nye hjelpefunksjonen:

```diff
+import { sortObservations } from '../lib/observationOrder.js'
 ...
   const getConfirmed = () => {
     const seg = getSegment()
-    if (seg) return (seg.obs || []).filter(o => o.status === 'confirmed').sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
-    return (job.obs || []).filter(o => o.status === 'confirmed').sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
+    const source = seg ? seg.obs : job.obs
+    return sortObservations((source || []).filter(o => o.status === 'confirmed'))
   }
```

`deleteObs(obsId)` finner observasjonen på `id`, så endret rekkefølge påvirker ikke sletting.

### 4. `Review.jsx`: gjennomgang av AI-funn, med veksler

Funnene kommer i den rekkefølgen analysen leverte dem. Bruk indeksene, slik at `updateFinding(i, patch)` fortsatt treffer riktig funn. Foreslått med en veksler mellom «Kategori» og «Video», fordi operatøren kan ha behov for å følge videoen (se beslutning 1):

```diff
+import { sortedObservationIndices } from '../lib/observationOrder.js'
 ...
+  const [rekkefolge, setRekkefolge] = useState('kategori')
+  const visningsrekkefolge = rekkefolge === 'kategori'
+    ? sortedObservationIndices(findings)
+    : findings.map((_, i) => i)
 ...
-        {findings.map((f, i) => (
-          <FindingCard key={f.id || i} f={f} onUpdate={patch => updateFinding(i, patch)} />
-        ))}
+        {visningsrekkefolge.map(i => (
+          <FindingCard key={findings[i].id || i} f={findings[i]} onUpdate={patch => updateFinding(i, patch)} />
+        ))}
```

`useState('kategori')` må stå sammen med de andre `useState`-kallene (linje 133–137), før de tidlige `return`-ene på linje 195 og 197, slik React krever for hooks. `useState` er allerede importert på linje 1. Vekslerens utseende overlates til Codex, og den bør følge `T`-temaet i fila. `finishReview()` (linje 149–) leser `findings` og ikke visningsrekkefølgen, så det som lagres, endres ikke.

### 5. Endres ikke

- `JobDetail.jsx`: viser ingen liste.
- `Report.jsx`, `exportPdf.js` og `reportSnapshot.js`: rapporten beholder avstandsrekkefølgen langs strekningen. Inspeksjonsrapporter etter NS-EN 13508-2 lister vanligvis observasjonene i avstandsrekkefølge. Claude har ikke kontrollert dette mot selve standardteksten.
- `server.mjs:1134` og API-kontrakten.
- Databasen: ingen kolonne for lagret rekkefølge, fordi rekkefølgen alltid kan utledes av feltene.

## Hva Claude har kjørt

- Hjelpefilen og testen over ble kjørt i en egen kopi, med en kopi av den ekte `src/constants/observations.js`, på Node 22.23.5: 7 av 7 tester besto.
- Mutasjonskontroll: 7 bevisste feil ble lagt inn én om gangen, og hver av dem fikk minst én test til å feile. Feilene gjaldt rekkefølgen ved lik nøkkel, plasseringen av manglende avstand (begge retninger), plasseringen av `normal`, `createdAt`, `Number.isFinite` og tom type.
- Kategorirekkefølgen fra `categoryRank` er identisk med rekkefølgen i `scripts/sort_observations_report.py` (`load_taxonomy`), alle 40 klassene: 32 observasjonstyper, `normal` og 7 materialklasser.
- **Ikke kjørt:** appen, `Manual.jsx` og `Review.jsx` med endringene, Android-WebView og ende-til-ende-tester. Ingen filer i `src/` er endret.

## Beslutninger for Casper og Codex

1. **Skal `Review` vise kategorirekkefølge eller videorekkefølge som standard?** Anbefaling: kategori som standard, med veksler til video. Det følger Caspers valg, og hvert kort viser sitt eget bilde fra videoen når det finnes.
2. **Skal listen i `Manual` gå fra avstandsrekkefølge til kategorirekkefølge?** Anbefaling: ja, fordi den følger Caspers valg og bare gjelder visningen.
3. **Skal PDF-rapporten beholde avstandsrekkefølgen?** Anbefaling: ja, inntil standardteksten er kontrollert.
4. **Skal tom avstand i `Manual.jsx:66` lagres som `null` i stedet for 0?** Anbefaling: ja. Da plasseres den sist i visningen og blir flagget med F3 av skriptet. Serveren godtar allerede `null`. `Report.jsx:89` og `exportPdf.js:174` håndterer `null`, men Codex bør teste rapporten med en slik observasjon.
5. **Skal observasjoner uten strekning vises for seg i stedet for i strekning 1 (`storage.js:483`)?** Anbefaling: ikke nå. Rapporten fra skriptet viser dem allerede for seg, og endringen ligger i en låst fil som også påvirker synkroniseringen.
6. **Er `Review.jsx:160` (`obs: confirmed`) ment å erstatte observasjonene som allerede lå på strekningen?** Anbefaling: Codex undersøker dette i en egen sak før noe endres, fordi det angår regelen om at ingenting skal slettes.
