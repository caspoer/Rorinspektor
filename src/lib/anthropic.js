import { OBSERVATIONS } from '../constants/observations.js'
import { getApiKey } from './storage.js'

const OBS_LISTE = OBSERVATIONS.map(o => `${o.kode} (${o.navn})`).join(', ')

export async function analyzeFrames(frames, jobInfo, onProgress, normalFrames = []) {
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

    if (normalFrames.length > 0) {
      content.push({ type: 'text', text: `REFERANSEBILDER — normalt rør uten avvik (${normalFrames.length} stk). Bruk disse til å forstå hva normalt ser ut i dette rørsystemet:` })
      for (const b64 of normalFrames) {
        content.push({ type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data: b64 } })
      }
      content.push({ type: 'text', text: '--- FRAMES TIL ANALYSE:' })
    }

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
- frameIndex er 0-basert for dette batch (ikke tell med referansebildene)
- grad er 1-5 (1=meget liten, 5=kritisk)
- klokke er klokkestilling (12, 1-11) — angi alltid eksakt posisjon
- For stikkledninger (LCA, LCB, LCD) og retningsendring (BDB): sett klokke til faktisk posisjon/retning (typisk "3", "9" eller "12")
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
        model: 'claude-sonnet-4-5',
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
    const text = data.content?.find(b => b.type === 'text')?.text || '[]'
    const clean = text.replace(/```json|```/g, '').trim()

    try {
      const parsed = JSON.parse(clean)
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
    } catch {
      // Skip unparseable batch
    }
  }

  return results
}

export async function generateReport(job, confirmedObs) {
  const API_KEY = getApiKey()
  if (!API_KEY) throw new Error('API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel')

  const obsText = confirmedObs
    .map(o => `- ${o.kode} (${o.navn}): grad ${o.grad}/5, kl. ${o.klokke}, ved ${o.avstand}m. ${o.merknad}`)
    .join('\n')

  const res = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': API_KEY,
      'anthropic-version': '2023-06-01',
      'anthropic-dangerous-direct-browser-access': 'true',
    },
    body: JSON.stringify({
      model: 'claude-sonnet-4-5',
      max_tokens: 1000,
      messages: [{
        role: 'user',
        content: `Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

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

Faglig og kortfattet. Ingen intro som "Her er rapporten".`,
      }],
    }),
  })

  const data = await res.json()
  return data.content?.find(b => b.type === 'text')?.text || 'Rapport ikke tilgjengelig.'
}
