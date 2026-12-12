const DB_NAME = 'rorinspektor'
const STORE = 'findings'
const VERSION = 1

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE)
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

export async function saveFindings(key, findings) {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).put(findings, key)
    tx.oncomplete = () => { db.close(); resolve() }
    tx.onerror = () => { db.close(); reject(tx.error) }
  })
}

export async function loadFindings(key) {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readonly')
    const req = tx.objectStore(STORE).get(key)
    req.onsuccess = () => { db.close(); resolve(req.result || null) }
    req.onerror = () => { db.close(); reject(req.error) }
  })
}

export async function deleteFindings(key) {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    tx.objectStore(STORE).delete(key)
    tx.oncomplete = () => { db.close(); resolve() }
    tx.onerror = () => { db.close(); reject(tx.error) }
  })
}

// Images live in the existing IndexedDB store, separate from localStorage jobs.
// The opaque key is stored on the observation and survives navigation/reloads.
export async function saveReviewImages(findings) {
  const images = findings.filter(finding => finding.frameBase64)
  if (!images.length) return findings.map(finding => ({ ...finding }))
  if (!globalThis.crypto?.randomUUID) throw new Error('Sikker bildelagring er ikke tilgjengelig i denne nettleseren')
  const imageKeys = images.map(() => `review-image:v1:${globalThis.crypto.randomUUID()}`)
  const db = await openDb()
  await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readwrite')
    const store = tx.objectStore(STORE)
    images.forEach((finding, index) => store.add(finding.frameBase64, imageKeys[index]))
    tx.oncomplete = () => { db.close(); resolve() }
    tx.onabort = () => { db.close(); reject(tx.error || new Error('Bildelagringen ble avbrutt')) }
    tx.onerror = () => { /* onabort reports the failed transaction */ }
  })
  let index = 0
  return findings.map(finding => finding.frameBase64
    ? { ...finding, frameBase64: null, frameStorageKey: imageKeys[index++] }
    : { ...finding })
}

export async function loadReviewImage(key) {
  if (typeof key !== 'string' || !key.startsWith('review-image:v1:')) throw new Error('Ugyldig bildenøkkel')
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, 'readonly')
    const req = tx.objectStore(STORE).get(key)
    req.onsuccess = () => {
      db.close()
      if (typeof req.result !== 'string' || !req.result) reject(new Error(`Lagret rapportbilde mangler: ${key}`))
      else resolve(req.result)
    }
    req.onerror = () => { db.close(); reject(req.error) }
  })
}

// Append reviewed entries without ever stripping images from existing entries.
// A quota fallback drops only new inline copies; their IndexedDB keys remain.
export function saveReviewedDataset(entries, { removeIds = [] } = {}) {
  if (!entries.length && !removeIds.length) return { added: 0, inlineImagesDropped: 0 }
  const raw = localStorage.getItem('ri_dataset')
  const existing = raw ? JSON.parse(raw) : []
  if (!Array.isArray(existing)) throw new Error('Datasettet har ugyldig format')
  const replacedIds = new Set([...entries.map(entry => entry.id), ...removeIds])
  const remaining = existing.filter(entry => !replacedIds.has(entry.id))
  try {
    localStorage.setItem('ri_dataset', JSON.stringify([...entries, ...remaining]))
    return { added: entries.length, inlineImagesDropped: 0 }
  } catch {
    const withoutNewImages = entries.map(entry => ({ ...entry, image_url: '' }))
    localStorage.setItem('ri_dataset', JSON.stringify([...withoutNewImages, ...remaining]))
    return { added: entries.length, inlineImagesDropped: entries.filter(entry => entry.image_url).length }
  }
}

