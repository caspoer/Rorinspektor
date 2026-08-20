import { getSettings } from './storage.js'
import { MATERIAL_KLASSER } from '../constants/observations.js'

function getServerUrl() {
  return (getSettings().yoloServerUrl || '').trim().replace(/\/$/, '')
}

const BATCH_SIZE = 10
const FP_TRAINING_CLASSES = ['stikkledning', 'retningsendring']
const MINIMUM_BOXES_PER_CLASS = 20
const MAXIMUM_CLASS_RATIO = 3

async function toDataImageUrl(imageUrl) {
  if (imageUrl?.startsWith('data:image')) return imageUrl
  const response = await fetch(imageUrl, { credentials: 'include' })
  if (!response.ok) throw new Error(`Kunne ikke hente datasettbilde (${response.status}).`)
  const blob = await response.blob()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(reader.error || new Error('Kunne ikke lese datasettbildet.'))
    reader.readAsDataURL(blob)
  })
}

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

export async function startTraining(datasetEntries, epochs = 50, datasetVersion = null) {
  const url = getServerUrl()
  if (!url) throw new Error('YOLO server-URL mangler. Gå til Innstillinger og legg inn server-URL.')
  if (datasetVersion?.status !== 'frozen' || !datasetVersion.id || !datasetVersion.sourceFingerprint) {
    throw new Error('Trening krever en kontrollert, fryst og sporbar datasettversjon.')
  }
  const splitSeed = Number(datasetVersion.splitSeed)
  const trainingSeed = Number(datasetVersion.trainingSeed)
  if (!Number.isSafeInteger(splitSeed)) throw new Error('Den fryste datasettversjonen mangler gyldig split-seed.')
  if (!Number.isSafeInteger(trainingSeed)) throw new Error('Den fryste datasettversjonen mangler gyldig treningsseed.')
  if (datasetVersion.taxonomyVersion !== 'fp-tk-re-v1') {
    throw new Error(`Treningsserveren støtter ikke taksonomien ${datasetVersion.taxonomyVersion || '(mangler)'}.`)
  }

  const fpEntries = datasetEntries.filter(e => FP_TRAINING_CLASSES.includes(e.observation_type))
  const invalidPositives = fpEntries.filter(e =>
    !e.verified || !e.bbox || !(e.group_id || e.inspection_group || e.source_file)
  )
  if (invalidPositives.length > 0) {
    throw new Error(
      `${invalidPositives.length} TK/RE-oppføringer mangler verifisering, eksplisitt boks eller inspeksjonsgruppe. ` +
      'Rett disse før trening; serveren lager ikke reservebokser.'
    )
  }

  const classCounts = Object.fromEntries(FP_TRAINING_CLASSES.map(className => [
    className,
    fpEntries.filter(entry => entry.observation_type === className).length,
  ]))
  const tooSmall = Object.entries(classCounts).filter(([, count]) => count < MINIMUM_BOXES_PER_CLASS)
  if (tooSmall.length > 0) {
    const details = tooSmall.map(([name, count]) => `${name}: ${count}/${MINIMUM_BOXES_PER_CLASS}`).join(', ')
    throw new Error(`Datasettet er ikke treningsklart. For få verifiserte bokser — ${details}.`)
  }
  const ratio = Math.max(...Object.values(classCounts)) / Math.min(...Object.values(classCounts))
  if (ratio > MAXIMUM_CLASS_RATIO) {
    throw new Error(`TK/RE-balansen er ${ratio.toFixed(2)}:1; maksimum er ${MAXIMUM_CLASS_RATIO}:1.`)
  }

  const selectedEntries = datasetEntries
    .filter(e => {
      if (!e.image_url || !e.verified) return false
      if (FP_TRAINING_CLASSES.includes(e.observation_type)) return Boolean(e.bbox)
      return e.observation_type === 'normal' && e.negative_confirmed === true
    })
  const entries = await Promise.all(selectedEntries.map(async e => ({
      image_url: await toDataImageUrl(e.image_url),
      observation_type: e.observation_type,
      kode: e.kode,
      severity: e.severity,
      bbox: e.bbox || null,
      position: e.position || '',
      source_file: e.source_file || '',
      group_id: e.group_id || '',
      inspection_group: e.inspection_group || '',
      verified: e.verified === true,
      negative_confirmed: e.negative_confirmed === true,
    })))

  const res = await fetch(`${url}/train`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      entries,
      epochs,
      seed: trainingSeed,
      split_seed: splitSeed,
      minimum_class_boxes: MINIMUM_BOXES_PER_CLASS,
      maximum_class_ratio: MAXIMUM_CLASS_RATIO,
      minimum_confirmed_negatives: 20,
      dataset_version_id: datasetVersion.id,
      dataset_fingerprint: datasetVersion.sourceFingerprint,
      dataset_status: datasetVersion.status,
      taxonomy_version: datasetVersion.taxonomyVersion,
      split_manifest: datasetVersion.splitManifest,
    }),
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
