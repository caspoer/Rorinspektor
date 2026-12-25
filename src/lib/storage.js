import { appApi } from './api.js'

const LEGACY_JOBS_KEY = 'ri_jobs'
const SETTINGS_KEY = 'ri_settings'
let jobsKey = LEGACY_JOBS_KEY
let serverSyncEnabled = false
let syncTail = Promise.resolve()
let datasetServerWritable = false
let activeDatasetVersionId = null
let activeDatasetVersion = null
let datasetSyncTail = Promise.resolve()

function scopedJobsKey(userId) {
  return `ri_jobs_user:${userId}`
}

function notifyJobsChanged(detail = {}) {
  window.dispatchEvent(new CustomEvent('ri:jobs-changed', { detail }))
}

function queueServerWork(work) {
  if (!serverSyncEnabled) return
  syncTail = syncTail.then(work, work).catch(error => {
    console.error('Serverlagring av oppdrag mislyktes:', error)
    notifyJobsChanged({ syncError: error.message || 'Serverlagring mislyktes.' })
  })
}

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
  if (activeDatasetVersion?.status === 'frozen') {
    throw new Error('Den aktive datasettversjonen er fryst og kan ikke endres. Opprett et nytt utkast for flere bilder.')
  }
  if (obs.lockedFromReviewQueue) {
    throw new Error('Denne posten er promotert fra vurderingskøen og er låst. Korriger den i en ny datasettversjon.')
  }
  const entry = { ...obs, id: obs.id || `DS-${Date.now()}-${Math.random().toString(36).slice(2)}` }
  await putLocalDatasetEntry(entry)
  if (!datasetServerWritable) return entry
  const sync = () => syncDatasetEntry(entry)
  datasetSyncTail = datasetSyncTail.then(sync, sync).catch(error => {
    console.error('Serverlagring av datasettoppføring mislyktes:', error)
    notifyDatasetChanged({ syncError: error.message || 'Datasettlagring mislyktes.' })
    throw error
  })
  return datasetSyncTail
}

export async function deleteFromDataset(id) {
  if (activeDatasetVersion?.status === 'frozen') {
    throw new Error('Den aktive datasettversjonen er fryst og kan ikke endres.')
  }
  const db = await openDB()
  const existing = await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readonly')
    const req = tx.objectStore(STORE).get(id)
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
  if (existing?.lockedFromReviewQueue) {
    throw new Error('Denne posten er promotert fra vurderingskøen og kan ikke slettes fra datasettvisningen.')
  }
  await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).delete(id)
    tx.oncomplete = resolve
    tx.onerror = () => reject(tx.error)
  })
  if (datasetServerWritable && existing?.serverDatasetItemId) {
    await appApi.deleteDatasetItem(existing.serverDatasetItemId)
  }
  notifyDatasetChanged({ deleted: true, id })
}

export async function getNormalFrames(limit = 3) {
  const dataset = await getDataset()
  const normal = dataset
    .filter(e => e.observation_type === 'normal' && e.negative_confirmed === true && e.image_url)
    .slice(0, limit)
  return Promise.all(normal.map(e => imageUrlToBase64(e.image_url)))
}

