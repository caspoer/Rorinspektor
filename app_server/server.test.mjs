
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import test from 'node:test'

import { createAppServer } from './server.mjs'
import { createFirstAdmin } from './create-admin.mjs'
import { openDatabase } from './db.mjs'
import { buildReportSnapshot, REPORT_REVIEW_CHECKLIST, REPORT_REVIEW_CHECKLIST_VERSION } from '../src/lib/reportSnapshot.js'

const ORIGIN = 'http://localhost:5173'
const OBSERVATION_JPEG_BASE64 = '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAeACgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDwKtfw34S1jxddm30jT5r6RfvlAAicEjc5wq52nGSM4wKyK+y/hbpFno/gDQls7dLcXFnFcy7eskropZiepJP5AADgAVHHvGE+EMvhXoUlOpUfLG/wqyu27Wb9Fa/ddfN4W4fjxBipUqs+WEFd23fSy6L1d/Q+bbj4IeN7a3lmfQnKRqXIjuIXYgDPCq5JPsASa4m4t5bS4lgnieGeJikkcilWRgcEEHkEHtX3lXzz+0/pFna6loeoQ26RXl2syXEq8GQJ5ezPYkBiM9cYHQDH59wP4oY3iHNoZVmNCCdRS5ZQurOMXL3lKUtGk9U97adV9ZxNwThspwEsdhKsmoWupWd02lo0l1a36dTxCiiiv6PPyAK9B+HPxn1b4f2/2Ewpqelbi4tpXKtGSDny352gkgkEEcHGCSa8+oryM0ynA51hZYPMKSqU30ffumrNPzTTO/BY/E5bWWIwk3Ca6r8mtmvJ6Hu1x+1LK1vKIPDaRzlSI3kvS6q2OCVEYJGe2Rn1FeQeKvFWo+Mtam1PU5vNuJOFVeEiQdEQdlGf1JOSSTkUV4uS8IZHw9VlWyzDKE2rN3lJ27JybaXe1rno5jn+Z5tBU8bWcorW1klf0ilf5hRRRX2J8+f/2Q=='

function splitForTest(group, seed) {
  const bucket = BigInt(`0x${createHash('sha256').update(`${seed}:${group}`).digest('hex')}`) % 100n
  if (bucket < 70n) return 'train'
  if (bucket < 85n) return 'val'
  return 'test'
}

function inspectionGroupsForSplit(split, seed, count) {
  const groups = []
  for (let index = 0; groups.length < count; index += 1) {
    const group = `AM-FREEZE-${split.toUpperCase()}-${String(index).padStart(4, '0')}`
    if (splitForTest(group, seed) === split) groups.push(group)
  }
  return groups
}

test('databasen migrerer eldre vurderingskø til eksplisitt NEGATIVE-beslutning', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-negative-migration-'))
  const dbPath = join(root, 'legacy.sqlite')
  t.after(() => rm(root, { recursive: true, force: true }))
  const legacy = new DatabaseSync(dbPath)
  legacy.exec(`CREATE TABLE review_queue_items (
    id TEXT PRIMARY KEY,
    review_queue_id TEXT NOT NULL,
    review_id TEXT NOT NULL,
    image_file_id TEXT NOT NULL,
    inspection_group TEXT NOT NULL,
    observation_bundle TEXT NOT NULL DEFAULT '',
    source_image_path TEXT NOT NULL,
    source_image_sha256 TEXT NOT NULL,
    allowed_decisions_json TEXT NOT NULL DEFAULT '[]',
    box_rule TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT 'PENDING' CHECK (decision IN ('PENDING', 'TKx1', 'TKx2', 'REx1', 'EXCLUDE')),
    suggested_decision TEXT NOT NULL DEFAULT '' CHECK (suggested_decision IN ('', 'TKx1', 'TKx2', 'REx1', 'EXCLUDE')),
    annotations_json TEXT NOT NULL DEFAULT '[]',
    reviewer_note TEXT NOT NULL DEFAULT '',
    reviewed_by_user_id TEXT,
    reviewed_at TEXT,
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    promoted_dataset_item_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(review_queue_id, review_id)
  )`)
  legacy.close()

  const migrated = openDatabase(dbPath)
  try {
    const tableSql = migrated.prepare("SELECT sql FROM sqlite_master WHERE type='table' AND name='review_queue_items'").get().sql
    assert.match(tableSql, /'NEGATIVE'/)
    assert.deepEqual(migrated.prepare('PRAGMA foreign_key_check').all(), [])
  } finally {
    migrated.close()
  }
})

function noResponseMissAnalysis({
  evaluationKey = 'TK',
  count,
  officialThreshold = 0.15784055,
  diagnosticThreshold = 0.001,
} = {}) {
  return {
    schemaVersion: 1,
    targetEvaluationKeys: [evaluationKey],
    officialThreshold,
    diagnosticThreshold,
    cases: Array.from({ length: count }, (_, index) => ({
      caseId: `${evaluationKey}-MISS-${index + 1}`,
      evaluationKey,
      inspectionGroup: `AM-MISS-${evaluationKey}-${index + 1}`,
      overlayPath: `overlays/${evaluationKey.toLowerCase()}-miss-${index + 1}.png`,
      classification: 'no_response',
      officialPredictions: 0,
      diagnosticPredictions: 0,
      nearestPrediction: null,
    })),
  }
}

async function readResponse(response) {
  const text = await response.text()
  const payload = text ? JSON.parse(text) : null
  return { response, payload }
}

