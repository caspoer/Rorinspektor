const JOBS_KEY = 'ri_jobs'
const DATASET_KEY = 'ri_dataset'
const SETTINGS_KEY = 'ri_settings'
import { loadReviewImage } from './findingsStore.js'

export function getSettings() {
  try {
    return JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}')
  } catch {
    return {}
  }
}

export function saveSettings(settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings))
}

export function getApiKey() {
  const key = getSettings().apiKey || import.meta.env.VITE_ANTHROPIC_API_KEY || ''
  return key.trim()
}

export function getGeminiKey() {
  return (getSettings().geminiApiKey || '').trim()
}

export function getFrameInterval() {
  return parseInt(getSettings().frameInterval) || 3
}

// Migrate a legacy job (no segmenter) to new oppdrag format
function migrateJob(job) {
  if (job.segmenter) return job
  const seg = {
    id: `SEG-${job.id}`,
    navn: job.fraKum ? `${job.fraKum} → ${job.tilKum || '?'}` : 'Segment 1',
    fraKum: job.fraKum || '',
    tilKum: job.tilKum || '',
    retning: job.retning || 'FRA',
    ledId: job.ledId || '',
    dim: job.dim || '150',
    rortype: job.rortype || 'PVC',
    material: job.rortype || 'PVC',
    avrenning: '',
    rorBruk: '',
    forarbeid: '',
    kameratype: '',
    lengde: job.lengde || 0,
    hastighet: job.hastighet || 0.1,
    standard: 'T25:2012 og 234:2018',
    obs: job.obs || [],
  }
  return {
    id: job.id,
    oppdragNr: job.ledId || '',
    addr: job.addr || '',
    kunde: job.kunde || '',
    kontakt: '',
    firma: job.firma || '',
    operatør: job.operatør || '',
    epost: '',
    telefon: '',
    merking: '',
    tilStede: '',
    vaarRef: '',
    beskrivelse: '',
    dato: job.dato || new Date().toISOString().split('T')[0],
    status: job.status === 'ferdig' ? 'fullfort' : 'aktiv',
    createdAt: job.createdAt || new Date().toISOString(),
    segmenter: [seg],
  }
}

export function getJobs() {
  try {
    const raw = JSON.parse(localStorage.getItem(JOBS_KEY) || '[]')
    return raw.map(migrateJob)
  } catch {
    return []
  }
}

export function getJob(id) {
  return getJobs().find(j => j.id === id) || null
}

export function saveJob(job) {
  const raw = (() => {
    try { return JSON.parse(localStorage.getItem(JOBS_KEY) || '[]') } catch { return [] }
  })()
  const idx = raw.findIndex(j => j.id === job.id)
  const toSave = { ...job, videoBlob: undefined }
  if (idx >= 0) {
    raw[idx] = toSave
  } else {
    raw.unshift(toSave)
  }
  localStorage.setItem(JOBS_KEY, JSON.stringify(raw))
}

export function deleteJob(id) {
  const raw = (() => {
    try { return JSON.parse(localStorage.getItem(JOBS_KEY) || '[]') } catch { return [] }
  })()
  localStorage.setItem(JOBS_KEY, JSON.stringify(raw.filter(j => j.id !== id)))
}

export function saveSegment(jobId, segment) {
  const job = getJob(jobId)
  if (!job) return
  const segs = job.segmenter || []
  const idx = segs.findIndex(s => s.id === segment.id)
  if (idx >= 0) {
    segs[idx] = segment
  } else {
    segs.push(segment)
  }
  saveJob({ ...job, segmenter: segs })
}

export function deleteSegment(jobId, segId) {
  const job = getJob(jobId)
  if (!job) return
  saveJob({ ...job, segmenter: (job.segmenter || []).filter(s => s.id !== segId) })
}

export function getDataset() {
  try {
    return JSON.parse(localStorage.getItem(DATASET_KEY) || '[]')
  } catch {
    return []
  }
}

export function saveToDataset(obs) {
  const dataset = getDataset()
  dataset.unshift({ ...obs, id: obs.id || `DS-${Date.now()}-${Math.random().toString(36).slice(2)}` })
  localStorage.setItem(DATASET_KEY, JSON.stringify(dataset))
}