export async function initializeDatasetStorage(user) {
  if (!user?.id) return
  datasetServerWritable = false
  activeDatasetVersionId = null
  activeDatasetVersion = null

  const listing = await appApi.listDatasets()
  let dataset = (listing.datasets || []).find(candidate => candidate.status === 'draft')
  if (!dataset && ['admin', 'inspector'].includes(user.role)) {
    const semanticVersion = `draft-${new Date().toISOString().replace(/[:.]/g, '-')}`
    const created = await appApi.createDataset({
      name: 'FP TK/RE prototype',
      semanticVersion,
      sourceFingerprint: `mutable:${semanticVersion}`,
      splitSeed: 20260820,
      trainingSeed: 42,
      taxonomyVersion: 'fp-tk-re-v1',
      classMap: { 0: 'stikkledning', 1: 'retningsendring' },
      splitManifest: { strategy: 'inspection_group_sha256', train: 0.70, val: 0.15, test: 0.15 },
      status: 'draft',
    })
    dataset = created.dataset
  }
  dataset ||= (listing.datasets || [])[0]
  if (!dataset) return

  activeDatasetVersionId = dataset.id
  activeDatasetVersion = dataset
  datasetServerWritable = dataset.status === 'draft' && ['admin', 'inspector'].includes(user.role)

  const remote = await appApi.listDatasetItems(dataset.id)
  for (const item of remote.items || []) await putLocalDatasetEntry(datasetItemToEntry(item))
  notifyDatasetChanged({ hydrated: true, datasetVersionId: dataset.id })

  if (datasetServerWritable) {
    const local = await getDataset()
    const pending = local.filter(entry => eligibleForPrototype(entry)
      && entry.serverDatasetVersionId !== dataset.id
      && (entry.observation_type !== 'normal' || entry.negative_confirmed === true))
    const migrate = async () => {
      for (const entry of pending) {
        try { await syncDatasetEntry(entry) }
        catch (error) { console.error('Migrering av datasettoppføring mislyktes:', entry.id, error) }
      }
    }
    datasetSyncTail = datasetSyncTail.then(migrate, migrate)
  }
}

export function getActiveDatasetVersion() {
  return activeDatasetVersion ? { ...activeDatasetVersion } : null
}

export async function freezeActiveDataset() {
  if (!activeDatasetVersionId || !activeDatasetVersion) throw new Error('Ingen aktiv datasettversjon er valgt.')
  if (activeDatasetVersion.status === 'frozen') throw new Error('Datasettversjonen er allerede fryst.')
  if (!datasetServerWritable) throw new Error('Du har ikke tilgang til å fryse denne datasettversjonen.')

  await datasetSyncTail
  const result = await appApi.freezeDataset(activeDatasetVersionId)
  activeDatasetVersion = result.dataset
  datasetServerWritable = false

  const remote = await appApi.listDatasetItems(activeDatasetVersionId)
  const entries = (remote.items || []).map(datasetItemToEntry)
  for (const entry of entries) await putLocalDatasetEntry(entry)
  notifyDatasetChanged({ frozen: true, datasetVersionId: activeDatasetVersionId, manifest: result.manifest })
  return { ...result, entries }
}

export async function getFrozenTrainingDataset() {
  if (!activeDatasetVersionId || activeDatasetVersion?.status !== 'frozen') {
    throw new Error('Datasettversjonen må kontrolleres og fryses før trening.')
  }
  const remote = await appApi.listDatasetItems(activeDatasetVersionId)
  if ((remote.items || []).some(item => item.invalidatedReason && item.split)) throw new Error('Frosset datasett inneholder ugyldiggjorte bilder. Opprett en kontrollert ny versjon før trening.')
  return {
    dataset: { ...activeDatasetVersion },
    entries: (remote.items || []).filter(item => !item.invalidatedReason).flatMap(datasetItemToTrainingEntries),
  }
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
    standard: 'Norsk Vann 234/2018',
    inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
    inspeksjonsformal: 'Tilstandskontroll',
    lengdeReferanse: 'Senter kumlokk',
    overflateforhold: '',
    rorform: 'Sirkulær',
    lagringsmedium: 'Digital video',
    lagringsreferanse: '',
    generellKommentar: '',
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
    const raw = JSON.parse(localStorage.getItem(jobsKey) || '[]')
    return raw.map(migrateJob)
  } catch {
    return []
  }
}

export function getJob(id) {
  return getJobs().find(j => j.id === id) || null
}

