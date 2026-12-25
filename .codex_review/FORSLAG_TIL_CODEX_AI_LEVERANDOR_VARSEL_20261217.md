# Forslag til Codex: varselet «API-nøkkel mangler» i Nytt oppdrag

Dato: 17.12.2026. Skrevet av Claude. `src/pages/NewJob.jsx` og `src/lib/storage.js` er låst for Claude
(CLAUDE.md), så endringen er beskrevet her i stedet for å være gjort.

Linjenumre gjelder default-grenen `claude/dazzling-faraday-NQNew` (commit `e7f7bf2`).
`NewJob.jsx`, `ai.js` og `Report.jsx` er identiske på PR #16-kjeden (`claude/kind-allen-mhgaw9`).

## Bakgrunn

Brukeren sendte et skjermbilde av «Nytt oppdrag» med en video valgt og det gule varselet
«API-nøkkel mangler — gå til ⚙ Innstillinger».

## Verifiserte fakta i koden

| Sted | Hva koden gjør |
|---|---|
| `src/pages/NewJob.jsx:95` | `const hasApiKey = !!getApiKey()`: sjekker bare Anthropic-nøkkelen. |
| `src/lib/storage.js:226-229` | `getApiKey()` = `settings.apiKey` eller `import.meta.env.VITE_ANTHROPIC_API_KEY`, trimmet. |
| `src/pages/NewJob.jsx:159` | Analysen kaller `analyzeFrames` fra `src/lib/ai.js`. |
| `src/lib/ai.js:7-18` | `analyzeFrames` velger etter `settings.aiProvider`: `yolo`, `vlm`, `gemini`, ellers Claude. |
| `src/lib/ai.js:20-26` | `generateReport`: `vlm` → VLM, `gemini` → Gemini, ellers Claude. YOLO bruker altså Claude til rapportutkast. |
| `src/pages/NewJob.jsx:196` | `canStart = !!videoFile && !isRunning`. Varselet stopper ikke start. |
| `src/pages/NewJob.jsx:144-147` | `saveJob(job)` kjøres før frame-uttrekket. Analysen starter først etter at alle frames er hentet ut. |
| `src/pages/NewJob.jsx:215-219` | Varselet vises når `!hasApiKey`, med fast tekst uavhengig av leverandør. |
| `src/pages/Analyze.jsx:38-44, 133-137` | Analyze-siden sjekker allerede per leverandør og viser riktig melding. |
| `src/pages/Report.jsx:272-279` | Feil fra `generateReport` fanges og vises, og operatøren kan skrive vurderingen manuelt. |

Feilmeldingene leverandørmodulene kaster når de mangler oppsett:
`anthropic.js:8`, `gemini.js:108`, `yolo.js:67`, `vlm.js:17`.

## Problem

`NewJob.jsx` og `ai.js` vurderer forskjellige ting:

1. **YOLO eller VLM med server-URL, uten Anthropic-nøkkel:** varselet sier at nøkkelen mangler, men
   analysen trenger den ikke. Varselet er feil for analysen.
2. **Gemini med bare Anthropic-nøkkel:** ingen varsel. Oppdraget lagres, alle frames hentes ut, og så
   feiler analysen med «Gemini API-nøkkel mangler».
3. **Ingen gyldig konfigurasjon:** start er likevel mulig, med samme forløp som i punkt 2. Det
   etterlater et lagret oppdrag uten funn.
4. `Analyze.jsx:39` sjekker `settings.geminiApiKey` utrimmet, mens `getGeminiKey()` trimmer. En nøkkel
   som bare er mellomrom vises derfor som gyldig der.

Hvilken leverandør som var valgt på skjermbildet, og om bildet var fra lokal kjøring eller en
Vercel-forhåndsvisning, er ikke kjent. Varselet vises i alle tilfeller når `getApiKey()` er tom.

## Forslag

### 1. Ny felles hjelpefunksjon: `src/lib/aiProviderStatus.js` (ny fil, ikke låst)

Funksjonen er ren og importerer ikke `storage.js`, slik at den kan testes med `node --test` på samme
måte som `modelRegistry.test.mjs`. Valget av leverandør speiler `ai.js`.

