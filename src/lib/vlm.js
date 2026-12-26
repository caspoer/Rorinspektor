import { getSettings } from './storage.js'

// Lokal, selvtrent Qwen2.5-VL-modell (vlm_server/) — Task A (avviksgjenkjenning)
// og Task B (rapportskriving) i én modell med to LoRA-adaptere. Samme
// finding-format som Claude/Gemini/YOLO, så Review.jsx/Report.jsx trenger
// ingen endring.

function getServerUrl() {
  return (getSettings().vlmServerUrl || '').trim().replace(/\/$/, '')
}

// Modellen kjører ett bilde av gangen på serveren (~15-20s/bilde på en
// lokal GPU) — send ett og ett med fremdrift mellom hvert i stedet for én
// stor forespørsel, ellers henger UI-et lenge uten tilbakemelding.
export async function analyzeFrames(frames, jobInfo, onProgress) {
  const url = getServerUrl()
  if (!url) throw new Error('VLM server-URL mangler. Gå til Innstillinger → AI-leverandør og legg inn server-URL.')

  const results = []
  for (let i = 0; i < frames.length; i++) {
    if (onProgress) onProgress(i + 1, frames.length)

    const dim = typeof jobInfo.dim === 'number' && Number.isFinite(jobInfo.dim)
      ? String(jobInfo.dim)
      : jobInfo.dim

    const res = await fetch(`${url}/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        frames: [{
          base64Jpeg: frames[i].base64Jpeg,
          timeSeconds: frames[i].timeSeconds,
          distanceMeters: frames[i].distanceMeters,
        }],
        dim,
        material: jobInfo.material || jobInfo.rortype || 'Plast',
      }),
    })

    if (!res.ok) {
      throw new Error(`VLM-server svarte ${res.status}. Sjekk at serveren kjører og URL er riktig.`)
    }

    const data = await res.json()
    results.push(...(data.findings || []))
  }

  return results
}

export async function generateReport(job, confirmedObs) {
  const url = getServerUrl()
  if (!url) throw new Error('VLM server-URL mangler. Gå til Innstillinger → AI-leverandør og legg inn server-URL.')

  const res = await fetch(`${url}/generate-report`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      job,
      confirmedObs: confirmedObs.map(o => ({
        kode: o.kode, grad: o.grad, klokke: o.klokke, merknad: o.merknad, avstand: o.avstand,
      })),
    }),
  })

  if (!res.ok) {
    const msg = await res.text().catch(() => '')
    throw new Error(`VLM-server kunne ikke generere rapport (${res.status}): ${msg}`)
  }

  const data = await res.json()
  return data.report || 'Rapport ikke tilgjengelig.'
}