function writeLocalJob(job) {
  const raw = (() => {
    try { return JSON.parse(localStorage.getItem(jobsKey) || '[]') } catch { return [] }
  })()
  const idx = raw.findIndex(j => j.id === job.id)
  const toSave = { ...job, videoBlob: undefined }
  if (idx >= 0) {
    raw[idx] = toSave
  } else {
    raw.unshift(toSave)
  }
  localStorage.setItem(jobsKey, JSON.stringify(raw))
  notifyJobsChanged({ jobId: job.id })
  return toSave
}

export function saveJob(job) {
  const toSave = writeLocalJob(job)
  queueServerWork(() => appApi.syncJob(migrateJob(toSave)))
}

export async function saveReviewJob(job, { segmentId, confirmed }) {
  if (!serverSyncEnabled) {
    writeLocalJob(job)
    return
  }
  if (!segmentId) throw new Error('Fant ikke riktig rørstrekk. Ingen observasjoner ble endret.')
  const activeKey = jobsKey
  const assertActiveUser = () => {
    if (!serverSyncEnabled || jobsKey !== activeKey) throw new Error('Økten for oppdraget er avsluttet.')
  }
  const work = syncTail.then(async () => {
    assertActiveUser()
    const before = getJob(job.id)?.segmenter?.find(segment => segment.id === segmentId)
    if (!before) throw new Error('Fant ikke riktig rørstrekk. Ingen observasjoner ble endret.')
    // Do not send a job snapshot: another device may have saved new rows since this review opened.
    const rows = confirmed.map(finding => {
      const row = { ...finding }
      delete row.frameBase64
      return row
    })
    const { observations } = await appApi.saveReviewObservations(job.id, segmentId, rows)
    assertActiveUser()
    const latestJob = getJob(job.id)
    const current = latestJob?.segmenter?.find(segment => segment.id === segmentId)
    if (!current) return
    const changedWhileSaving = JSON.stringify(before.obs || []) !== JSON.stringify(current.obs || [])
    const pendingImages = new Map(confirmed.map(row => [row.id, row.frameBase64]))
    const remote = new Map(observations.map(row => [row.id, row]))
    const cache = []
    for (const row of current.obs || []) {
      const saved = remote.get(row.id)
      if (saved) {
        cache.push(changedWhileSaving && !pendingImages.has(row.id) ? row
          : { ...saved, frameBase64: pendingImages.get(row.id) || row.frameBase64 })
        remote.delete(row.id)
      } else if (changedWhileSaving || row.segmentId === null) {
        cache.push(row)
      }
    }
    for (const row of remote.values()) cache.push({ ...row, frameBase64: pendingImages.get(row.id) })
    writeLocalJob({
      ...latestJob,
      segmenter: latestJob.segmenter.map(segment => segment.id === segmentId ? { ...segment, obs: cache } : segment),
    })
  })
  // Keep the queue usable after a failed request, but let Review show that failure and keep its draft.
  syncTail = work.catch(() => {})
  await work
}

function notifyDatasetChanged(detail = {}) {
  window.dispatchEvent(new CustomEvent('ri:dataset-changed', { detail }))
}

async function putLocalDatasetEntry(entry) {
  const db = await openDB()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).put(entry)
    tx.oncomplete = () => resolve(entry)
    tx.onerror = () => reject(tx.error)
  })
}

function dataUrlToBlob(dataUrl) {
  const [header, payload] = dataUrl.split(',', 2)
  const contentType = header.match(/^data:([^;]+)/)?.[1] || 'image/jpeg'
  const bytes = Uint8Array.from(atob(payload), character => character.charCodeAt(0))
  return new Blob([bytes], { type: contentType })
}

async function imageUrlToBase64(imageUrl) {
  if (imageUrl.startsWith('data:image')) return imageUrl.split(',', 2)[1]
  const response = await fetch(imageUrl, { credentials: 'include' })
  if (!response.ok) throw new Error(`Kunne ikke hente datasettbilde (${response.status}).`)
  const bytes = new Uint8Array(await response.arrayBuffer())
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000))
  }
  return btoa(binary)
}