export function saveManyToDataset(obsList) {
  if (!obsList.length) return { added: 0, droppedImages: 0 }
  const dataset = getDataset()
  const stamped = obsList.map(o => ({
    ...o,
    id: o.id || `DS-${Date.now()}-${Math.random().toString(36).slice(2)}`,
  }))
  const next = [...stamped.reverse(), ...dataset]
  try {
    localStorage.setItem(DATASET_KEY, JSON.stringify(next))
    return { added: stamped.length, droppedImages: 0 }
  } catch {
    const slim = next.map(o => ({ ...o, image_url: '' }))
    try {
      localStorage.setItem(DATASET_KEY, JSON.stringify(slim))
      return { added: stamped.length, droppedImages: stamped.length }
    } catch {
      return { added: 0, droppedImages: 0 }
    }
  }
}

export function deleteFromDataset(id) {
  const dataset = getDataset().filter(o => o.id !== id)
  localStorage.setItem(DATASET_KEY, JSON.stringify(dataset))
}

const IMAGE_PREFIX = 'review-image:v1:'

function imageReferences(value, output = new Set()) {
  if (Array.isArray(value)) value.forEach(item => imageReferences(item, output))
  else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (key === 'frameStorageKey' && item != null && item !== '') {
        if (typeof item !== 'string' || !item.startsWith(IMAGE_PREFIX)) throw new Error('Ugyldig bildenøkkel i sikkerhetskopien')
        output.add(item)
      } else imageReferences(item, output)
    }
  }
  return output
}

function validImage(value) {
  if (typeof value !== 'string') return false
  const payload = value.replace(/^data:image\/(?:jpeg|png|webp);base64,/i, '')
  return payload.length > 0 && payload.length % 4 === 0 && /^[A-Za-z0-9+/]+={0,2}$/.test(payload)
}

export async function createBackupData() {
  const settings = JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}')
  delete settings.apiKey
  delete settings.geminiApiKey
  const data = {
    version: 3,
    exportedAt: new Date().toISOString(),
    jobs: JSON.parse(localStorage.getItem(JOBS_KEY) || '[]'),
    dataset: JSON.parse(localStorage.getItem(DATASET_KEY) || '[]'),
    settings,
  }
  const keys = imageReferences([data.jobs, data.dataset])
  data.reviewImages = {}
  for (const key of keys) {
    const image = await loadReviewImage(key)
    if (!validImage(image)) throw new Error(`Rapportbilde er ugyldig: ${key}`)
    data.reviewImages[key] = image
  }
  return data
}

export async function exportAllData() {
  const data = await createBackupData()
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `rorinspektor_backup_${new Date().toISOString().slice(0, 10)}.json`
  a.click()
  URL.revokeObjectURL(a.href)
}

function remapImageKeys(value, mapping) {
  if (Array.isArray(value)) return value.map(item => remapImageKeys(item, mapping))
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key, key === 'frameStorageKey' && item ? mapping.get(item) : remapImageKeys(item, mapping),
  ]))
  return value
}

function validateBackupRows(data) {
  const objectRow = row => row && typeof row === 'object' && !Array.isArray(row)
  const validIds = rows => rows.every(row => typeof row.id === 'string' && row.id.trim()) &&
    new Set(rows.map(row => row.id)).size === rows.length
  const validateObservations = observations => {
    if (observations != null && (!Array.isArray(observations) || observations.some(row => !objectRow(row)))) {
      throw new Error('Observasjoner må være en liste med objekter')
    }
  }
  if (!(data.jobs || []).every(objectRow) || !validIds(data.jobs || [])) throw new Error('Oppdrag må ha entydige ID-er')
  for (const job of data.jobs || []) {
    if (!objectRow(job)) throw new Error('Ugyldig oppdrag i backup')
    validateObservations(job.obs)
    if (job.segmenter != null) {
      if (!Array.isArray(job.segmenter) || job.segmenter.some(segment => !objectRow(segment))) throw new Error('Ugyldige segmenter i backup')
      if (!validIds(job.segmenter)) throw new Error('Segmenter må ha entydige ID-er innen oppdraget')
      job.segmenter.forEach(segment => validateObservations(segment.obs))
    }
  }
  if ((data.dataset || []).some(row => !objectRow(row))) throw new Error('Ugyldig datasettoppføring i backup')
}

