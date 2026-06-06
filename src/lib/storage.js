const JOBS_KEY = 'ri_jobs'
const SETTINGS_KEY = 'ri_settings'

// ── IndexedDB for treningsdatasett ─────────────────────────────────────────
// localStorage (~5-10 MB) kan ikke holde hundrevis av base64-bilder.
// IndexedDB støtter hundrevis av MB og er laget for binærdata.
const DB_NAME = 'rorinspektor_db'
const DB_VERSION = 1
const STORE = 'dataset'

function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = e => {
      const db = e.target.result
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: 'id' })
      }
    }
    req.onsuccess = e => resolve(e.target.result)
    req.onerror = () => reject(req.error)
  })
}

export async function getDataset() {
  const db = await openDB()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readonly')
    const req = tx.objectStore(STORE).getAll()
    req.onsuccess = () => resolve(req.result || [])
    req.onerror = () => reject(req.error)
  })
}

export async function saveToDataset(obs) {
  const db = await openDB()
  const entry = { ...obs, id: obs.id || `DS-${Date.now()}-${Math.random().toString(36).slice(2)}` }
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).put(entry)
    tx.oncomplete = resolve
    tx.onerror = () => reject(tx.error)
  })
}

export async function deleteFromDataset(id) {
  const db = await openDB()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).delete(id)
    tx.oncomplete = resolve
    tx.onerror = () => reject(tx.error)
  })
}

export async function getNormalFrames(limit = 3) {
  const dataset = await getDataset()
  return dataset
    .filter(e => e.observation_type === 'normal' && e.image_url?.startsWith('data:image'))
    .slice(0, limit)
    .map(e => e.image_url.split(',')[1])
}

// Engangs-migrering fra gammel localStorage til IndexedDB
export async function migrateDatasetFromLocalStorage() {
  const OLD_KEY = 'ri_dataset'
  const raw = localStorage.getItem(OLD_KEY)
  if (!raw) return
  try {
    const entries = JSON.parse(raw)
    if (Array.isArray(entries) && entries.length > 0) {
      const db = await openDB()
      const tx = db.transaction(STORE, 'readwrite')
      const store = tx.objectStore(STORE)
      for (const e of entries) {
        if (e.id) store.put(e)
      }
      await new Promise((res, rej) => { tx.oncomplete = res; tx.onerror = rej })
    }
    localStorage.removeItem(OLD_KEY)
  } catch { /* ignore */ }
}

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