function datasetItemToEntry(item) {
  const annotations = item.annotations || []
  const annotation = annotations[0] || {}
  const metadata = annotation.metadata || {}
  return {
    ...metadata,
    id: item.clientEntryId || item.id,
    image_url: item.imageUrl || metadata.image_url || '',
    observation_type: item.isNegative ? 'normal' : annotation.className,
    bbox: item.isNegative ? null : (annotation.bbox || null),
    annotations,
    lockedFromReviewQueue: annotations.some(value => Boolean(value.metadata?.reviewQueueId)),
    source_file: metadata.source_file || item.sourceImagePath,
    group_id: item.inspectionGroup,
    video_id: item.videoId || '', video_sha256: item.videoSha256 || '',
    video_link_status: item.videoLinkStatus || '', video_link_confirmed: Boolean(item.videoLinkConfirmed),
    video_link_notes: item.videoLinkNotes || '', report_group: item.reportGroup || '',
    invalidatedReason: item.invalidatedReason || '',
    split: item.split,
    verified: !item.invalidatedReason && item.reviewStatus === 'approved',
    negative_confirmed: !item.invalidatedReason && item.isNegative && item.reviewStatus === 'approved',
    serverDatasetItemId: item.id,
    serverDatasetVersionId: item.datasetVersionId,
    serverImageFileId: item.imageFileId,
  }
}

function datasetItemToTrainingEntries(item) {
  if (item.isNegative) return [datasetItemToEntry(item)]
  return (item.annotations || []).map((annotation, index) => {
    const metadata = annotation.metadata || {}
    return {
      ...metadata,
      id: `${item.clientEntryId || item.id}#${index + 1}`,
      image_url: item.imageUrl || metadata.image_url || '',
      observation_type: annotation.className,
      bbox: annotation.bbox || null,
      source_file: metadata.source_file || item.sourceImagePath,
      group_id: item.inspectionGroup,
      video_id: item.videoId || '', video_sha256: item.videoSha256 || '',
      video_link_status: item.videoLinkStatus || '', video_link_confirmed: Boolean(item.videoLinkConfirmed),
      video_link_notes: item.videoLinkNotes || '', report_group: item.reportGroup || '',
      split: item.split,
      verified: !item.invalidatedReason && item.reviewStatus === 'approved',
      negative_confirmed: false,
      serverDatasetItemId: item.id,
      serverDatasetVersionId: item.datasetVersionId,
      serverImageFileId: item.imageFileId,
    }
  })
}

function eligibleForPrototype(entry) {
  const positiveClasses = new Set(Object.values(activeDatasetVersion?.classMap || {}))
  return (entry.observation_type === 'normal' || positiveClasses.has(entry.observation_type))
    && Boolean(entry.image_url)
    && Boolean(entry.group_id || entry.inspection_group || entry.source_file)
}