```js
// Ren funksjon uten import av storage.js, slik at den kan testes med node --test.
// Speiler valgene i src/lib/ai.js: ukjent eller tom aiProvider behandles som 'claude'.
const KNOWN_PROVIDERS = Object.freeze(['claude', 'gemini', 'yolo', 'vlm'])

function filled(value) {
  return typeof value === 'string' && value.trim() !== ''
}

export function resolveProvider(settings) {
  const p = settings?.aiProvider
  return KNOWN_PROVIDERS.includes(p) ? p : 'claude'
}

// anthropicKey: verdien fra getApiKey() i storage.js (innstilling eller VITE_-variabel).
export function aiProviderStatus(settings, anthropicKey) {
  const provider = resolveProvider(settings)
  const hasAnthropic = filled(anthropicKey)
  const hasGemini = filled(settings?.geminiApiKey)

  if (provider === 'gemini') {
    return {
      provider,
      analysis: { ready: hasGemini, message: 'Gemini API-nøkkel mangler.' },
      report: { ready: hasGemini, message: 'Gemini API-nøkkel mangler.' },
    }
  }
  if (provider === 'yolo') {
    return {
      provider,
      analysis: { ready: filled(settings?.yoloServerUrl), message: 'YOLO server-URL mangler.' },
      // ai.js: YOLO lager ikke tekst, generateReport faller tilbake til Claude.
      report: { ready: hasAnthropic, message: 'Rapportutkast ved YOLO bruker Claude: Anthropic API-nøkkel mangler.' },
    }
  }
  if (provider === 'vlm') {
    const hasVlm = filled(settings?.vlmServerUrl)
    return {
      provider,
      analysis: { ready: hasVlm, message: 'VLM server-URL mangler.' },
      report: { ready: hasVlm, message: 'VLM server-URL mangler.' },
    }
  }
  return {
    provider,
    analysis: { ready: hasAnthropic, message: 'Anthropic API-nøkkel mangler.' },
    report: { ready: hasAnthropic, message: 'Anthropic API-nøkkel mangler.' },
  }
}
```

Trimmingen tilsvarer `getApiKey()`, `getGeminiKey()` og `getServerUrl()` i `yolo.js` og `vlm.js`.
Funksjonen sier altså aldri «klar» når modulen selv ville kastet «mangler».

### 2. Endring i `src/pages/NewJob.jsx` (låst for Claude)

```diff
 import { saveJob, getSettings, getFrameInterval, getApiKey } from '../lib/storage.js'
+import { aiProviderStatus } from '../lib/aiProviderStatus.js'
@@ linje 95
-  const hasApiKey = !!getApiKey()
+  const aiStatus = aiProviderStatus(settings, getApiKey())
@@ linje 196 (se beslutning 1)
-  const canStart = !!videoFile && !isRunning
+  const canStart = !!videoFile && !isRunning && aiStatus.analysis.ready
@@ linje 215-219
-          {!hasApiKey && (
+          {!aiStatus.analysis.ready && (
             <div style={{ background: T.warningLight, border: '1px solid #FCD34D', borderRadius: 8, padding: '10px 14px', marginBottom: 12, fontSize: 12, color: T.warning, display: 'flex', gap: 8, alignItems: 'center' }}>
-              ⚠️ <span>API-nøkkel mangler — gå til <strong>⚙ Innstillinger</strong></span>
+              ⚠️ <span>{aiStatus.analysis.message} Gå til <strong>⚙ Innstillinger</strong>.</span>
             </div>
           )}
+          {aiStatus.analysis.ready && !aiStatus.report.ready && (
+            <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 12 }}>
+              ℹ️ {aiStatus.report.message} Analysen kan kjøres, men rapportutkastet må skrives manuelt.
+            </div>
+          )}
```

`settings` er allerede definert på linje 58. Det andre feltet bruker `T.textMuted`, som finnes i
temaet (brukt i samme fil).

### 3. Endring i `src/pages/Analyze.jsx` (ikke låst, men appkode)

