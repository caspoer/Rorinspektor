import { OBSERVATIONS } from '../constants/observations.js'
import { getApiKey } from './storage.js'
import { formatReportObservations } from './reportContext.js'

const OBS_LISTE = OBSERVATIONS.map(o => `${o.kode} (${o.navn})`).join(', ')

export async function analyzeFrames(frames, jobInfo, onProgress) {
  const API_KEY = getApiKey()
  if (!API_KEY) throw new Error('API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel')

  const BATCH_SIZE = 5
  const results = []
  const batches = []
  for (let i = 0; i < frames.length; i += BATCH_SIZE) {
    batches.push(frames.slice(i, i + BATCH_SIZE))
  }

  for (let b = 0; b < batches.length; b++) {
    const batch = batches[b]
    if (onProgress) onProgress(b + 1, batches.length)

    const content = []
    for (const frame of batch) {
      content.push({
        type: 'image',
        source: { type: 'base64', media_type: 'image/jpeg', data: frame.base64Jpeg },
      })
      content.push({
        type: 'text',
        text: `Frame ved ${frame.timeSeconds.toFixed(1)}s / ${frame.distanceMeters}m fra start`,
      })
    }

    content.push({
      type: 'text',
      text: `Du er en ekspert på rørinspeksjon etter norsk RIN T25:2012-standard (EN 13508-2).
Rørtype: ${jobInfo.rortype}, Ø${jobInfo.dim}mm.

Analyser disse ${batch.length} kamera-frame(s) og identifiser avvik.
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
- confidence er 0-100`,
    })

    const res = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': API_KEY,
        'anthropic-version': '2023-06-01',
        'anthropic-dangerous-direct-browser-access': 'true',
      },
      body: JSON.stringify({
        model: 'claude-sonnet-4-6',
        max_tokens: 1500,
        messages: [{ role: 'user', content }],
      }),
    })

    if (!res.ok) {
      const err = await res.text()
      if (res.status === 401) {
        throw new Error('API-nøkkel ugyldig (401). Sjekk at nøkkelen i Innstillinger starter med sk-ant- og er aktiv på console.anthropic.com.')
      }
      throw new Error(`Anthropic API feil: ${res.status} ${err}`)
    }

    const data = await res.json()
    const text = data.content?.find(part => part.type === 'text')?.text
    if (typeof text !== 'string' || !text.trim()) throw new Error(`Anthropic: manglende analysesvar for batch ${b + 1}.`)
    let parsed
    try { parsed = JSON.parse(text.replace(/```json|```/g, '').trim()) }
    catch (error) { throw new Error(`Anthropic: ugyldig JSON i batch ${b + 1}; analysen ble stoppet.`, { cause: error }) }
    if (!Array.isArray(parsed)) throw new Error(`Anthropic: analysesvaret for batch ${b + 1} må være en liste.`)
    for (const obs of parsed) {
      if (!obs || typeof obs !== 'object' || Array.isArray(obs) || !Number.isInteger(obs.frameIndex) || obs.frameIndex < 0 || obs.frameIndex >= batch.length) {
        throw new Error(`Anthropic: ugyldig frameIndex i batch ${b + 1}; analysen ble stoppet.`)
      }
      const observation = OBSERVATIONS.find(item => item.kode === obs.kode && item.id === obs.type)
      if (!observation) throw new Error(`Anthropic: ukjent eller motstridende observasjonskode/type i batch ${b + 1}; analysen ble stoppet.`)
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
  }

  return results
}

export async function generateReport(job, confirmedObs) {
  const API_KEY = getApiKey()
  if (!API_KEY) throw new Error('API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel')

  const segs = job.segmenter || []
  const segInfo = segs.length > 0
    ? segs.map(s => `  ${s.navn || s.fraKum || 'Segment'}: ${s.fraKum || '?'} → ${s.tilKum || '?'}, Ø${s.dim || '?'}mm ${s.material || ''}, ${s.lengde || '?'}m`).join('\n')
    : `  Lednings-ID: ${job.ledId || '?'}, Fra: ${job.fraKum || '?'} → Til: ${job.tilKum || '?'}, Ø${job.dim || '?'}mm, ${job.lengde || '?'}m`

  const obsText = formatReportObservations(confirmedObs)

  const res = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': API_KEY,
      'anthropic-version': '2023-06-01',
      'anthropic-dangerous-direct-browser-access': 'true',
    },
    body: JSON.stringify({
      model: 'claude-sonnet-4-6',
      max_tokens: 1000,
      messages: [{
        role: 'user',
        content: `Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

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

Faglig og kortfattet. Ingen intro som "Her er rapporten".`,
      }],
    }),
  })

  const data = await res.json()
  return data.content?.find(b => b.type === 'text')?.text || 'Rapport ikke tilgjengelig.'
}
