import { getSettings } from './storage.js'
import { MATERIAL_KLASSER } from '../constants/observations.js'

function getServerUrl() {
  return (getSettings().yoloServerUrl || '').trim().replace(/\/$/, '')
}

const BATCH_SIZE = 10

function detectMaterialTransitions(materialPerFrame) {
  if (!materialPerFrame || materialPerFrame.length === 0) return []
  const bca = []
  let prev = null
  for (const f of materialPerFrame) {
    if (!f.material) { prev = null; continue }
    if (prev && prev.material !== f.material) {
      const fromLabel = MATERIAL_KLASSER.find(m => m.id === prev.material)?.label || prev.material
      const toLabel   = MATERIAL_KLASSER.find(m => m.id === f.material)?.label   || f.material
      bca.push({
        id: `OBS-BCA-${Math.round(f.frameTime * 1000)}`,
        kode: 'BCA', type: 'materialendring', navn: 'Materialendring',
        grad: 3, klokke: '12',
        merknad: `${fromLabel} → ${toLabel}`,
        avstand: f.distanceMeters, frameTime: f.frameTime,
        frameBase64: '',
        confidence: Math.round((prev.confidence + f.confidence) / 2),
        status: 'pending',
      })
    }
    prev = f
  }
  return bca
}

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
    results.push(...detectMaterialTransitions(data.materialPerFrame || []))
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
      bbox: e.bbox || null,
      position: e.position || '',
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

export async function startMaterialTraining(datasetEntries, epochs = 30) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger og legg inn server-URL.')

  const entries = datasetEntries
    .filter(e => e.image_url?.startsWith('data:image') && e.observation_type?.startsWith('mat_'))
    .map(e => ({ image_url: e.image_url, observation_type: e.observation_type }))

  if (entries.length < 4) {
    throw new Error(`For lite materialdata: ${entries.length} bilder. Trenger minst 4 (helst 20+ per material).`)
  }

  const res = await fetch(`${url}/train-material`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entries, epochs }),
  })

  if (!res.ok) {
    const msg = await res.text().catch(() => '')
    throw new Error(`Materialtrening kunne ikke startes (${res.status}): ${msg}`)
  }

  return res.json()
}

export async function getMaterialTrainingStatus() {
  const url = getServerUrl()
  if (!url) return null
  try {
    const res = await fetch(`${url}/training-status-material`)
    if (!res.ok) return null
    return res.json()
  } catch {
    return null
  }
}

export async function exportMaterialClasses() {
  const url = getServerUrl()
  if (!url) return MATERIAL_KLASSER
  try {
    const res = await fetch(`${url}/export-material-classes`)
    if (!res.ok) return MATERIAL_KLASSER
    return res.json()
  } catch {
    return MATERIAL_KLASSER
  }
}

export async function generateReport() {
  return null
}
