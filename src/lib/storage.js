const JOBS_KEY = 'ri_jobs'
const DATASET_KEY = 'ri_dataset'
const SETTINGS_KEY = 'ri_settings'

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

export function exportAllData() {
  const data = {
    version: 2,
    exportedAt: new Date().toISOString(),
    jobs: JSON.parse(localStorage.getItem(JOBS_KEY) || '[]'),
    dataset: JSON.parse(localStorage.getItem(DATASET_KEY) || '[]'),
    settings: JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}'),
  }
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `rorinspektor_backup_${new Date().toISOString().slice(0, 10)}.json`
  a.click()
  URL.revokeObjectURL(a.href)
}

export function importAllData(json) {
  const data = typeof json === 'string' ? JSON.parse(json) : json
  if (data.jobs)    localStorage.setItem(JOBS_KEY,     JSON.stringify(data.jobs))
  if (data.dataset) localStorage.setItem(DATASET_KEY,  JSON.stringify(data.dataset))
  if (data.settings) {
    // Never overwrite API keys from backup — user must enter manually
    const existing = getSettings()
    const merged = { ...data.settings, apiKey: existing.apiKey, geminiApiKey: existing.geminiApiKey }
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(merged))
  }
  return { jobs: (data.jobs || []).length, dataset: (data.dataset || []).length }
}

export function getStorageUsageKb() {
  let total = 0
  for (const key of [JOBS_KEY, DATASET_KEY, SETTINGS_KEY]) {
    total += (localStorage.getItem(key) || '').length
  }
  return Math.round(total / 1024)
}