test('intern API bevarer autorisasjon, rapportgodkjenning og modellsporbarhet', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-api-'))
  const operationalModelDir = join(root, 'operational-model')
  const app = createAppServer({
    dbPath: join(root, 'test.sqlite'),
    storageDir: join(root, 'uploads'),
    operationalModelDir,
    allowedOrigins: [ORIGIN],
    maxUploadBytes: 1024 * 1024,
  })

  await new Promise((resolve, reject) => {
    app.server.once('error', reject)
    app.server.listen(0, '127.0.0.1', resolve)
  })
  const address = app.server.address()
  const baseUrl = `http://127.0.0.1:${address.port}`
  let cookie = ''

  t.after(async () => {
    await app.close()
    await rm(root, { recursive: true, force: true })
  })

  async function api(path, { method = 'GET', body, headers = {}, raw = false } = {}) {
    const requestHeaders = { origin: ORIGIN, ...headers }
    if (cookie) requestHeaders.cookie = cookie
    let requestBody = body
    if (body !== undefined && !raw) {
      requestHeaders['content-type'] = 'application/json'
      requestBody = JSON.stringify(body)
    }
    const response = await fetch(`${baseUrl}${path}`, { method, headers: requestHeaders, body: requestBody })
    const setCookie = response.headers.get('set-cookie')
    if (setCookie) cookie = setCookie.split(';', 1)[0]
    return response
  }

  let result = await readResponse(await api('/api/health'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.requiresBootstrap, true)

   const adminEmail = 'admin@example.no'
  const adminPassword = 'SikkerTest123!'
  const createdAdmin = await createFirstAdmin({ dbPath: join(root, 'test.sqlite'), email: adminEmail, fullName: 'Testadministrator', password: adminPassword })
  assert.equal(createdAdmin.role, 'admin')

  result = await readResponse(await api('/api/auth/login', {
    method: 'POST',
    body: { email: adminEmail, password: adminPassword },
  }))
   assert.equal(result.response.status, 200)
  assert.equal(result.payload.user.role, 'admin')
  const adminUserId = result.payload.user.id
  assert.match(cookie, /^ri_session=/)

  result = await readResponse(await api('/api/auth/me'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.user.email, 'admin@example.no')

  result = await readResponse(await api('/api/dataset-taxonomies'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.schemaVersion, 1)
  assert.deepEqual(result.payload.taxonomies, [
    {
      version: 'fp-tk-re-v1', label: 'FP – intern TK/RE', status: 'active', trainingSupported: true,
      classMap: { 0: 'stikkledning', 1: 'retningsendring' },
      evaluationKeyByClass: { stikkledning: 'TK', retningsendring: 'RE' },
      operationalAggregates: { FP: ['stikkledning', 'retningsendring'] },
      freezePolicy: {
        minBoxesPerClass: 20, maxClassRatio: 3, minConfirmedNegatives: 20,
        requireEveryClassInEverySplit: true, requireNegativesInEverySplit: true,
      },
    },
    {
      version: 'pipe-findings-v2-draft', label: 'Rørfunn – TK/RE/RB/FS (utkast)', status: 'draft', trainingSupported: true,
      classMap: { 0: 'stikkledning', 1: 'retningsendring', 2: 'rorbrudd', 3: 'skjot_forsk' },
      evaluationKeyByClass: { stikkledning: 'TK', retningsendring: 'RE', rorbrudd: 'RB', skjot_forsk: 'FS' },
      operationalAggregates: { FP: ['stikkledning', 'retningsendring'] },
      freezePolicy: {
        minBoxesPerClass: 20, maxClassRatio: 3, minConfirmedNegatives: 20,
        requireEveryClassInEverySplit: true, requireNegativesInEverySplit: true,
      },
    },
  ])

  result = await readResponse(await api('/api/users', {
    method: 'POST',
    body: { email: 'inspektor@example.no', fullName: 'Testinspektør', password: 'InspektorTest123!', role: 'inspector' },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.user.role, 'inspector')

  result = await readResponse(await api('/api/jobs', {
    method: 'POST',
    body: { id: 'JOB-TEST-001', oppdragNr: 'TEST-001', addr: 'Testveien 1', kunde: 'Testkunde', dato: '2026-08-20' },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.job.id, 'JOB-TEST-001')

  result = await readResponse(await api('/api/jobs/JOB-TEST-001/segments', {
    method: 'POST',
    body: { id: 'SEG-001', navn: 'Kum A til Kum B', fraKum: 'A', tilKum: 'B', dim: 160, standard: 'RIN' },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.segment.id, 'SEG-001')

  result = await readResponse(await api('/api/jobs/JOB-TEST-001/observations', {
    method: 'POST',
    body: {
      id: 'OBS-001', segmentId: 'SEG-001', type: 'TK', kode: 'TK', navn: 'Tilkobling',
      avstand: 4.2, confidence: 0.83, status: 'confirmed', bbox: { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 },
    },
  }))
  assert.equal(result.response.status, 201)
  assert.deepEqual(result.payload.observation.bbox, { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 })

  const syncedJob = {
    id: 'JOB-TEST-001', oppdragNr: 'TEST-001', vaarRef: 'KUNDE-001', addr: 'Testveien 1', kunde: 'Testkunde',
    firma: 'Testinspeksjon AS', operatør: 'Testadministrator', dato: '2026-08-20', status: 'aktiv',
    segmenter: [
      {
        id: 'SEG-001', navn: 'Kum A til Kum B', fraKum: 'A', tilKum: 'B', retning: 'Medstrøms', ledId: 'LED-001',
        dim: 160, material: 'PVC', rorBruk: 'Spillvann', forarbeid: 'Høytrykkspylt', kameratype: 'Stakekamera',
        lengde: 12.5, standard: 'Norsk Vann 234/2018', inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
        inspeksjonsformal: 'Tilstandskontroll', lengdeReferanse: 'Senter kumlokk', rorform: 'Sirkulær',
        lagringsmedium: 'Digital video', lagringsreferanse: 'kontroll.mp4',
        obs: [{ id: 'OBS-001', type: 'TK', kode: 'TK', navn: 'Tilkobling', avstand: 4.2, klokke: '3', status: 'confirmed', bbox: { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 } }],
      },
      {
        id: 'SEG-002', navn: 'Kum B til Kum C', fraKum: 'B', tilKum: 'C', retning: 'Medstrøms', ledId: 'LED-002',
        dim: 200, material: 'Betong', rorBruk: 'Spillvann', forarbeid: 'Høytrykkspylt', lengde: 18,
        standard: 'Norsk Vann 234/2018', inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
        inspeksjonsformal: 'Tilstandskontroll', lengdeReferanse: 'Senter kumlokk',
        obs: [{ id: 'OBS-002', type: 'RE', kode: 'RE', navn: 'Retningsendring', avstand: 8.4, klokke: '12', status: 'confirmed' }],
      },
    ],
  }
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/sync', { method: 'POST', body: { job: syncedJob, replaceChildren: true } }))
  assert.equal(result.response.status, 200)
  assert.deepEqual(result.payload.synced, { segments: 2, observations: 2 })

  syncedJob.segmenter = syncedJob.segmenter.slice(0, 1)
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/sync', { method: 'POST', body: { job: syncedJob, replaceChildren: true } }))
  assert.equal(result.response.status, 200)

  result = await readResponse(await api('/api/jobs/JOB-TEST-001'))
  assert.equal(result.payload.job.segmenter.length, 1)
  assert.equal(result.payload.observations.length, 1)

  const videoBytes = Buffer.from('test-video-bytes')
  result = await readResponse(await api('/api/uploads?jobId=JOB-TEST-001&segmentId=SEG-001&kind=video&filename=kontroll.mp4', {
    method: 'POST', raw: true, body: videoBytes, headers: { 'content-type': 'video/mp4' },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.file.byteSize, videoBytes.length)
  assert.equal(result.payload.file.sha256, createHash('sha256').update(videoBytes).digest('hex').toUpperCase())
  const fileId = result.payload.file.id

  const rangedFile = await api(`/api/files/${fileId}`, { headers: { range: 'bytes=0-3' } })
  assert.equal(rangedFile.status, 206)
  assert.equal(rangedFile.headers.get('content-range'), `bytes 0-3/${videoBytes.length}`)
  assert.deepEqual(Buffer.from(await rangedFile.arrayBuffer()), videoBytes.subarray(0, 4))

  const observationImageBytes = Buffer.from(OBSERVATION_JPEG_BASE64, 'base64')
  result = await readResponse(await api('/api/uploads?jobId=JOB-TEST-001&segmentId=SEG-001&observationId=OBS-001&kind=image&filename=observasjon.jpg', {
    method: 'POST', raw: true, body: observationImageBytes, headers: { 'content-type': 'image/jpeg' },
  }))
  assert.equal(result.response.status, 201)
  const observationImageFileId = result.payload.file.id
  assert.equal(result.payload.file.sha256, createHash('sha256').update(observationImageBytes).digest('hex').toUpperCase())

  syncedJob.segmenter[0].obs[0].grad = 3
  syncedJob.segmenter[0].obs[0].sourceFileId = observationImageFileId
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/sync', { method: 'POST', body: { job: syncedJob, replaceChildren: true } }))
  assert.equal(result.response.status, 200)

  const reportSnapshot = buildReportSnapshot(syncedJob, 'Faglig kontrollert vurdering for testoppdraget.', '2026-08-20T12:00:00.000Z')
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/reports', {
    method: 'POST',
    body: { standard: 'Norsk Vann 234/2018', title: 'Gammelt skjema', summary: reportSnapshot.summary, content: { ...reportSnapshot, schemaVersion: 1 } },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /rapportsnapshot versjon 2/i)

  result = await readResponse(await api('/api/jobs/JOB-TEST-001/reports', {
    method: 'POST',
    body: { standard: 'Norsk Vann 234/2018', title: 'Feil oppdrag', summary: reportSnapshot.summary, content: { ...reportSnapshot, job: { ...reportSnapshot.job, id: 'JOB-ANNEN' } } },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /Oppdrags-ID/i)

  const invalidReportSnapshot = {
    ...reportSnapshot,
    segments: reportSnapshot.segments.map((segment, index) => index === 0 ? { ...segment, lengthReference: '' } : segment),
  }
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/reports', {
    method: 'POST',
    body: { standard: 'Norsk Vann 234/2018', title: 'Ufullstendig rapport', summary: invalidReportSnapshot.summary, content: invalidReportSnapshot },
  }))
  assert.equal(result.response.status, 201)
  const invalidReportId = result.payload.report.id

  result = await readResponse(await api('/api/jobs/JOB-TEST-001/reports', {
    method: 'POST',
    body: { standard: 'Norsk Vann 234/2018', title: 'Testinspeksjon', summary: reportSnapshot.summary, content: reportSnapshot },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.report.status, 'draft')
  const reportId = result.payload.report.id

  const pdfBytes = Buffer.from('%PDF-1.4 test')
  result = await readResponse(await api('/api/uploads?jobId=JOB-TEST-001&kind=report_pdf&filename=rapport.pdf', {
    method: 'POST', raw: true, body: pdfBytes, headers: { 'content-type': 'application/pdf' },
  }))
  assert.equal(result.response.status, 201)
  const reportFileId = result.payload.file.id

  result = await readResponse(await api(`/api/reports/${reportId}/artifacts`, {
    method: 'POST', body: { fileId: reportFileId, kind: 'pdf' },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.report.pdfFileId, reportFileId)

  result = await readResponse(await api(`/api/reports/${invalidReportId}/artifacts`, {
    method: 'POST', body: { fileId: reportFileId, kind: 'pdf' },
  }))
  assert.equal(result.response.status, 200)

  const checklist = Object.fromEntries(REPORT_REVIEW_CHECKLIST.map(item => [item.id, true]))
  result = await readResponse(await api(`/api/reports/${invalidReportId}/approve`, {
    method: 'POST', body: { confirmed: true, checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION, checklist },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /ikke komplett nok/i)
  assert.ok(result.payload.details.some(detail => detail.includes('referansepunkt for lengde')))

  result = await readResponse(await api(`/api/reports/${reportId}/approve`, {
    method: 'POST', body: { confirmed: true, checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION, checklist: {} },
  }))
  assert.equal(result.response.status, 400)

  result = await readResponse(await api(`/api/reports/${reportId}/approve`, {
    method: 'POST', body: { confirmed: true, checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION, checklist },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.report.status, 'approved')
  assert.ok(result.payload.report.approvedAt)
  assert.notEqual(result.payload.report.pdfFileId, reportFileId)
  assert.match(result.payload.report.approvalSnapshotSha256, /^[A-F0-9]{64}$/)
  assert.match(result.payload.report.approvedPdfSha256, /^[A-F0-9]{64}$/)
  assert.equal(result.payload.report.content.review.status, 'approved')
  assert.equal(result.payload.report.content.review.approvedBy.fullName, 'Testadministrator')
  assert.equal(result.payload.pdfArtifact.sha256, result.payload.report.approvedPdfSha256)
  const approvedPdfFileId = result.payload.report.pdfFileId

  result = await readResponse(await api(`/api/reports/${reportId}/approve`, {
    method: 'POST', body: { confirmed: true, checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION, checklist },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /Bare et rapportutkast/i)

  const approvedPdf = await api(`/api/files/${approvedPdfFileId}`)
  assert.equal(approvedPdf.status, 200)
  const approvedPdfBytes = Buffer.from(await approvedPdf.arrayBuffer())
  assert.equal(approvedPdfBytes.subarray(0, 4).toString('ascii'), '%PDF')
  assert.ok(approvedPdfBytes.length > observationImageBytes.length)

  const replacementSnapshot = buildReportSnapshot(
    syncedJob,
    'Ny operatørkontrollert vurdering som erstatter forrige godkjente rapport.',
    '2026-08-20T13:00:00.000Z',
  )
  result = await readResponse(await api('/api/jobs/JOB-TEST-001/reports', {
    method: 'POST',
    body: {
      standard: 'Norsk Vann 234/2018', title: 'Revidert testinspeksjon',
      summary: replacementSnapshot.summary, content: replacementSnapshot,
    },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.report.version, 3)
  const replacementReportId = result.payload.report.id
  result = await readResponse(await api(`/api/reports/${replacementReportId}/artifacts`, {
    method: 'POST', body: { fileId: reportFileId, kind: 'pdf' },
  }))
  assert.equal(result.response.status, 200)
  result = await readResponse(await api(`/api/reports/${replacementReportId}/approve`, {
    method: 'POST', body: { confirmed: true, checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION, checklist },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.report.status, 'approved')
  assert.equal(result.payload.report.version, 3)
  assert.notEqual(result.payload.report.pdfFileId, approvedPdfFileId)
  const replacementApprovedPdfFileId = result.payload.report.pdfFileId

  result = await readResponse(await api('/api/jobs/JOB-TEST-001'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.reports.length, 3)
  assert.deepEqual(result.payload.reports.map(report => [report.version, report.status]), [
    [3, 'approved'], [2, 'superseded'], [1, 'draft'],
  ])
  assert.equal(result.payload.reports[1].pdfFileId, approvedPdfFileId)
  assert.match(result.payload.reports[1].approvedPdfSha256, /^[A-F0-9]{64}$/)
  const historicalApprovedPdf = await api(`/api/files/${approvedPdfFileId}`)
  assert.equal(historicalApprovedPdf.status, 200)
  const replacementApprovedPdf = await api(`/api/files/${replacementApprovedPdfFileId}`)
  assert.equal(replacementApprovedPdf.status, 200)

  result = await readResponse(await api('/api/datasets', {
    method: 'POST',
    body: {
      name: 'TK/RE intern fasit', semanticVersion: '2026.08.20-test', sourceFingerprint: 'SHA256:TEST',
      splitSeed: 42, trainingSeed: 42, classMap: { 0: 'stikkledning', 1: 'retningsendring' },
      splitManifest: { strategy: 'inspection_group', train: 0.7, val: 0.15, test: 0.15 }, status: 'draft',
    },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.dataset.splitManifest.strategy, 'inspection_group')
  const datasetId = result.payload.dataset.id

  const datasetImageBytes = Buffer.from('synthetic-dataset-image')
  result = await readResponse(await api('/api/uploads?kind=dataset_image&filename=AM-TEST-001.jpg', {
    method: 'POST', raw: true, body: datasetImageBytes, headers: { 'content-type': 'image/jpeg' },
  }))
  assert.equal(result.response.status, 201)
  const datasetImageFileId = result.payload.file.id

  result = await readResponse(await api('/api/datasets', {
    method: 'POST',
    body: {
      name: 'Flerklasse-fasit under oppbygging', semanticVersion: '2026.08.20-v2-draft', sourceFingerprint: 'SHA256:V2-DRAFT',
      splitSeed: 42, trainingSeed: 42, taxonomyVersion: 'pipe-findings-v2-draft',
      classMap: { 0: 'stikkledning', 1: 'retningsendring', 2: 'rorbrudd', 3: 'skjot_forsk' },
      splitManifest: { strategy: 'inspection_group', train: 0.7, val: 0.15, test: 0.15 }, status: 'draft',
    },
  }))
  assert.equal(result.response.status, 201)
  const multiClassDatasetId = result.payload.dataset.id
  assert.equal(result.payload.dataset.taxonomyVersion, 'pipe-findings-v2-draft')

  result = await readResponse(await api(`/api/datasets/${multiClassDatasetId}/items`, {
    method: 'POST',
    body: {
      clientEntryId: 'MULTI-001', imageFileId: datasetImageFileId, inspectionGroup: 'AM-MULTI-001',
      sourceImagePath: 'images/multi.jpg', reviewStatus: 'approved', isNegative: false,
      annotations: [
        { className: 'rorbrudd', bbox: { cx: 0.40, cy: 0.40, w: 0.12, h: 0.12 } },
        { className: 'skjot_forsk', bbox: { cx: 0.62, cy: 0.62, w: 0.14, h: 0.10 } },
      ],
    },
  }))
  assert.equal(result.response.status, 201)
  assert.deepEqual(result.payload.item.annotations.map(annotation => annotation.className), ['rorbrudd', 'skjot_forsk'])

  result = await readResponse(await api(`/api/datasets/${multiClassDatasetId}/items`, {
    method: 'POST',
    body: {
      clientEntryId: 'MULTI-INVALID', imageFileId: datasetImageFileId, inspectionGroup: 'AM-MULTI-002',
      reviewStatus: 'approved', isNegative: false,
      annotations: [{ className: 'ukjent_funn', bbox: { cx: 0.5, cy: 0.5, w: 0.1, h: 0.1 } }],
    },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /versjonerte taksonomi/i)

  result = await readResponse(await api(`/api/datasets/${multiClassDatasetId}/freeze`, {
    method: 'POST', body: { confirmed: true },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /stikkledning=0/)
  assert.match(result.payload.error, /retningsendring=0/)
  assert.match(result.payload.error, /rorbrudd=1/)
  assert.match(result.payload.error, /skjot_forsk=1/)

  result = await readResponse(await api(`/api/datasets/${datasetId}/items`, {
    method: 'POST',
    body: {
      clientEntryId: 'LOCAL-ENTRY-001', imageFileId: datasetImageFileId,
      inspectionGroup: 'AM-TEST-001', sourceImagePath: 'images/test.jpg', sourceLabelPath: 'labels/test.txt',
      split: 'train', isNegative: false, reviewStatus: 'approved',
      annotations: [{ className: 'stikkledning', bbox: { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 } }],
    },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.item.inspectionGroup, 'AM-TEST-001')
  assert.equal(result.payload.item.imageFileId, datasetImageFileId)
  assert.equal(result.payload.item.imageSha256, createHash('sha256').update(datasetImageBytes).digest('hex').toUpperCase())

  result = await readResponse(await api('/api/datasets'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.datasets[0].itemCount, 1)
  assert.equal(result.payload.datasets[0].approvedCount, 1)

  result = await readResponse(await api(`/api/datasets/${datasetId}/items`))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.items.length, 1)
  assert.equal(result.payload.items[0].clientEntryId, 'LOCAL-ENTRY-001')
  assert.equal(result.payload.items[0].imageUrl, `/api/files/${datasetImageFileId}`)

  const reviewImageBytes = Buffer.from('independent-review-image')
  result = await readResponse(await api('/api/uploads?kind=dataset_image&filename=ZAP-TEST-001.jpg', {
    method: 'POST', raw: true, body: reviewImageBytes, headers: { 'content-type': 'image/jpeg' },
  }))
  assert.equal(result.response.status, 201)
  const reviewImageFileId = result.payload.file.id
  const reviewImageSha256 = createHash('sha256').update(reviewImageBytes).digest('hex').toUpperCase()
  const negativeReviewImageBytes = Buffer.from('independent-negative-review-image')
  result = await readResponse(await api('/api/uploads?kind=dataset_image&filename=ZAP-TEST-NEGATIVE.jpg', {
    method: 'POST', raw: true, body: negativeReviewImageBytes, headers: { 'content-type': 'image/jpeg' },
  }))
  assert.equal(result.response.status, 201)
  const negativeReviewImageFileId = result.payload.file.id
  const negativeReviewImageSha256 = createHash('sha256').update(negativeReviewImageBytes).digest('hex').toUpperCase()
  const reviewSourceSha256 = createHash('sha256').update('zapit-review-queue-test').digest('hex').toUpperCase()

  result = await readResponse(await api('/api/uploads?kind=dataset_image&filename=ZAP-TEST-001-rerun.jpg', {
    method: 'POST', raw: true, body: reviewImageBytes, headers: { 'content-type': 'image/jpeg' },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.file.id, reviewImageFileId)
  assert.equal(result.payload.file.sha256, reviewImageSha256)

  result = await readResponse(await api('/api/review-queues', {
    method: 'POST', body: {
      name: '', schemaVersion: 1,
      sourceName: 'ugyldig.csv', sourceSha256: reviewSourceSha256,
    },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /Kønavn mangler/i)
  assert.deepEqual(await readdir(join(root, 'backups')), [])

  result = await readResponse(await api('/api/review-queues', {
    method: 'POST', body: {
      name: 'Zapit TK/RE kontrollkø', schemaVersion: 1,
      sourceName: 'zapit_tk_re_review_queue.csv', sourceSha256: reviewSourceSha256,
    },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.idempotent, false)
  assert.equal(result.payload.queue.cutoverAt, '')
  assert.ok(result.payload.queue.importBackup)
  assert.match(result.payload.queue.importBackup.fileName, /^review-import-[0-9]+-[a-f0-9]{12}-[a-f0-9-]+\.sqlite$/)
  const importBackup = result.payload.queue.importBackup
  const importBackupPath = join(root, 'backups', importBackup.fileName)
  const importBackupBytes = await readFile(importBackupPath)
  assert.equal(importBackup.sizeBytes, importBackupBytes.length)
  assert.equal(importBackup.sha256, createHash('sha256').update(importBackupBytes).digest('hex').toUpperCase())
  const importBackupDb = new DatabaseSync(importBackupPath, { readOnly: true })
  try {
    assert.equal(Number(importBackupDb.prepare('SELECT COUNT(*) AS count FROM review_queues').get().count), 0)
  } finally {
    importBackupDb.close()
  }
  const reviewQueueId = result.payload.queue.id

  result = await readResponse(await api('/api/review-queues', {
    method: 'POST', body: {
      name: 'Samme import på nytt', schemaVersion: 1,
      sourceName: 'zapit_tk_re_review_queue.csv', sourceSha256: reviewSourceSha256,
    },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.idempotent, true)
  assert.equal(result.payload.queue.id, reviewQueueId)
  assert.deepEqual(result.payload.queue.importBackup, importBackup)

  const reviewItemImport = {
    reviewId: 'ZAP-TEST-001', imageFileId: reviewImageFileId, inspectionGroup: '#AM-TEST-REVIEW',
    observationBundle: '#AM-TEST-REVIEW::abc123', sourceImagePath: 'images/ZAP-TEST-001.jpg',
    sourceImageSha256: reviewImageSha256, allowedDecisions: ['TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE'],
    boxRule: 'TK-boksen dekker bare tilkoblingspunktet.', decision: 'PENDING', suggestedDecision: 'TKx1', annotations: [],
  }
  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: reviewItemImport,
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.item.reviewId, 'ZAP-TEST-001')
  assert.equal(result.payload.item.revision, 0)
  assert.equal(result.payload.item.suggestedDecision, 'TKx1')
  const reviewQueueItemId = result.payload.item.id

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: reviewItemImport,
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.idempotent, true)

  const negativeReviewItemImport = {
    reviewId: 'ZAP-TEST-NEGATIVE', imageFileId: negativeReviewImageFileId, inspectionGroup: '#AM-TEST-NEGATIVE',
    observationBundle: '#AM-TEST-NEGATIVE::normal', sourceImagePath: 'images/ZAP-TEST-NEGATIVE.jpg',
    sourceImageSha256: negativeReviewImageSha256, allowedDecisions: ['TKx1', 'REx1', 'NEGATIVE', 'EXCLUDE'],
    boxRule: 'NEGATIVE krever eksplisitt kontroll av at bildet ikke inneholder TK eller RE.',
    decision: 'PENDING', suggestedDecision: 'NEGATIVE', annotations: [],
  }
  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: negativeReviewItemImport,
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.item.suggestedDecision, 'NEGATIVE')
  const negativeReviewQueueItemId = result.payload.item.id

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: { ...reviewItemImport, reviewerNote: 'Avvikende importinnhold.' },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /annet kildegrunnlag/i)

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: {
      ...reviewItemImport, reviewId: 'ZAP-TEST-PENDING-BOX', sourceImageSha256: reviewImageSha256,
      annotations: [{ className: 'stikkledning', bbox: { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 } }],
    },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /PENDING kan ikke ha fasitbokser/i)

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: { ...reviewItemImport, reviewId: 'ZAP-TEST-DUPLICATE' },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /samme SHA-256/i)

  const tkBox = { cx: 0.52, cy: 0.31, w: 0.18, h: 0.15 }
  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}`, {
    method: 'PATCH', body: { revision: 0, decision: 'TKx1', annotations: [{ className: 'stikkledning', bbox: tkBox }] },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /cutover/i)

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/cutover`, {
    method: 'POST', body: {
      confirmed: true, expectedItemCount: 3, expectedPendingCount: 2,
      expectedInspectionGroupCount: 2, expectedObservationBundleCount: 2,
    },
  }))
  assert.equal(result.response.status, 409)
  assert.deepEqual(result.payload.details.actual, {
    itemCount: 2, pendingCount: 2, inspectionGroupCount: 2, observationBundleCount: 2,
  })
  const backupsBeforeCutover = (await readdir(join(root, 'backups'))).filter(name => name.endsWith('.sqlite'))
  assert.deepEqual(backupsBeforeCutover, [importBackup.fileName])

  const cutoverBody = {
    confirmed: true, expectedItemCount: 2, expectedPendingCount: 2,
    expectedInspectionGroupCount: 2, expectedObservationBundleCount: 2,
  }
  await writeFile(importBackupPath, Buffer.from('manipulert backup'))
  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/cutover`, {
    method: 'POST', body: cutoverBody,
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /integritetskontrollen/i)
  assert.equal(app.db.prepare('SELECT cutover_at FROM review_queues WHERE id=?').get(reviewQueueId).cutover_at, '')
  const backupsAfterRejectedCutover = (await readdir(join(root, 'backups'))).filter(name => name.endsWith('.sqlite'))
  assert.deepEqual(backupsAfterRejectedCutover, [importBackup.fileName])
  await writeFile(importBackupPath, importBackupBytes)

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/cutover`, {
    method: 'POST', body: cutoverBody,
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.idempotent, false)
  assert.ok(result.payload.queue.cutoverAt)
  assert.ok(result.payload.queue.cutoverBackup)
  assert.match(result.payload.queue.cutoverBackup.fileName, /^review-cutover-[0-9]+-[a-f0-9]{12}-[a-f0-9-]+\.sqlite$/)
  assert.equal(result.payload.queue.cutoverBackup.createdAt, result.payload.queue.cutoverAt)
  const cutoverBackup = result.payload.queue.cutoverBackup
  const cutoverBackupPath = join(root, 'backups', cutoverBackup.fileName)
  const cutoverBackupBytes = await readFile(cutoverBackupPath)
  assert.equal(cutoverBackup.sizeBytes, cutoverBackupBytes.length)
  assert.equal(cutoverBackup.sha256, createHash('sha256').update(cutoverBackupBytes).digest('hex').toUpperCase())
  const backupDb = new DatabaseSync(cutoverBackupPath, { readOnly: true })
  try {
    const backedUpQueue = backupDb.prepare('SELECT cutover_at FROM review_queues WHERE id=?').get(reviewQueueId)
    assert.equal(backedUpQueue.cutover_at, '')
    assert.equal(Number(backupDb.prepare('SELECT COUNT(*) AS count FROM review_queue_items WHERE review_queue_id=?').get(reviewQueueId).count), 2)
  } finally {
    backupDb.close()
  }

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/cutover`, {
    method: 'POST', body: cutoverBody,
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.idempotent, true)
  assert.deepEqual(result.payload.queue.cutoverBackup, cutoverBackup)
  const persistedBackupDatabases = (await readdir(join(root, 'backups'))).filter(name => name.endsWith('.sqlite'))
  assert.deepEqual(persistedBackupDatabases.sort(), [importBackup.fileName, cutoverBackup.fileName].sort())

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/items`, {
    method: 'POST', body: { ...reviewItemImport, reviewId: 'ZAP-TEST-AFTER-CUTOVER' },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /etter cutover/i)

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}`, {
    method: 'PATCH', body: { revision: 0, decision: 'TKx2', annotations: [{ className: 'stikkledning', bbox: tkBox }] },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /nøyaktig to TK-bokser/i)

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}`, {
    method: 'PATCH', body: { revision: 7, decision: 'TKx1', annotations: [{ className: 'stikkledning', bbox: tkBox }] },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /annen bruker/i)

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}`, {
    method: 'PATCH', body: {
      revision: 0, decision: 'TKx1', annotations: [{ className: 'stikkledning', bbox: tkBox }],
      reviewerNote: 'Operatørbekreftet selvstendig sidegren.',
    },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.item.decision, 'TKx1')
  assert.equal(result.payload.item.suggestedDecision, '')
  assert.equal(result.payload.item.revision, 1)

  result = await readResponse(await api(`/api/review-queue-items/${negativeReviewQueueItemId}`, {
    method: 'PATCH', body: {
      revision: 0, decision: 'NEGATIVE', annotations: [{ className: 'stikkledning', bbox: tkBox }],
    },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /NEGATIVE kan ikke ha positive treningsbokser/i)

  result = await readResponse(await api(`/api/review-queue-items/${negativeReviewQueueItemId}`, {
    method: 'PATCH', body: {
      revision: 0, decision: 'NEGATIVE', annotations: [],
      reviewerNote: 'Visuelt kontrollert: ingen TK eller RE i bildet.',
    },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.item.decision, 'NEGATIVE')
  assert.equal(result.payload.item.suggestedDecision, '')
  assert.deepEqual(result.payload.item.annotations, [])

  result = await readResponse(await api(`/api/review-queue-items/${negativeReviewQueueItemId}/promote`, {
    method: 'POST', body: { datasetVersionId: multiClassDatasetId },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /bare promoteres til taksonomien fp-tk-re-v1/i)

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}/promote`, {
    method: 'POST', body: { datasetVersionId: datasetId },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.idempotent, false)
  assert.equal(result.payload.datasetItem.clientEntryId, 'ZAP-TEST-001')
  assert.equal(result.payload.datasetItem.reviewStatus, 'approved')
  assert.equal(result.payload.datasetItem.annotations[0].metadata.reviewQueueId, reviewQueueId)
  const promotedDatasetItemId = result.payload.datasetItem.id

  result = await readResponse(await api(`/api/review-queue-items/${negativeReviewQueueItemId}/promote`, {
    method: 'POST', body: { datasetVersionId: datasetId },
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.datasetItem.clientEntryId, 'ZAP-TEST-NEGATIVE')
  assert.equal(result.payload.datasetItem.reviewStatus, 'approved')
  assert.equal(result.payload.datasetItem.isNegative, true)
  assert.deepEqual(result.payload.datasetItem.annotations, [])

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}/promote`, {
    method: 'POST', body: { datasetVersionId: datasetId },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.idempotent, true)

  result = await readResponse(await api(`/api/review-queue-items/${reviewQueueItemId}`, {
    method: 'PATCH', body: {
      revision: 2, decision: 'TKx1', annotations: [{ className: 'stikkledning', bbox: tkBox }],
      reviewerNote: 'Forsøk på endring etter promotering.',
    },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /promotert.*låst/i)

  result = await readResponse(await api(`/api/datasets/${datasetId}/items`, {
    method: 'POST', body: {
      clientEntryId: 'ZAP-TEST-001', imageFileId: reviewImageFileId, inspectionGroup: '#AM-TEST-REVIEW',
      sourceImagePath: 'zapit/ZAP-TEST-001.jpg', reviewStatus: 'approved', isNegative: false,
      annotations: [{ className: 'stikkledning', bbox: tkBox }],
    },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /promotert fra vurderingskøen/i)

  result = await readResponse(await api(`/api/dataset-items/${promotedDatasetItemId}`, { method: 'DELETE' }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /promotert fra vurderingskøen/i)

  result = await readResponse(await api(`/api/review-queues/${reviewQueueId}/export`))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.items.length, 2)
  assert.equal(result.payload.items[0].decision, 'TKx1')
  assert.ok(result.payload.items[0].promotedDatasetItemId)
  assert.equal(result.payload.items[1].decision, 'NEGATIVE')
  assert.ok(result.payload.items[1].promotedDatasetItemId)

  result = await readResponse(await api(`/api/datasets/${datasetId}/freeze`, {
    method: 'POST', body: { confirmed: true },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /Minst 20 bokser/)

  result = await readResponse(await api(`/api/datasets/${datasetId}/models`, {
    method: 'POST', body: { name: 'skal-avvises', seed: 42 },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /frosset datasettversjon/)

  result = await readResponse(await api('/api/datasets', {
    method: 'POST',
    body: {
      name: 'Ugyldig direkte frysing', semanticVersion: '2026.08.20-invalid', sourceFingerprint: 'SHA256:INVALID',
      splitSeed: 42, trainingSeed: 42, classMap: { 0: 'stikkledning', 1: 'retningsendring' }, splitManifest: {}, status: 'frozen',
    },
  }))
  assert.equal(result.response.status, 400)

  result = await readResponse(await api('/api/datasets', {
    method: 'POST',
    body: {
      name: 'Duplikatkontroll', semanticVersion: '2026.08.20-duplicate-test', sourceFingerprint: 'mutable:duplicate',
      splitSeed: 42, trainingSeed: 42, classMap: { 0: 'stikkledning', 1: 'retningsendring' }, splitManifest: {}, status: 'draft',
    },
  }))
  assert.equal(result.response.status, 201)
  const duplicateDatasetId = result.payload.dataset.id
  const duplicateDigest = createHash('sha256').update('same-image').digest('hex').toUpperCase()
  const insertDuplicate = app.db.prepare(`
    INSERT INTO dataset_items
      (id, dataset_version_id, client_entry_id, inspection_group, source_image_path, image_sha256,
       is_negative, review_status, annotations_json, created_at)
    VALUES (?, ?, ?, 'AM-DUPLICATE', ?, ?, 0, 'approved', ?, '2026-08-20T12:00:00.000Z')
  `)
  const duplicateAnnotation = JSON.stringify([{ className: 'stikkledning', bbox: { cx: 0.5, cy: 0.5, w: 0.2, h: 0.2 } }])
  insertDuplicate.run('DUPLICATE-001', duplicateDatasetId, 'DUPLICATE-001', 'images/duplicate-1.jpg', duplicateDigest, duplicateAnnotation)
  insertDuplicate.run('DUPLICATE-002', duplicateDatasetId, 'DUPLICATE-002', 'images/duplicate-2.jpg', duplicateDigest, duplicateAnnotation)

  result = await readResponse(await api(`/api/datasets/${duplicateDatasetId}/freeze`, {
    method: 'POST', body: { confirmed: true },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /identiske bilder/)

  const freezeSeed = 20260820
  result = await readResponse(await api('/api/datasets', {
    method: 'POST',
    body: {
      name: 'Kontrollert TK/RE-fasit', semanticVersion: '2026.08.20-freeze-test', sourceFingerprint: 'mutable:test',
      splitSeed: freezeSeed, trainingSeed: 42, classMap: { 0: 'stikkledning', 1: 'retningsendring' }, splitManifest: {}, status: 'draft',
    },
  }))
  assert.equal(result.response.status, 201)
  const frozenDatasetId = result.payload.dataset.id
  assert.equal(result.payload.dataset.taxonomyVersion, 'fp-tk-re-v1')
  const insertDatasetFile = app.db.prepare(`
    INSERT INTO files
      (id, owner_user_id, kind, original_name, stored_name, content_type, byte_size, sha256, created_at)
    VALUES (?, ?, 'dataset_image', ?, ?, 'image/jpeg', ?, ?, ?)
  `)
  const insertDatasetItem = app.db.prepare(`
    INSERT INTO dataset_items
      (id, dataset_version_id, image_file_id, client_entry_id, inspection_group, source_image_path,
       source_label_path, image_sha256, split, is_negative, review_status, annotations_json, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 'approved', ?, ?)
  `)
  let seededItemIndex = 0
  let tamperFilePath = ''
  let tamperOriginalBytes = null
  for (const split of ['train', 'val', 'test']) {
    for (const group of inspectionGroupsForSplit(split, freezeSeed, 7)) {
      for (const kind of ['stikkledning', 'retningsendring', 'normal']) {
        seededItemIndex += 1
        const id = `FREEZE-ITEM-${String(seededItemIndex).padStart(3, '0')}`
        const isNegative = kind === 'normal'
        const annotations = isNegative ? [] : [{ className: kind, bbox: { cx: 0.5, cy: 0.5, w: 0.2, h: 0.2 } }]
        const imageBytes = Buffer.from(`${group}:${kind}`)
        const digest = createHash('sha256').update(imageBytes).digest('hex').toUpperCase()
        const fileId = `FREEZE-FILE-${String(seededItemIndex).padStart(3, '0')}`
        const storedName = `${fileId}.jpg`
        await writeFile(join(root, 'uploads', storedName), imageBytes)
        if (!tamperFilePath) {
          tamperFilePath = join(root, 'uploads', storedName)
          tamperOriginalBytes = imageBytes
        }
        insertDatasetFile.run(fileId, adminUserId, `${id}.jpg`, storedName, imageBytes.length, digest, '2026-08-20T12:00:00.000Z')
        insertDatasetItem.run(
          id, frozenDatasetId, fileId, id, group, `images/${id}.jpg`, isNegative ? '' : `labels/${id}.txt`,
          digest, isNegative ? 1 : 0, JSON.stringify(annotations), '2026-08-20T12:00:00.000Z',
        )
      }
    }
  }
  assert.equal(seededItemIndex, 63)

  await writeFile(tamperFilePath, Buffer.alloc(tamperOriginalBytes.length, 88))
  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/freeze`, {
    method: 'POST', body: { confirmed: true },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /endrede bytes på disk/i)
  await writeFile(tamperFilePath, tamperOriginalBytes)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/freeze`, {
    method: 'POST', body: { confirmed: true },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.dataset.status, 'frozen')
  assert.match(result.payload.dataset.sourceFingerprint, /^SHA256:[A-F0-9]{64}$/)
  const frozenFingerprint = result.payload.dataset.sourceFingerprint
  assert.equal(result.payload.manifest.taxonomyVersion, 'fp-tk-re-v1')
  assert.deepEqual(result.payload.manifest.operationalAggregates, { FP: ['stikkledning', 'retningsendring'] })
  assert.deepEqual(result.payload.manifest.classCounts, { stikkledning: 21, retningsendring: 21 })
  assert.equal(result.payload.manifest.confirmedNegatives, 21)
  for (const split of ['train', 'val', 'test']) {
    assert.deepEqual(result.payload.manifest.splits[split], {
      images: 21, groups: 7, negatives: 7, classes: { stikkledning: 7, retningsendring: 7 },
    })
  }

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/items`))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.items.length, 63)
  assert.ok(result.payload.items.every(item => item.split === splitForTest(item.inspectionGroup, freezeSeed)))
  const frozenItemId = result.payload.items[0].id

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/items`, { method: 'POST', body: {} }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /frosset datasett/)

  result = await readResponse(await api(`/api/dataset-items/${frozenItemId}`, { method: 'DELETE' }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /frosset datasett/)

  const modelWeightsBytes = Buffer.from('synthetic-best-pt-checkpoint')
  result = await readResponse(await api('/api/uploads?kind=model&filename=best.pt', {
    method: 'POST', raw: true, body: modelWeightsBytes, headers: { 'content-type': 'application/octet-stream' },
  }))
  assert.equal(result.response.status, 201)
  const weightsFileId = result.payload.file.id

  result = await readResponse(await api('/api/uploads?kind=other&filename=subtype-report.json', {
    method: 'POST', raw: true, body: Buffer.from('{"TK":"0/6","groups":4}'), headers: { 'content-type': 'application/json' },
  }))
  assert.equal(result.response.status, 201)
  const subtypeReportFileId = result.payload.file.id

  result = await readResponse(await api('/api/uploads?kind=other&filename=tk-miss-visual-report.zip', {
    method: 'POST', raw: true, body: Buffer.from('synthetic visual TK miss report'), headers: { 'content-type': 'application/zip' },
  }))
  assert.equal(result.response.status, 201)
  const visualMissReportFileId = result.payload.file.id

  const modelRegistration = {
    name: 'baseline-epoke-38', seed: 42, bestEpoch: 38, validationThreshold: 0.15784055,
    taxonomyVersion: 'fp-tk-re-v1', classMap: { 0: 'stikkledning', 1: 'retningsendring' },
    weightsFileId, subtypeReportFileId, visualMissReportFileId,
    thresholdSelection: { split: 'validation', frozen: true, diagnosticThreshold: 0.001, diagnosticOnly: true },
    subtypeEvaluation: {
      groupsEvaluated: 4,
      classes: { TK: { matches: 0, groundTruth: 6 }, RE: { matches: 10, groundTruth: 25 } },
    },
    visualMissAnalysis: noResponseMissAnalysis({ count: 6 }),
    metrics: { officialMeasurement: true },
    environment: { gpu: 'test-gpu', cuda: 'test-cuda', pytorch: 'test-pytorch', ultralytics: 'test-ultralytics' },
    status: 'baseline',
  }

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, seed: 43 },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /treningsseed/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, classMap: { 0: 'retningsendring', 1: 'stikkledning' } },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /klassekart/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, environment: { ...modelRegistration.environment, cuda: '' } },
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /cuda/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, thresholdSelection: { ...modelRegistration.thresholdSelection, split: 'test' } },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /validering/i)

  const { visualMissAnalysis: omittedMissAnalysis, ...registrationWithoutMissAnalysis } = modelRegistration
  assert.ok(omittedMissAnalysis)
  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: registrationWithoutMissAnalysis,
  }))
  assert.equal(result.response.status, 400)
  assert.match(result.payload.error, /strukturerte visuelle missanalysen/i)

  const impossiblePredictionCounts = noResponseMissAnalysis({ count: 6 })
  impossiblePredictionCounts.cases[0].officialPredictions = 1
  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, visualMissAnalysis: impossiblePredictionCounts },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /flere prediksjoner ved offisiell terskel/i)

  const weightsFile = app.db.prepare('SELECT stored_name FROM files WHERE id=?').get(weightsFileId)
  const weightsPath = join(root, 'uploads', weightsFile.stored_name)
  await writeFile(weightsPath, Buffer.alloc(modelWeightsBytes.length, 88))
  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: modelRegistration,
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /endrede bytes på disk/i)
  await writeFile(weightsPath, modelWeightsBytes)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: modelRegistration,
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.model.bestEpoch, 38)
  assert.equal(result.payload.model.validationThreshold, 0.15784055)
  assert.equal(result.payload.model.artifactManifest.dataset.fingerprint, frozenFingerprint)
  assert.equal(result.payload.model.artifactManifest.dataset.splitSeed, freezeSeed)
  assert.equal(result.payload.model.artifactManifest.dataset.trainingSeed, 42)
  assert.equal(result.payload.model.artifactManifest.checkpoint.filename, 'best.pt')
  assert.equal(result.payload.model.artifactManifest.evaluation.subtypeEvaluation.classes.TK.matches, 0)
  assert.equal(result.payload.model.artifactManifest.evaluation.subtypeEvaluation.classes.TK.groundTruth, 6)
  assert.equal(result.payload.model.artifactManifest.evaluation.subtypeEvaluation.groupsEvaluated, 4)
  assert.equal(result.payload.model.artifactManifest.evaluation.visualMissAnalysis.cases.length, 6)
  assert.ok(result.payload.model.artifactManifest.evaluation.visualMissAnalysis.cases
    .every(item => item.classification === 'no_response'))
  const baselineModelId = result.payload.model.id

  const activationReview = {
    subtypeReportApproved: true,
    visualMissReportApproved: true,
    validationThresholdApproved: true,
    deploymentApproved: true,
    operatorNotes: 'Subtype- og missrapport kontrollert av testoperatør.',
  }
  result = await readResponse(await api(`/api/models/${baselineModelId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /bare en kandidatmodell/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...modelRegistration, name: 'kollapset-kandidat', status: 'candidate' },
  }))
  assert.equal(result.response.status, 201)
  const collapsedCandidateId = result.payload.model.id
  result = await readResponse(await api(`/api/models/${collapsedCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /subtype-kollaps for TK/i)

  const approvedCandidateRegistration = {
    ...modelRegistration,
    name: 'godkjennbar-kandidat',
    status: 'candidate',
    subtypeEvaluation: {
      groupsEvaluated: 4,
      classes: { TK: { matches: 4, groundTruth: 6 }, RE: { matches: 18, groundTruth: 25 } },
    },
    visualMissAnalysis: noResponseMissAnalysis({ count: 2 }),
  }

  const evaluatorProblemAnalysis = noResponseMissAnalysis({ count: 2 })
  evaluatorProblemAnalysis.cases[0] = {
    ...evaluatorProblemAnalysis.cases[0],
    classification: 'evaluator_error',
    officialPredictions: 1,
    diagnosticPredictions: 1,
    nearestPrediction: { confidence: 0.8, iou: 0.75 },
  }
  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST',
    body: {
      ...approvedCandidateRegistration,
      name: 'kandidat-med-evaluatorfeil',
      visualMissAnalysis: evaluatorProblemAnalysis,
    },
  }))
  assert.equal(result.response.status, 201)
  const evaluatorProblemCandidateId = result.payload.model.id
  result = await readResponse(await api(`/api/models/${evaluatorProblemCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /Evaluatorfeil eller fasitproblem/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: approvedCandidateRegistration,
  }))
  assert.equal(result.response.status, 201)
  const approvedCandidateId = result.payload.model.id

  result = await readResponse(await api(`/api/models/${approvedCandidateId}/activate`, {
    method: 'POST', body: { review: { ...activationReview, visualMissReportApproved: false } },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /eksplisitt godkjenning/i)

  result = await readResponse(await api('/api/auth/logout', { method: 'POST', body: {} }))
  assert.equal(result.response.status, 200)
  result = await readResponse(await api('/api/auth/login', {
    method: 'POST', body: { email: 'inspektor@example.no', password: 'InspektorTest123!' },
  }))
  assert.equal(result.response.status, 200)
  result = await readResponse(await api(`/api/models/${approvedCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 403)
  result = await readResponse(await api('/api/auth/logout', { method: 'POST', body: {} }))
  assert.equal(result.response.status, 200)
  result = await readResponse(await api('/api/auth/login', {
    method: 'POST', body: { email: 'admin@example.no', password: 'SikkerTest123!' },
  }))
  assert.equal(result.response.status, 200)

  const subtypeReportStoredName = app.db.prepare('SELECT stored_name FROM files WHERE id=?').get(subtypeReportFileId).stored_name
  const subtypeReportPath = join(root, 'uploads', subtypeReportStoredName)
  const subtypeReportBytes = await readFile(subtypeReportPath)
  await writeFile(subtypeReportPath, Buffer.from('tampered subtype report'))
  result = await readResponse(await api(`/api/models/${approvedCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /endrede bytes på disk/i)
  await writeFile(subtypeReportPath, subtypeReportBytes)

  result = await readResponse(await api(`/api/models/${approvedCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.model.operationalActivation.status, 'active')
  assert.equal(result.payload.model.operationalActivation.weightsSha256, createHash('sha256').update(modelWeightsBytes).digest('hex').toUpperCase())
  assert.equal(result.payload.deployment.restartRequired, true)
  const deployedWeights = await readFile(join(operationalModelDir, 'best.pt'))
  assert.deepEqual(deployedWeights, modelWeightsBytes)
  const deployedContractBytes = await readFile(join(operationalModelDir, 'model_contract.json'))
  assert.equal(createHash('sha256').update(deployedContractBytes).digest('hex').toUpperCase(), result.payload.deployment.contractSha256)
  const deployedContract = JSON.parse(deployedContractBytes.toString('utf8'))
  assert.equal(deployedContract.schemaVersion, 1)
  assert.equal(deployedContract.status, 'approved')
  assert.equal(deployedContract.model.id, approvedCandidateId)
  assert.equal(deployedContract.model.datasetFingerprint, frozenFingerprint)
  assert.deepEqual(deployedContract.model.classMap, { 0: 'stikkledning', 1: 'retningsendring' })
  assert.equal(deployedContract.inference.validationThreshold, 0.15784055)
  assert.deepEqual(deployedContract.inference.operationalAggregates, { FP: ['stikkledning', 'retningsendring'] })
  assert.equal(deployedContract.inference.thresholdSelection.split, 'validation')
  assert.equal(deployedContract.inference.thresholdSelection.diagnosticOnly, true)
  assert.equal(deployedContract.evidence.subtypeEvaluation.classes.TK.matches, 4)
  assert.equal(deployedContract.evidence.visualMissAnalysis.cases.length, 2)
  assert.equal(deployedContract.evidence.visualMissAnalysis.officialThreshold, 0.15784055)
  assert.equal(deployedContract.evidence.visualMissAnalysis.diagnosticThreshold, 0.001)
  assert.equal(deployedContract.approval.review.operatorNotes, activationReview.operatorNotes)

  result = await readResponse(await api('/api/models/active'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.model.id, approvedCandidateId)
  result = await readResponse(await api(`/api/models/${approvedCandidateId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /allerede operasjonelt aktiv/i)

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.models.length, 4)
  const listedApprovedCandidate = result.payload.models.find(model => model.id === approvedCandidateId)
  assert.equal(listedApprovedCandidate.weightsFileId, weightsFileId)
  assert.equal(listedApprovedCandidate.subtypeReportFileId, subtypeReportFileId)
  assert.equal(listedApprovedCandidate.visualMissReportFileId, visualMissReportFileId)
  assert.equal(listedApprovedCandidate.operationalActivation.status, 'active')

  result = await readResponse(await api(`/api/datasets/${frozenDatasetId}/models`, {
    method: 'POST', body: { ...approvedCandidateRegistration, name: 'godkjennbar-erstatningskandidat' },
  }))
  assert.equal(result.response.status, 201)
  const replacementCandidateId = result.payload.model.id
  const replacementReview = { ...activationReview, operatorNotes: 'Kontrollert erstatning av tidligere operasjonell modell.' }
  result = await readResponse(await api(`/api/models/${replacementCandidateId}/activate`, {
    method: 'POST', body: { review: replacementReview },
  }))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.model.id, replacementCandidateId)
  assert.equal(result.payload.model.operationalActivation.backupManifest.previousWeights.sha256,
    createHash('sha256').update(modelWeightsBytes).digest('hex').toUpperCase())
  assert.equal(result.payload.model.operationalActivation.backupManifest.previousContract.sha256,
    createHash('sha256').update(deployedContractBytes).digest('hex').toUpperCase())
  const backupNames = await readdir(join(operationalModelDir, 'model_backups'))
  assert.equal(backupNames.length, 2)
  assert.ok(backupNames.includes(result.payload.model.operationalActivation.backupManifest.previousWeights.fileName))
  assert.ok(backupNames.includes(result.payload.model.operationalActivation.backupManifest.previousContract.fileName))
  const retiredActivation = app.db.prepare('SELECT status, retired_at FROM operational_model_activations WHERE model_version_id=?').get(approvedCandidateId)
  assert.equal(retiredActivation.status, 'retired')
  assert.match(retiredActivation.retired_at, /^\d{4}-\d{2}-\d{2}T/)
  result = await readResponse(await api('/api/models/active'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.model.id, replacementCandidateId)

  const multiClassFingerprint = `SHA256:${'B'.repeat(64)}`
  app.db.prepare("UPDATE dataset_versions SET status='frozen', source_fingerprint=?, split_manifest_json=? WHERE id=?")
    .run(multiClassFingerprint, JSON.stringify({
      splitSeed: 42,
      trainingSeed: 42,
      taxonomyVersion: 'pipe-findings-v2-draft',
      classMap: { 0: 'stikkledning', 1: 'retningsendring', 2: 'rorbrudd', 3: 'skjot_forsk' },
      evaluationKeyByClass: { stikkledning: 'TK', retningsendring: 'RE', rorbrudd: 'RB', skjot_forsk: 'FS' },
      operationalAggregates: { FP: ['stikkledning', 'retningsendring'] },
      freezePolicy: {
        minBoxesPerClass: 20, maxClassRatio: 3, minConfirmedNegatives: 20,
        requireEveryClassInEverySplit: true, requireNegativesInEverySplit: true,
      },
    }), multiClassDatasetId)
  const multiClassRegistration = {
    ...modelRegistration,
    name: 'v2-kontrakttest',
    status: 'candidate',
    taxonomyVersion: 'pipe-findings-v2-draft',
    classMap: { 0: 'stikkledning', 1: 'retningsendring', 2: 'rorbrudd', 3: 'skjot_forsk' },
    subtypeEvaluation: {
      groupsEvaluated: 4,
      classes: {
        TK: { matches: 1, groundTruth: 2 }, RE: { matches: 2, groundTruth: 3 },
        RB: { matches: 3, groundTruth: 4 }, FS: { matches: 4, groundTruth: 5 },
      },
    },
    visualMissAnalysis: noResponseMissAnalysis({ count: 1 }),
  }
  result = await readResponse(await api(`/api/datasets/${multiClassDatasetId}/models`, {
    method: 'POST', body: multiClassRegistration,
  }))
  assert.equal(result.response.status, 201)
  assert.equal(result.payload.model.taxonomyVersion, 'pipe-findings-v2-draft')
  assert.equal(result.payload.model.artifactManifest.dataset.fingerprint, multiClassFingerprint)
  assert.deepEqual(result.payload.model.artifactManifest.dataset.operationalAggregates, { FP: ['stikkledning', 'retningsendring'] })
  assert.equal(result.payload.model.artifactManifest.evaluation.subtypeEvaluation.classes.RB.groundTruth, 4)
  assert.equal(result.payload.model.artifactManifest.reports.visualMiss.fileId, visualMissReportFileId)
  assert.match(result.payload.model.artifactManifest.reports.visualMiss.sha256, /^[A-F0-9]{64}$/)
  assert.ok(result.payload.model.artifactManifest.reports.visualMiss.byteSize > 0)
  assert.equal(result.payload.model.artifactManifest.reports.visualTkMiss, undefined)
  const multiClassModelId = result.payload.model.id
  result = await readResponse(await api(`/api/models/${multiClassModelId}/activate`, {
    method: 'POST', body: { review: activationReview },
  }))
  assert.equal(result.response.status, 409)
  assert.match(result.payload.error, /utkaststatus/i)

  result = await readResponse(await api('/api/jobs/JOB-TEST-001'))
  assert.equal(result.response.status, 200)
  assert.equal(result.payload.job.segmenter.length, 1)
  assert.equal(result.payload.observations.length, 1)
  assert.equal(result.payload.files.length, 5)
  assert.equal(result.payload.files.filter(file => file.kind === 'report_pdf').length, 3)
  assert.equal(result.payload.reports.length, 3)
  assert.equal(result.payload.reports[0].status, 'approved')
  assert.equal(result.payload.reports[1].status, 'superseded')
  assert.match(result.payload.reports[0].approvedPdfSha256, /^[A-F0-9]{64}$/)

  result = await readResponse(await api('/api/auth/logout', { method: 'POST', body: {} }))
  assert.equal(result.response.status, 200)

  result = await readResponse(await api('/api/auth/me'))
  assert.equal(result.response.status, 401)
})

test('bootstrap-ruten er fjernet, og create-admin nekter når brukere finnes', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-bootstrap-'))
  const dbPath = join(root, 'test.sqlite')
  const app = createAppServer({
    dbPath,
    storageDir: join(root, 'uploads'),
    operationalModelDir: join(root, 'operational-model'),
    allowedOrigins: [ORIGIN],
  })
  try {
    await new Promise((resolve, reject) => {
      app.server.once('error', reject)
      app.server.listen(0, '127.0.0.1', resolve)
    })
    const baseUrl = 'http://127.0.0.1:' + app.server.address().port
    const response = await fetch(baseUrl + '/api/auth/bootstrap', {
      method: 'POST',
      headers: { origin: ORIGIN, 'content-type': 'application/json' },
      body: JSON.stringify({ email: 'x@example.no', fullName: 'X', password: 'SikkerTest123!' }),
    })
    assert.equal(response.status, 404)
    await createFirstAdmin({ dbPath, email: 'a@example.no', fullName: 'A', password: 'SikkerTest123!' })
    await assert.rejects(
      createFirstAdmin({ dbPath, email: 'b@example.no', fullName: 'B', password: 'SikkerTest123!' }),
      /allerede brukere/,
    )
    await assert.rejects(
      createFirstAdmin({ dbPath: join(root, 'ny.sqlite'), email: 'c@example.no', fullName: 'C', password: 'kort' }),
      /minst 12 tegn/,
    )
  } finally {
    await app.close()
    await rm(root, { recursive: true, force: true })
  }
})