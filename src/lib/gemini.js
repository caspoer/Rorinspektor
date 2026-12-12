import { OBSERVATIONS } from '../constants/observations.js'
import { getSettings } from './storage.js'
import { formatReportObservations } from './reportContext.js'

const OBS_LISTE = OBSERVATIONS.map(o => `${o.kode} (${o.navn})`).join(', ')

const PROMPT_ANALYSE = (batchLen, rortype, dim) => `Du er en ekspert på rørinspeksjon etter norsk RIN T25:2012-standard (EN 13508-2).
Rørtype: ${rortype}, Ø${dim}mm.

Analyser disse ${batchLen} kamera-frame(s) og identifiser avvik.
Bruk KUN disse WRc/EN 13508-2 kodene: ${OBS_LISTE}.

Svar KUN med gyldig JSON-array, ingen annen tekst:
[
  {
    "frameIndex": 0,
    "kode": "CRL",
    "type": "sprekk_lang",
    "navn": "Sprekk (langsgående)",
    "grad": 3,
    "klokke": "6",
    "merknad": "Kortfattet beskrivelse på norsk",
    "confidence": 85
  }
]

Regler:
- frameIndex er 0-basert for dette batch
- grad er 1-5 (1=meget liten, 5=kritisk)
- klokke er klokkestilling (12, 1-11) — angi alltid eksakt posisjon
- For stikkledninger (LCA, LCB, LCD): sett klokke til faktisk tilkoblingsposisjon (typisk "3", "9" eller "12")
- Returner [] hvis ingen avvik
- Maks 3 avvik per frame
- confidence er 0-100`

function parseObsResults(parsed, batch, batchNumber) {
  if (!Array.isArray(parsed)) throw new Error(`Gemini: analysesvaret for batch ${batchNumber} må være en liste.`)
  const results = []
  for (const obs of parsed) {
    if (!obs || typeof obs !== 'object' || Array.isArray(obs) || !Number.isInteger(obs.frameIndex) || obs.frameIndex < 0 || obs.frameIndex >= batch.length) {
      throw new Error(`Gemini: ugyldig frameIndex i batch ${batchNumber}; analysen ble stoppet.`)
    }
    const observation = OBSERVATIONS.find(item => item.kode === obs.kode && item.id === obs.type)
    if (!observation) throw new Error(`Gemini: ukjent eller motstridende observasjonskode/type i batch ${batchNumber}; analysen ble stoppet.`)
    const frame = batch[obs.frameIndex]
    results.push({
      id: `OBS-${Date.now()}-${Math.random().toString(36).slice(2)}`,
      kode: observation.kode,
      type: observation.id,
      navn: observation.navn,
      grad: null,
      gradeSource: 'not_assessed',
      suggestedGrad: obs.grad ?? null,
      klokke: obs.klokke ?? null,
      merknad: obs.merknad || '',
      avstand: frame.distanceMeters,
      frameTime: frame.timeSeconds,
      frameBase64: frame.base64Jpeg,
      confidence: obs.confidence ?? null,
      status: 'pending',
    })
  }
  return results
}

function getGeminiKey() {
  return (getSettings().geminiApiKey || '').trim()
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function geminiRequest(key, body, retries = 4) {
  let delay = 15000 // start with 15s wait on first 429
  for (let attempt = 0; attempt <= retries; attempt++) {
    const res = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key=${key}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }
    )

    if (res.ok) return res.json()

    if (res.status === 429 && attempt < retries) {
      // Rate limited — wait and retry
      await sleep(delay)
      delay = Math.min(delay * 2, 120000) // max 2 min
      continue
    }

    if (res.status === 429) {
      throw new Error(
        'Gemini daglig kvote brukt opp (429). ' +
        'Alternativer: (1) Bytt til Claude i Innstillinger, ' +
        '(2) Vent til kvoten nullstilles (midnatt Pacific), ' +
        '(3) Oppgrader til betalt Gemini-plan på aistudio.google.com.'
      )
    }
    if (res.status === 400) throw new Error('Gemini API feil (400). Sjekk at API-nøkkelen er gyldig og at Gemini API er aktivert.')
    if (res.status === 401 || res.status === 403) throw new Error('Gemini API-nøkkel ugyldig. Sjekk nøkkelen i Innstillinger.')
    throw new Error(`Gemini API feil: ${res.status}`)
  }
}

