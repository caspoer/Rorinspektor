import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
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

test('bekreftelse, ny lagring og null bekreftelser bevarer observasjonene gjennom API og ny innlasting', async t => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-review-save-'))
  const dbPath = join(root, 'test.sqlite')
  const origin = 'http://localhost:5173'
  const app = createAppServer({ dbPath, storageDir: join(root, 'uploads'), allowedOrigins: [origin] })
  const nativeFetch = globalThis.fetch
  t.after(async () => {
    globalThis.fetch = nativeFetch
    await app.close()
    await rm(root, { recursive: true, force: true })
  })
  await new Promise((resolve, reject) => {
    app.server.once('error', reject)
    app.server.listen(0, '127.0.0.1', resolve)
  })
  const baseUrl = `http://127.0.0.1:${app.server.address().port}`
  let cookie = ''
  globalThis.fetch = async (path, options) => {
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
  await appApi.login({ email, password })
  const manual = { id: 'OBS-MANUAL', type: 'TK', status: 'confirmed', avstand: 3, merknad: 'Feltmerknad' }
  const other = { id: 'OBS-OTHER', type: 'RE', status: 'confirmed' }
  let job = { id: 'JOB-REVIEW', addr: 'Testveien 1', dato: '2026-12-07', status: 'aktiv',
    segmenter: [{ id: 'SEG-A', obs: [manual] }, { id: 'SEG-B', obs: [other] }] }
  await appApi.syncJob(job)

  // Simuler en manuell redigering etter at gjennomgangen ble åpnet.
  job = { ...job, segmenter: [{ ...job.segmenter[0], obs: [{ ...manual, merknad: 'Oppdatert feltmerknad' }] }, job.segmenter[1]] }
  await appApi.syncJob(job)
  const [ai] = identifyReviewFindings([{ type: 'BCA', status: 'confirmed', avstand: 7 }])
  let writes = 0
  let sync
  const save = confirmed => saveConfirmedReview({
    getJob: () => job,
    saveJob: next => { job = next; writes += 1; sync = appApi.syncJob(next) },
    jobId: job.id,
    segmentId: 'SEG-A',
    confirmed,
  })
  save([])
  assert.equal(writes, 0)
  save([ai])
  await sync
  save([{ ...ai, merknad: 'Oppdatert AI-funn' }])
  await sync
  save([])
  assert.equal(writes, 2)
  const reloaded = await appApi.getJob(job.id)
  assert.deepEqual(reloaded.observations.map(row => row.id).sort(), [manual.id, other.id, ai.id].sort())
  assert.equal(reloaded.observations.find(row => row.id === manual.id).merknad, 'Oppdatert feltmerknad')
  assert.equal(reloaded.observations.find(row => row.id === ai.id).merknad, 'Oppdatert AI-funn')
})
