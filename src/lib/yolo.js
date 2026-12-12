import { getSettings } from './storage.js'

function getServerUrl() {
  return (getSettings().yoloServerUrl || '').trim().replace(/\/$/, '')
}

const BATCH_SIZE = 10

export async function analyzeFrames(frames, jobInfo, onProgress) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger → AI-leverandør og legg inn server-URL.')
  if (!globalThis.crypto?.randomUUID) throw new Error('Sikker analyse-ID er ikke tilgjengelig i denne nettleseren.')
  const analysisId = `analysis-${globalThis.crypto.randomUUID()}`

  const batches = []
  for (let i = 0; i < frames.length; i += BATCH_SIZE) batches.push(frames.slice(i, i + BATCH_SIZE))

  const results = []
  for (let b = 0; b < batches.length; b++) {
    if (onProgress) onProgress(b + 1, batches.length)

    const res = await fetch(`${url}/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        analysisId,
        frames: batches[b].map((f, index) => ({
          frameId: `${analysisId}:${b * BATCH_SIZE + index}`,
          base64Jpeg: f.base64Jpeg,
          timeSeconds: f.timeSeconds,
          distanceMeters: f.distanceMeters,
        })),
        dim: jobInfo.dim,
        material: jobInfo.material || jobInfo.rortype || 'Plast',
      }),
    })

    if (!res.ok) {
      // Serveren svarte, så den kjører. Vis grunnen den oppgir (f.eks. «Bilde 3 kunne ikke dekodes»).
      const detail = await res.json().then(d => (typeof d?.detail === 'string' ? d.detail : '')).catch(() => '')
      throw new Error(detail
        ? `YOLO-serveren avviste analysen (${res.status}): ${detail}`
        : `YOLO-server svarte ${res.status}. Sjekk at serveren kjører og URL er riktig.`)
    }

    const data = await res.json()
    results.push(...(data.findings || []))
  }

  return results
}

export async function startTraining(datasetEntries, epochs = 50) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger og legg inn server-URL.')

  const entries = datasetEntries
    .filter(e => e.image_url && e.image_url.startsWith('data:image') && e.observation_type)
    .map(e => ({
      image_url: e.image_url,
      observation_type: e.observation_type,
      kode: e.kode,
      severity: e.severity,
    }))

  if (entries.length < 4) {
    throw new Error(`For lite data: ${entries.length} prøver. Trenger minst 4 (helst 50+).`)
  }

  const res = await fetch(`${url}/train`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entries, epochs }),
  })

  if (!res.ok) {
    const msg = await res.text().catch(() => '')
    throw new Error(`Trening kunne ikke startes (${res.status}): ${msg}`)
  }

  return res.json()
}

export async function getTrainingStatus() {
  const url = getServerUrl()
  if (!url) return null
  try {
    const res = await fetch(`${url}/training-status`)
    if (!res.ok) return null
    return res.json()
  } catch {
    return null
  }
}

export async function generateReport() {
  return null
}
