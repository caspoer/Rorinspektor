import { OBSERVATIONS } from '../constants/observations.js'
import { generateText } from './aiApi.js'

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
- For stikkledninger (LCA, LCB, LCD) og retningsendring (BDB): sett klokke til faktisk posisjon/retning (typisk "3", "9" eller "12")
- Returner [] hvis ingen avvik
- Maks 3 avvik per frame
- confidence er 0-100`

function parseObsResults(parsed, batch) {
  const results = []
  for (const obs of parsed) {
    const frameIdx = obs.frameIndex ?? 0
    const frame = batch[frameIdx] || batch[0]
    results.push({
      id: `OBS-${Date.now()}-${Math.random().toString(36).slice(2)}`,
      kode: obs.kode,
      type: obs.type,
      navn: obs.navn,
      grad: obs.grad || 3,
      klokke: obs.klokke || '12',
      merknad: obs.merknad || '',
      avstand: frame.distanceMeters,
      frameTime: frame.timeSeconds,
      frameBase64: frame.base64Jpeg,
      confidence: obs.confidence || 70,
      status: 'pending',
    })
  }
  return results
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function geminiRequest(parts, retries = 4) {
  let delay = 15000 // start with 15s wait on first 429
  for (let attempt = 0; ; attempt++) {
    try {
      return await generateText('gemini', parts)
    } catch (error) {
      if (error.status !== 429 || attempt >= retries) throw error
      // Rate limited — wait and retry
      await sleep(delay)
      delay = Math.min(delay * 2, 120000) // max 2 min
    }
  }
}

// Delay between batches to stay within RPM limits (free tier: 15 req/min)
const INTER_BATCH_DELAY = 4500 // ~13 req/min with 5-frame batches

export async function analyzeFrames(frames, jobInfo, onProgress, normalFrames = []) {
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
    if (normalFrames.length > 0) {
      parts.push({ type: 'text', text: `REFERANSEBILDER — normalt rør uten avvik (${normalFrames.length} stk). Bruk disse til å forstå hva normalt ser ut i dette rørsystemet:` })
      for (const b64 of normalFrames) {
        parts.push({ type: 'image', data: b64 })
      }
      parts.push({ type: 'text', text: '--- FRAMES TIL ANALYSE:' })
    }
    for (const frame of batch) {
      parts.push({ type: 'image', data: frame.base64Jpeg })
      parts.push({ type: 'text', text: `Frame ved ${frame.timeSeconds.toFixed(1)}s / ${frame.distanceMeters}m fra start` })
    }
    parts.push({ type: 'text', text: PROMPT_ANALYSE(batch.length, jobInfo.rortype || jobInfo.material, jobInfo.dim) })

    const text = await geminiRequest(parts)
    const clean = text.replace(/```json|```/g, '').trim()

    try {
      results.push(...parseObsResults(JSON.parse(clean), batch))
    } catch {
      // Skip unparseable batch
    }

    // Throttle between batches to avoid RPM limits
    if (b < batches.length - 1) await sleep(INTER_BATCH_DELAY)
  }

  return results
}

export async function generateReport(job, confirmedObs) {
  const obsText = confirmedObs
    .map(o => `- ${o.kode} (${o.navn}): grad ${o.grad}/5, kl. ${o.klokke}, ved ${o.avstand}m. ${o.merknad}`)
    .join('\n')

  const prompt = `Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Kunde: ${job.kunde}
Adresse: ${job.addr}
Lednings-ID: ${job.ledId}
Fra kum: ${job.fraKum} → Til kum: ${job.tilKum}
Rørtype: ${job.rortype} Ø${job.dim}mm, lengde ${job.lengde}m
Operatør: ${job.operatør}, Firma: ${job.firma}
Dato: ${job.dato}

Observasjoner (${confirmedObs.length} stk):
${obsText || 'Ingen avvik registrert'}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering (hva er kritisk, hva kan vente)
3. Anbefalt tiltak

Faglig og kortfattet. Ingen intro som "Her er rapporten".`

  return geminiRequest([{ type: 'text', text: prompt }])
}