async function addBackupImages(entries) {
  if (!entries.length) return
  const db = await new Promise((resolve, reject) => {
    const request = indexedDB.open('rorinspektor', 1)
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains('findings')) request.result.createObjectStore('findings')
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error || new Error('Kunne ikke åpne bildelageret'))
  })
  return new Promise((resolve, reject) => {
    const tx = db.transaction('findings', 'readwrite')
    const store = tx.objectStore('findings')
    entries.forEach(([key, image]) => store.add(image, key))
    tx.oncomplete = () => { db.close(); resolve() }
    tx.onabort = () => { db.close(); reject(tx.error || new Error('Bildelagringen ble avbrutt')) }
    tx.onerror = () => { /* onabort reports the failure */ }
  })
}

export async function importAllData(json) {
  const data = typeof json === 'string' ? JSON.parse(json) : json
  if (!data || typeof data !== 'object' || Array.isArray(data) || (data.version != null && ![1, 2, 3].includes(data.version))) throw new Error('Ukjent eller ugyldig backupformat')
  if (data.jobs != null && !Array.isArray(data.jobs)) throw new Error('Oppdrag må være en liste')
  if (data.dataset != null && !Array.isArray(data.dataset)) throw new Error('Datasett må være en liste')
  if (data.settings != null && (typeof data.settings !== 'object' || Array.isArray(data.settings))) throw new Error('Innstillinger må være et objekt')
  if (!('jobs' in data) && !('dataset' in data) && !('settings' in data)) throw new Error('Backup inneholder ingen data')
  validateBackupRows(data)
  const references = imageReferences([data.jobs, data.dataset])
  const images = data.reviewImages
  if (references.size && (!images || typeof images !== 'object' || Array.isArray(images))) throw new Error('Backup mangler refererte rapportbilder')
  for (const key of references) {
    if (!Object.hasOwn(images, key) || !validImage(images[key])) throw new Error(`Backup mangler et gyldig rapportbilde: ${key}`)
  }
  if (references.size && !globalThis.crypto?.randomUUID) throw new Error('Sikker bildelagring er ikke tilgjengelig')
  const mapping = new Map([...references].map(key => [key, `${IMAGE_PREFIX}${globalThis.crypto.randomUUID()}`]))
  if (new Set(mapping.values()).size !== mapping.size) throw new Error('Kollisjon i nye bildenøkler; prøv import på nytt')
  const existing = getSettings()
  const replacements = []
  if (data.jobs != null) replacements.push([JOBS_KEY, JSON.stringify(remapImageKeys(data.jobs, mapping))])
  if (data.dataset != null) replacements.push([DATASET_KEY, JSON.stringify(remapImageKeys(data.dataset, mapping))])
  if (data.settings != null) replacements.push([SETTINGS_KEY, JSON.stringify({ ...data.settings, apiKey: existing.apiKey, geminiApiKey: existing.geminiApiKey })])
  const originals = replacements.map(([key]) => [key, localStorage.getItem(key)])
  await addBackupImages([...mapping].map(([oldKey, newKey]) => [newKey, images[oldKey]]))
  let written = 0
  try {
    for (const [key, value] of replacements) {
      localStorage.setItem(key, value)
      written++
    }
  } catch (error) {
    let rollbackFailed = false
    for (const [key, value] of originals.slice(0, written).reverse()) {
      try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value) }
      catch { rollbackFailed = true }
    }
    throw new Error(`Import feilet: ${error.message}. ${rollbackFailed ? 'Tilbakestilling av lokallageret feilet; kontroller dataene.' : 'Tidligere lokallager ble gjenopprettet.'} Eventuelle nye bildekopier kan ligge ubrukt i IndexedDB.`, { cause: error })
  }
  return { jobs: (data.jobs || []).length, dataset: (data.dataset || []).length, images: references.size }
}

export function getStorageUsageKb() {
  let total = 0
  for (const key of [JOBS_KEY, DATASET_KEY, SETTINGS_KEY]) {
    total += (localStorage.getItem(key) || '').length
  }
  return Math.round(total / 1024)
}
