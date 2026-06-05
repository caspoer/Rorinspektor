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
      throw new Error(`YOLO-server svarte ${res.status}. Sjekk at serveren kjører og URL er riktig.`)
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

// Decode a video on the server (OpenCV/ffmpeg) — handles proprietary DVR
// MJPEG-AVI that browsers cannot decode. Returns frames as standard JPEGs.
export async function extractFramesViaServer(file, intervalSeconds, hastighet, onProgress) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger og legg inn server-URL.')

  if (onProgress) onProgress(0, 1) // indeterminate — server does the work in one pass

  const form = new FormData()
  form.append('file', file)
  form.append('interval_seconds', String(intervalSeconds))
  form.append('hastighet', String(hastighet))

  const res = await fetch(`${url}/extract-frames`, { method: 'POST', body: form })
  if (!res.ok) {
    throw new Error(`Server kunne ikke trekke ut frames (${res.status}). Sjekk at serveren kjører.`)
  }
  const data = await res.json()
  if (data.error) throw new Error(data.error)

  if (onProgress) onProgress(1, 1)
  return data.frames || []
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