// Pending review data is intentionally not deleted here. The caller can clear
// it only after every required persistence step has succeeded.
export async function persistReviewedFindings({ findings, jobId, segmentId, baselineJob, getJob, saveJob }) {
  const ids = findings.map(f => f.id)
  if (ids.some(id => !id) || new Set(ids).size !== ids.length) throw new Error('Funnene mangler entydige ID-er')
  if (findings.some(f => !['confirmed', 'rejected'].includes(f.status))) throw new Error('Alle funn må være bekreftet eller avvist før lagring')
  if (!baselineJob || baselineJob.id !== jobId) throw new Error('Mangler oppdragets opprinnelige vurderingsgrunnlag; åpne vurderingen på nytt')
  const baselineSegments = baselineJob.segmenter || []
  const targetId = segmentId || (baselineSegments.length === 1 ? baselineSegments[0].id : null)
  const baselineTargets = baselineSegments.filter(s => s.id === targetId)
  if (!targetId || baselineTargets.length !== 1) throw new Error('Kan ikke finne et entydig opprinnelig segment for funnene')
  const initialJob = getJob(jobId)
  if (!initialJob) throw new Error('Oppdraget finnes ikke lenger')
  const initialSegments = initialJob.segmenter || []
  const initialTargets = initialSegments.filter(s => s.id === targetId)
  if (initialTargets.length !== 1) throw new Error('Kan ikke finne et entydig segment for funnene')
  const initialTarget = initialTargets[0]
  const reviewedIds = new Set(ids)
  const reviewedSnapshot = segment => JSON.stringify((segment.obs || []).filter(o => reviewedIds.has(o.id)))
  const initialReviewed = reviewedSnapshot(baselineTargets[0])
  if (reviewedSnapshot(initialTarget) !== initialReviewed) throw new Error('Et av funnene ble endret samtidig; last gjennomgangen på nytt')
  const confirmed = findings.filter(f => f.status === 'confirmed')
  const saved = await saveReviewImages(confirmed)
  // Image storage yields to the event loop. Re-read immediately before the
  // synchronous writes so unrelated edits made in the meantime are retained.
  const currentJob = getJob(jobId)
  if (!currentJob) throw new Error('Oppdraget finnes ikke lenger')
  const segments = currentJob.segmenter || []
  const targets = segments.filter(s => s.id === targetId)
  if (targets.length !== 1) throw new Error('Segmentet finnes ikke lenger eller er ikke entydig')
  const target = targets[0]
  if (reviewedSnapshot(target) !== initialReviewed) throw new Error('Et av funnene ble endret samtidig; last gjennomgangen på nytt')
  const updated = { ...target, obs: [...(target.obs || []).filter(o => !reviewedIds.has(o.id)), ...saved] }
  const entries = confirmed.map((finding, index) => ({
    id: JSON.stringify(['review', jobId, targetId, finding.id]),
    image_url: finding.frameBase64 ? `data:image/jpeg;base64,${finding.frameBase64}` : '',
    frameStorageKey: saved[index].frameStorageKey,
    observation_type: finding.type, kode: finding.kode, label: finding.navn,
    description: finding.merknad, severity: finding.grad, position: `kl. ${finding.klokke}`,
    confidence: finding.confidence, rortype: target.material, dimensjon: target.dim,
    source_file: target.navn, verified: true,
  }))
  const removeIds = ids.map(id => JSON.stringify(['review', jobId, targetId, id]))
  const originalDataset = localStorage.getItem('ri_dataset')
  // Remove rejected entries before saving the job, so a dataset write failure
  // never leaves a rejected observation marked as verified after job save.
  const dataset = saveReviewedDataset(entries, { removeIds })
  const writtenDataset = localStorage.getItem('ri_dataset')
  try {
    saveJob({ ...currentJob, segmenter: segments.map(s => s.id === targetId ? updated : s) })
  } catch (error) {
    try {
      if (localStorage.getItem('ri_dataset') !== writtenDataset) throw new Error('Datasettet ble endret samtidig', { cause: error })
      if (originalDataset === null) localStorage.removeItem('ri_dataset')
      else localStorage.setItem('ri_dataset', originalDataset)
    } catch (rollbackError) {
      throw new Error(`Lagring av oppdrag feilet (${error.message}) og datasettet kunne ikke tilbakeføres: ${rollbackError.message}`, { cause: rollbackError })
    }
    throw error
  }
  return { dataset }
}
