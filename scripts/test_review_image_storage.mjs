import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { loadReviewImage, saveReviewImages, saveReviewedDataset, persistReviewedFindings } from '../src/lib/findingsStore.js'

if (!globalThis.crypto) globalThis.crypto = webcrypto
const rows = new Map()
let failNextWrite = false
let duringNextWrite = null
globalThis.indexedDB = {
  open() {
    const request = {}
    queueMicrotask(() => {
      request.result = {
        objectStoreNames: { contains: () => true },
        close() {},
        transaction(_name, mode) {
          const tx = { error: null }
          const pending = []
          const store = {
            add(value, key) { pending.push([key, value]) },
            get(key) {
              const get = {}
              queueMicrotask(() => { get.result = rows.get(key); get.onsuccess?.() })
              return get
            },
          }
          tx.objectStore = () => store
          if (mode === 'readwrite') queueMicrotask(() => {
            if (failNextWrite) {
              failNextWrite = false
              tx.error = new Error('synthetic quota error')
              tx.onabort?.()
              return
            }
            for (const [key, value] of pending) rows.set(key, value)
            if (duringNextWrite) { const callback = duringNextWrite; duringNextWrite = null; callback() }
            tx.oncomplete?.()
          })
          return tx
        },
      }
      request.onsuccess?.()
    })
    return request
  },
}

const input = [{ id: 'one', frameBase64: 'ZmFrZQ==' }, { id: 'two', frameBase64: 'b3RoZXI=' }]
failNextWrite = true
await assert.rejects(saveReviewImages(input), /synthetic quota error/)
assert.equal(rows.size, 0, 'a failed image transaction must not leave a partial batch')
assert.equal(input[0].frameBase64, 'ZmFrZQ==', 'the original findings stay intact on failure')
const saved = await saveReviewImages(input)
assert.equal(saved[0].frameBase64, null)
assert.notEqual(saved[0].frameStorageKey, saved[1].frameStorageKey)
assert.equal(await loadReviewImage(saved[0].frameStorageKey), input[0].frameBase64)
assert.equal(await loadReviewImage(saved[1].frameStorageKey), input[1].frameBase64)
await assert.rejects(loadReviewImage('review-image:v1:missing'), /mangler/)
await assert.rejects(loadReviewImage('findings_arbitrary'), /Ugyldig/)
const prior = [{ id: 'old', image_url: 'old-picture' }]
let datasetRaw = JSON.stringify(prior)
let failInline = true
globalThis.localStorage = {
  getItem: () => datasetRaw,
  setItem(_key, value) {
    if (failInline) { failInline = false; throw new Error('quota') }
    datasetRaw = value
  },
}
const result = saveReviewedDataset([{ id: 'new', image_url: 'new-picture', frameStorageKey: saved[0].frameStorageKey }])
assert.equal(result.inlineImagesDropped, 1)
assert.deepEqual(JSON.parse(datasetRaw)[1], prior[0], 'quota fallback must preserve existing dataset images')
assert.equal(JSON.parse(datasetRaw)[0].frameStorageKey, saved[0].frameStorageKey)
let job = { id: 'job', segmenter: [{ id: 'seg', obs: [{ id: 'keep', status: 'confirmed' }] }] }
const reviewed = [{ id: 'one', status: 'confirmed', frameBase64: 'ZmFrZQ==' }]
rows.set('findings_job_seg', reviewed)
let options = { findings: reviewed, jobId: 'job', segmentId: 'seg', baselineJob: structuredClone(job), getJob: () => job, saveJob: value => { job = value } }
globalThis.localStorage.setItem = () => { throw new Error('quota full') }
await assert.rejects(persistReviewedFindings(options), /quota full/)
assert.deepEqual(rows.get('findings_job_seg'), reviewed, 'failed persistence must not delete review source')
assert.deepEqual(job.segmenter[0].obs.map(o => o.id), ['keep'], 'dataset write failure must not update job')
globalThis.localStorage.setItem = (_key, value) => { datasetRaw = value }
await persistReviewedFindings(options)
assert.deepEqual(job.segmenter[0].obs.map(o => o.id), ['keep', 'one'], 'retry must replace, not duplicate, the observation')
assert.equal(JSON.parse(datasetRaw).filter(entry => entry.id === JSON.stringify(['review', 'job', 'seg', 'one'])).length, 1)
assert.equal(await loadReviewImage(job.segmenter[0].obs[1].frameStorageKey), 'ZmFrZQ==')

// Unrelated edits made before save do not create a conflict or get lost.
options = { ...options, baselineJob: structuredClone(job) }
job = { ...job, kunde: 'edited before save', segmenter: job.segmenter.map(s => ({ ...s, obs: [...s.obs, { id: 'unrelated' }] })) }
await persistReviewedFindings(options)
assert.equal(job.kunde, 'edited before save')
assert.equal(job.segmenter[0].obs.some(o => o.id === 'unrelated'), true)