async function syncDatasetEntry(entry) {
  if (!datasetServerWritable || !activeDatasetVersionId || !eligibleForPrototype(entry)) return entry
  if (entry.observation_type === 'normal' && entry.negative_confirmed !== true) return entry

  let imageFileId = entry.serverImageFileId
  if (!imageFileId && entry.image_url.startsWith('/api/files/')) imageFileId = entry.image_url.split('/').pop()
  if (!imageFileId) {
    if (!entry.image_url.startsWith('data:image')) throw new Error('Datasettbildet kan ikke lastes opp fra denne bildekilden.')
    const extension = entry.image_url.startsWith('data:image/png') ? 'png' : 'jpg'
    const uploaded = await appApi.uploadFile({ blob: dataUrlToBlob(entry.image_url), filename: `${entry.id}.${extension}`, kind: 'dataset_image' })
    imageFileId = uploaded.file.id
  }

  const isNegative = entry.observation_type === 'normal'
  const metadata = { ...entry }
  delete metadata.image_url
  delete metadata.bbox
  delete metadata.serverDatasetItemId
  delete metadata.serverDatasetVersionId
  delete metadata.serverImageFileId
  const annotations = isNegative ? [] : [{ className: entry.observation_type, bbox: entry.bbox || null, metadata }]
  const approved = entry.verified === true && (isNegative ? entry.negative_confirmed === true : Boolean(entry.bbox))
  const saved = await appApi.saveDatasetItem(activeDatasetVersionId, {
    clientEntryId: entry.id,
    imageFileId,
    inspectionGroup: entry.group_id || entry.inspection_group || entry.source_file,
    videoId: entry.video_id || entry.videoId || '', videoSha256: entry.video_sha256 || entry.videoSha256 || '',
    videoLinkStatus: entry.video_link_status || '', videoLinkNotes: entry.video_link_notes || '',
    videoLinkConfirmed: entry.video_link_confirmed === true, reportGroup: entry.report_group || '',
    sourceImagePath: entry.source_file || `app:${entry.id}`,
    split: null,
    isNegative,
    reviewStatus: approved ? 'approved' : 'pending',
    annotations,
  })
  const durable = {
    ...entry,
    serverDatasetItemId: saved.item.id,
    serverDatasetVersionId: activeDatasetVersionId,
    serverImageFileId: imageFileId,
  }
  await putLocalDatasetEntry(durable)
  notifyDatasetChanged({ synced: true, id: durable.id })
  return durable
}

export function deleteJob(id) {
  const raw = (() => {
    try { return JSON.parse(localStorage.getItem(jobsKey) || '[]') } catch { return [] }
  })()
  localStorage.setItem(jobsKey, JSON.stringify(raw.filter(j => j.id !== id)))
  notifyJobsChanged({ jobId: id, deleted: true })
  queueServerWork(() => appApi.deleteJob(id))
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

function jobFromServer(payload) {
  const job = payload.job
  const observations = Array.isArray(payload.observations) ? payload.observations : []
  const segmenter = (job.segmenter || []).map(segment => ({
    ...segment,
    obs: observations.filter(observation => observation.segmentId === segment.id),
  }))
  const withoutSegment = observations.filter(observation => !observation.segmentId)
  if (withoutSegment.length && segmenter.length) segmenter[0] = { ...segmenter[0], obs: [...segmenter[0].obs, ...withoutSegment] }
  return { ...job, segmenter }
}

export async function initializeJobStorage(userId) {
  if (!userId) return
  serverSyncEnabled = false
  jobsKey = scopedJobsKey(userId)
  const migrationKey = `ri_jobs_server_migrated:${userId}`
  const legacyRaw = localStorage.getItem(LEGACY_JOBS_KEY)
  const hasScopedJobs = Boolean(localStorage.getItem(jobsKey))
  let copiedLegacy = false

  if (!hasScopedJobs && legacyRaw) {
    localStorage.setItem(jobsKey, legacyRaw)
    copiedLegacy = true
  }

  if (localStorage.getItem(migrationKey) !== '1') {
    const localJobs = getJobs()
    for (const job of localJobs) await appApi.syncJob(job)
    localStorage.setItem(migrationKey, '1')
    if (copiedLegacy) localStorage.removeItem(LEGACY_JOBS_KEY)
  }

  const listing = await appApi.listJobs()
  const durableJobs = []
  for (const summary of listing.jobs || []) {
    durableJobs.push(jobFromServer(await appApi.getJob(summary.id)))
  }
  localStorage.setItem(jobsKey, JSON.stringify(durableJobs))
  serverSyncEnabled = true
  notifyJobsChanged({ hydrated: true })
}

export function clearActiveStorageUser() {
  serverSyncEnabled = false
  datasetServerWritable = false
  activeDatasetVersionId = null
  activeDatasetVersion = null
  jobsKey = LEGACY_JOBS_KEY
}