Alle tre stedene må endres sammen: importen, deklarasjonen på linje 38-44, og både betingelsen
(linje 133) og teksten (linje 136) i varselet. Hvis bare deklarasjonen byttes, feiler rendringen med
`ReferenceError: hasApiKey is not defined` (Copilot-funn på PR #22, `discussion_r4967314934`).
Diffen er laget mot `src/pages/Analyze.jsx` på commit `d09223e`:

```diff
@@ -6,6 +6,7 @@ import { getJob } from '../lib/storage.js'
 import { extractFrames } from '../lib/frameExtractor.js'
 import { analyzeFrames } from '../lib/ai.js'
 import { getFrameInterval, getApiKey, getSettings } from '../lib/storage.js'
+import { aiProviderStatus } from '../lib/aiProviderStatus.js'
 import { T } from '../theme.js'

 export default function Analyze() {
@@ -35,13 +36,7 @@ export default function Analyze() {
   if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

   const settings = getSettings()
-  const hasApiKey = settings.aiProvider === 'gemini'
-    ? !!settings.geminiApiKey
-    : settings.aiProvider === 'yolo'
-    ? !!settings.yoloServerUrl
-    : settings.aiProvider === 'vlm'
-    ? !!settings.vlmServerUrl
-    : !!getApiKey()
+  const aiStatus = aiProviderStatus(settings, getApiKey())

   const handleFile = (file) => {
     if (!file) return
@@ -130,10 +125,10 @@ export default function Analyze() {
           </div>
         </div>

-        {!hasApiKey && (
+        {!aiStatus.analysis.ready && (
           <div style={{ background: T.warningLight, border: `1px solid #FCD34D`, borderRadius: 10, padding: '12px 16px', marginBottom: 20, fontSize: 13, color: T.warning, display: 'flex', gap: 8, alignItems: 'center' }}>
             <span style={{ fontSize: 18 }}>⚠️</span>
-            <span>{settings.aiProvider === 'yolo' ? 'YOLO server-URL mangler.' : settings.aiProvider === 'vlm' ? 'VLM server-URL mangler.' : 'API-nøkkel mangler.'} Trykk <strong>⚙ Innstillinger</strong> i menyen.</span>
+            <span>{aiStatus.analysis.message} Trykk <strong>⚙ Innstillinger</strong> i menyen.</span>
           </div>
         )}
```

Da kan de to sidene ikke gli fra hverandre igjen, og punkt 4 under «Problem» er løst. Teksten blir
leverandørspesifikk også for Claude og Gemini («Anthropic API-nøkkel mangler.» og «Gemini API-nøkkel
mangler.»). I dag står det bare «API-nøkkel mangler.». En nøkkel som bare består av mellomrom regnes
nå som manglende, slik som i `getApiKey()`.

Kontrollert i en midlertidig worktree: diffen og `aiProviderStatus.js` fra punkt 1 er lagt inn,
`grep hasApiKey` gir ingen treff, og `vite build` går gjennom. Siden er ikke åpnet i en nettleser.

### 4. Test: `src/lib/aiProviderStatus.test.mjs` og npm-skript

```js
import test from 'node:test'
import assert from 'node:assert/strict'
import { aiProviderStatus, resolveProvider } from './aiProviderStatus.js'

const FAKE = 'test-verdi'

test('tom eller ukjent leverandør behandles som claude, som i ai.js', () => {
  assert.equal(resolveProvider({}), 'claude')
  assert.equal(resolveProvider(undefined), 'claude')
  assert.equal(resolveProvider({ aiProvider: 'ukjent' }), 'claude')
})

test('claude: krever Anthropic-nøkkel, blanke tegn teller ikke', () => {
  assert.equal(aiProviderStatus({}, '').analysis.ready, false)
  assert.equal(aiProviderStatus({}, '   ').analysis.ready, false)
  assert.equal(aiProviderStatus({ aiProvider: 'claude' }, FAKE).analysis.ready, true)
})

test('yolo med URL og uten Anthropic-nøkkel: analyse klar, rapportutkast ikke', () => {
  const s = aiProviderStatus({ aiProvider: 'yolo', yoloServerUrl: 'http://127.0.0.1:8000' }, '')
  assert.equal(s.analysis.ready, true)
  assert.equal(s.report.ready, false)
  assert.match(s.report.message, /Anthropic/)
})