// Another tab changes the same observation after review opens but before save.
options = { ...options, baselineJob: structuredClone(job) }
const jobAtReviewStart = structuredClone(job)
const datasetAtReviewStart = datasetRaw
const imageCountBeforeConflict = rows.size
job = { ...job, segmenter: job.segmenter.map(s => ({ ...s, obs: s.obs.map(o => o.id === 'one' ? { ...o, merknad: 'edit before save' } : o) })) }
await assert.rejects(persistReviewedFindings(options), /endret samtidig/)
assert.equal(job.segmenter[0].obs.find(o => o.id === 'one').merknad, 'edit before save')
assert.equal(datasetRaw, datasetAtReviewStart)
assert.equal(rows.size, imageCountBeforeConflict, 'conflict must be detected before image writes')
assert.deepEqual(rows.get('findings_job_seg'), reviewed)
job = jobAtReviewStart

// Preserve edits performed while asynchronous image writes are in progress.
job = { ...job, kunde: 'before' }
options = { ...options, baselineJob: structuredClone(job) }
duringNextWrite = () => { job = { ...job, kunde: 'edited', segmenter: job.segmenter.map(s => ({ ...s, material: 'PE' })) } }
await persistReviewedFindings(options)
assert.equal(job.kunde, 'edited')
assert.equal(job.segmenter[0].material, 'PE')

// An edit to the same observation is a conflict, rather than overwritten.
const beforeConflictDataset = datasetRaw
options = { ...options, baselineJob: structuredClone(job) }
duringNextWrite = () => { job = { ...job, segmenter: job.segmenter.map(s => ({ ...s, obs: s.obs.map(o => o.id === 'one' ? { ...o, merknad: 'another edit' } : o) })) } }
await assert.rejects(persistReviewedFindings(options), /endret samtidig/)
assert.equal(job.segmenter[0].obs.find(o => o.id === 'one').merknad, 'another edit')
assert.equal(datasetRaw, beforeConflictDataset)

// Rejection removes only the precisely scoped verified entry, including when
// there are no confirmed entries. Other jobs and segments must be untouched.
const reviewedId = JSON.stringify(['review', 'job', 'seg', 'one'])
const unrelatedId = JSON.stringify(['review', 'job', 'other-seg', 'one'])
datasetRaw = JSON.stringify([{ id: reviewedId, verified: true }, { id: unrelatedId, verified: true }, ...prior])
const rejected = [{ id: 'one', status: 'rejected' }]
options = { ...options, baselineJob: structuredClone(job) }
await persistReviewedFindings({ ...options, findings: rejected })
assert.equal(job.segmenter[0].obs.some(o => o.id === 'one'), false)
assert.equal(JSON.parse(datasetRaw).some(entry => entry.id === reviewedId), false)
assert.equal(JSON.parse(datasetRaw).find(entry => entry.id === unrelatedId).verified, true)

// A quota error cannot save a rejection while leaving a stale verified label.
job = { ...job, segmenter: job.segmenter.map(s => ({ ...s, obs: [...s.obs, { id: 'one', status: 'confirmed' }] })) }
options = { ...options, baselineJob: structuredClone(job) }
datasetRaw = JSON.stringify([{ id: reviewedId, verified: true }, { id: unrelatedId, verified: true }])
globalThis.localStorage.setItem = () => { throw new Error('quota full') }
await assert.rejects(persistReviewedFindings({ ...options, findings: rejected }), /quota full/)
assert.equal(job.segmenter[0].obs.some(o => o.id === 'one'), true)
assert.equal(JSON.parse(datasetRaw).find(entry => entry.id === reviewedId).verified, true)

// Job persistence failure restores the previous dataset and leaves queue intact.
globalThis.localStorage.setItem = (_key, value) => { datasetRaw = value }
const beforeJobFailure = datasetRaw
await assert.rejects(persistReviewedFindings({ ...options, findings: rejected, saveJob: () => { throw new Error('job quota') } }), /job quota/)
assert.equal(datasetRaw, beforeJobFailure)
assert.deepEqual(rows.get('findings_job_seg'), reviewed)
await assert.rejects(persistReviewedFindings({ ...options, findings: [{ id: 'pending', status: 'pending' }] }), /Alle funn/)
await assert.rejects(persistReviewedFindings({ ...options, baselineJob: undefined }), /opprinnelige vurderingsgrunnlag/)
console.log('review image storage: failure, retry, concurrent edits, rejection, scoped dataset and rollback checks passed')
