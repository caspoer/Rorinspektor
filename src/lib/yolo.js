import { getSettings } from './storage.js'

function getServerUrl() {
  return (getSettings().yoloServerUrl || '').trim().replace(/\/$/, '')
}

const BATCH_SIZE = 10

export async function analyzeFrames(frames, jobInfo, onProgress) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger → AI-leverandør og legg inn server-URL.')

  const batches = []
  for (let i = 0; i < frames.length; i += BATCH_SIZE) batches.push(frames.slice(i, i + BATCH_SIZE))

  const results = []
  for (let b = 0; b < batches.length; b++) {
    if (onProgress) onProgress(b + 1, batches.length)

    const res = await fetch(`${url}/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        frames: batches[b].map(f => ({
          base64Jpeg: f.base64Jpeg,
          timeSeconds: f.timeSeconds,
          distanceMeters: f.distanceMeters,
        })),
        dim: jobInfo.dim,
        material: jobInfo.material || jobInfo.rortype || 'Plast',
      }),
    })

    if (!res.ok) {
      const msg = await res.text().catch(() => '')
      throw new Error(`YOLO-server svarte ${res.status}. Sjekk at serveren kjører og URL er riktig.`)
    }

    const data = await res.json()
    results.push(...(data.findings || []))
  }

  return results
}

// YOLO server has no text generation — caller falls back to Claude/Gemini
export async function generateReport() {
  return null
}
