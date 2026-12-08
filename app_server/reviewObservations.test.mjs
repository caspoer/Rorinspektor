import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { clearActiveStorageUser, getJob, initializeJobStorage, saveReviewJob } from '../src/lib/storage.js'
import { appApi } from '../src/lib/api.js'
import { identifyReviewFindings, readReviewFindings, saveConfirmedReview } from '../src/lib/reviewObservations.js'
import { createFirstAdmin } from './create-admin.mjs'
import { createAppServer } from './server.mjs'

test('utkast beholder ID-er ved ny gjennomgang, uten kollisjoner mellom analyser', () => {
  const sameProviderId = [{ id: 'OBS-BCA-500', type: 'BCA' }, { id: 'OBS-BCA-500', type: 'BCA' }]
  const a = identifyReviewFindings(sameProviderId)
  const b = identifyReviewFindings(sameProviderId)
  assert.equal(new Set([...a, ...b].map(row => row.id)).size, 4)
  assert.deepEqual(readReviewFindings(JSON.parse(JSON.stringify(a)), 'job_A'), a)
  const legacyA = readReviewFindings(sameProviderId, 'job_A')
  assert.deepEqual(readReviewFindings(sameProviderId, 'job_A'), legacyA)
  assert.notEqual(readReviewFindings(sameProviderId, 'job_B')[0].id, legacyA[0].id)
})

test('gammel rute med ett rørstrekk bruker det strekket og nekter å gjette ved flere', () => {
  const old = { id: 'JOB', segmenter: [{ id: 'SEG-A', obs: [{ id: 'manual' }] }] }
  const finding = { id: 'review', type: 'BCA' }
  let saved
  const options = { getJob: () => old, saveJob: value => { saved = value }, jobId: old.id, confirmed: [finding] }
  saveConfirmedReview(options)
  assert.deepEqual(saved.segmenter[0].obs, [{ id: 'manual' }, finding])
  old.segmenter.push({ id: 'SEG-B' })
  assert.throws(() => saveConfirmedReview(options), /riktig rørstrekk/)
  assert.throws(() => saveConfirmedReview({ ...options, segmentId: 'missing' }), /riktig rørstrekk/)
})

test('AI-gjennomgang bevarer rader fra en annen enhet når den lokale kopien er eldre', async t => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-review-save-'))
  const dbPath = join(root, 'test.sqlite')
  const origin = 'http://localhost:5173'
  const app = createAppServer({ dbPath, storageDir: join(root, 'uploads'), allowedOrigins: [origin] })
  const nativeFetch = globalThis.fetch
  const originalWindow = globalThis.window
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const local = new Map()
  globalThis.window = new EventTarget()
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: key => local.get(key) ?? null,
    setItem: (key, value) => local.set(key, value),
    removeItem: key => local.delete(key),
  } })
  t.after(async () => {
    clearActiveStorageUser()
    globalThis.fetch = nativeFetch
    if (originalWindow === undefined) delete globalThis.window
    else globalThis.window = originalWindow
    if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage)
    else delete globalThis.localStorage
    await app.close()
    await rm(root, { recursive: true, force: true })
  })
  await new Promise((resolve, reject) => {
    app.server.once('error', reject)
    app.server.listen(0, '127.0.0.1', resolve)
  })
  const baseUrl = `http://127.0.0.1:${app.server.address().port}`
  let cookie = ''
  const sent = []
  let failNextReview = false
  globalThis.fetch = async (path, options) => {
    if (options.method === 'POST') sent.push(path)
    if (failNextReview && path.endsWith('/review-observations')) {
      failNextReview = false
      throw new Error('Midlertidig nettverksfeil')
    }
    const headers = { origin, ...options.headers }
    if (cookie) headers.cookie = cookie
    const response = await nativeFetch(baseUrl + path, { ...options, headers })
    const setCookie = response.headers.get('set-cookie')
    if (setCookie) cookie = setCookie.split(';', 1)[0]
    return response
  }
  const email = 'admin@example.no'
  const password = 'Lokal-Test-2026!'
  await createFirstAdmin({ dbPath, email, fullName: 'Testadministrator', password })
  const { user } = await appApi.login({ email, password })
  const manual = { id: 'OBS-MANUAL', type: 'TK', status: 'confirmed', avstand: 3, merknad: 'Feltmerknad' }
  const other = { id: 'OBS-OTHER', type: 'RE', status: 'confirmed' }
  const job = { id: 'JOB-REVIEW', addr: 'Testveien 1', dato: '2026-12-07', status: 'aktiv',
    segmenter: [{ id: 'SEG-A', obs: [manual] }, { id: 'SEG-B', obs: [other] }] }
  await appApi.syncJob(job)

  local.set(`ri_jobs_server_migrated:${user.id}`, '1')
  await initializeJobStorage(user.id)

  // En annen økt legger til en rad og redigerer en merknad etter at denne
  // økten lastet oppdraget.
  const secondManual = { id: 'OBS-MANUAL-B', type: 'FS', status: 'confirmed', avstand: 5 }
  await appApi.syncJob({ ...job, addr: 'Korrigert adresse', segmenter: [
    { ...job.segmenter[0], obs: [{ ...manual, merknad: 'Oppdatert feltmerknad' }, secondManual] },
    job.segmenter[1],
  ] })
  assert.deepEqual(getJob(job.id).segmenter[0].obs.map(row => row.id), [manual.id])
  const [ai] = identifyReviewFindings([{ type: 'BCA', status: 'confirmed', avstand: 7 }])
  const save = (confirmed, segmentId = 'SEG-A') => saveConfirmedReview({ getJob, saveJob: saveReviewJob, jobId: job.id, segmentId, confirmed })
  sent.length = 0
  await save([])
  assert.deepEqual(sent, [])
  failNextReview = true
  await assert.rejects(save([ai]), /nettverksfeil/)
  assert.deepEqual(getJob(job.id).segmenter[0].obs.map(row => row.id), [manual.id])
  await save([ai])
  await save([{ ...ai, merknad: 'Oppdatert AI-funn' }])
  await save([])
  assert.deepEqual(sent, Array(3).fill('/api/jobs/JOB-REVIEW/segments/SEG-A/review-observations'))
  assert.deepEqual(getJob(job.id).segmenter[0].obs.map(row => row.id), [manual.id, secondManual.id, ai.id])

  const reloaded = await appApi.getJob(job.id)
  assert.equal(reloaded.job.addr, 'Korrigert adresse')
  assert.deepEqual(reloaded.observations.map(row => row.id).sort(), [manual.id, secondManual.id, other.id, ai.id].sort())
  assert.equal(reloaded.observations.find(row => row.id === manual.id).merknad, 'Oppdatert feltmerknad')
  assert.equal(reloaded.observations.find(row => row.id === ai.id).merknad, 'Oppdatert AI-funn')
})