// Delay between batches to stay within RPM limits (free tier: 15 req/min)
const INTER_BATCH_DELAY = 4500 // ~13 req/min with 5-frame batches

export async function analyzeFrames(frames, jobInfo, onProgress) {
  const key = getGeminiKey()
  if (!key) throw new Error('Gemini API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Google Gemini API-nøkkel')

  const BATCH_SIZE = 5
  const results = []
  const batches = []
  for (let i = 0; i < frames.length; i += BATCH_SIZE) {
    batches.push(frames.slice(i, i + BATCH_SIZE))
  }

  for (let b = 0; b < batches.length; b++) {
    const batch = batches[b]
    if (onProgress) onProgress(b + 1, batches.length)

    const parts = []
    for (const frame of batch) {
      parts.push({ inlineData: { mimeType: 'image/jpeg', data: frame.base64Jpeg } })
      parts.push({ text: `Frame ved ${frame.timeSeconds.toFixed(1)}s / ${frame.distanceMeters}m fra start` })
    }
    parts.push({ text: PROMPT_ANALYSE(batch.length, jobInfo.rortype || jobInfo.material, jobInfo.dim) })

    const data = await geminiRequest(key, { contents: [{ parts }] })
    const text = data.candidates?.[0]?.content?.parts?.[0]?.text
    if (typeof text !== 'string' || !text.trim()) throw new Error(`Gemini: manglende analysesvar for batch ${b + 1}.`)
    let parsed
    try { parsed = JSON.parse(text.replace(/```json|```/g, '').trim()) }
    catch (error) { throw new Error(`Gemini: ugyldig JSON i batch ${b + 1}; analysen ble stoppet.`, { cause: error }) }
    results.push(...parseObsResults(parsed, batch, b + 1))

    // Throttle between batches to avoid RPM limits
    if (b < batches.length - 1) await sleep(INTER_BATCH_DELAY)
  }

  return results
}

export async function generateReport(job, confirmedObs) {
  const key = getGeminiKey()
  if (!key) throw new Error('Gemini API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Google Gemini API-nøkkel')

  const segs = job.segmenter || []
  const segInfo = segs.length > 0
    ? segs.map(s => `  ${s.navn || s.fraKum || 'Segment'}: ${s.fraKum || '?'} → ${s.tilKum || '?'}, Ø${s.dim || '?'}mm ${s.material || ''}, ${s.lengde || '?'}m`).join('\n')
    : `  Lednings-ID: ${job.ledId || '?'}, Fra: ${job.fraKum || '?'} → Til: ${job.tilKum || '?'}, Ø${job.dim || '?'}mm, ${job.lengde || '?'}m`

  const obsText = formatReportObservations(confirmedObs)

  const prompt = `Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Oppdrag:
Kunde: ${job.kunde || '—'}
Adresse: ${job.addr || '—'}
Operatør: ${job.operatør || '—'}, Firma: ${job.firma || '—'}
Dato: ${job.dato || '—'}

Segmenter:
${segInfo}

Observasjoner (${confirmedObs.length} stk):
${obsText || 'Ingen avvik registrert'}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering (hva er kritisk, hva kan vente)
3. Anbefalt tiltak

Faglig og kortfattet. Ingen intro som "Her er rapporten".`

  const data = await geminiRequest(key, { contents: [{ parts: [{ text: prompt }] }] })
  return data.candidates?.[0]?.content?.parts?.[0]?.text || 'Rapport ikke tilgjengelig.'
}