test('yolo uten URL: analyse ikke klar selv med Anthropic-nøkkel', () => {
  const s = aiProviderStatus({ aiProvider: 'yolo', yoloServerUrl: ' ' }, FAKE)
  assert.equal(s.analysis.ready, false)
  assert.match(s.analysis.message, /YOLO server-URL/)
})

test('vlm: krever bare VLM-URL', () => {
  assert.equal(aiProviderStatus({ aiProvider: 'vlm', vlmServerUrl: 'http://127.0.0.1:8001' }, '').analysis.ready, true)
  assert.equal(aiProviderStatus({ aiProvider: 'vlm' }, FAKE).analysis.ready, false)
})

test('gemini: Anthropic-nøkkel alene er ikke nok', () => {
  const s = aiProviderStatus({ aiProvider: 'gemini' }, FAKE)
  assert.equal(s.analysis.ready, false)
  assert.match(s.analysis.message, /Gemini/)
  assert.equal(aiProviderStatus({ aiProvider: 'gemini', geminiApiKey: FAKE }, '').analysis.ready, true)
})
```

I `package.json`: `"test:ai-provider-status": "node --test src/lib/aiProviderStatus.test.mjs"`.

`FAKE` er en tydelig falsk verdi. Testene skal aldri bruke ekte nøkler.

## Sikkerhetsmerknad: ikke «rett» varselet med `VITE_ANTHROPIC_API_KEY`

`getApiKey()` (`storage.js:227`) faller tilbake til `import.meta.env.VITE_ANTHROPIC_API_KEY`. Vite
bygger alle `VITE_`-variabler inn i JS-bundlen. Settes den i Vercel eller i en lokal `.env` før
`npm run build`, kan alle som åpner siden eller forhåndsvisningen lese nøkkelen. `ANDROID_BYGG.md:55-64`
advarer allerede om dette for Android-bygget.

- Ikke sett `VITE_ANTHROPIC_API_KEY` i Vercel-prosjektets miljøvariabler.
- Legg nøkkelen under ⚙ Innstillinger. Den lagres da i nettleserens localStorage på den enheten.
- `.env.example` har en plassholderverdi for variabelen, ikke en nøkkel i Anthropic-format. Det er
  kontrollert uten å skrive ut verdien.
- Fjerning av `VITE_`-fallbacken i `storage.js` er en egen beslutning (se under).

## Beslutninger som trenger brukeren

1. **Skal «Start analyse» sperres når analysen ikke er klar (`canStart`)?**
   Anbefaling: ja. I dag lagres oppdraget (`NewJob.jsx:144`) og alle frames hentes ut før analysen
   feiler. Med sperren forklarer varselet hvorfor knappen ikke kan trykkes.
2. **Skal NewJob vise informasjonslinjen om rapportutkast ved YOLO uten Anthropic-nøkkel?**
   Anbefaling: ja, som informasjon, ikke som sperre. `Report.jsx` håndterer allerede feilen og lar
   operatøren skrive manuelt.
3. **Skal `VITE_ANTHROPIC_API_KEY`-fallbacken i `storage.js:227` fjernes?**
   Anbefaling: ja, når Android-bygget ikke lenger trenger snarveien (`ANDROID_BYGG.md:64`). Til da:
   ikke sett variabelen i Vercel.

## Hva som er kontrollert, og hva som ikke er det

- Kontrollert: linjene og oppførselen over er lest i koden på `e7f7bf2`.
- Kontrollert: hjelpefunksjonen og de 6 testene over er kjørt i en midlertidig katalog utenfor repoet med
  Node v22.23.5 (`node --test`): 6 bestått, 0 feilet. Filene er ikke lagt i `src/`.
- Ikke kontrollert: `NewJob.jsx`- og `Analyze.jsx`-endringene er ikke kjørt, linted eller bygget.
  Codex bør kjøre `npm run test:ai-provider-status`, `npm run lint` og `npm run build`, og prøve siden
  manuelt med hver av de fire leverandørene, med og uten nøkkel eller URL.
- Ikke kontrollert: hvilken leverandør som var valgt på brukerens skjermbilde.
