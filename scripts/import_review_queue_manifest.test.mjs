import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

import { createAppServer } from '../app_server/server.mjs'
import { createFirstAdmin } from '../app_server/create-admin.mjs'
import { commitManifest, prepareManifest } from './import_review_queue_manifest.mjs'

const ORIGIN = 'http://localhost:5173'

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex').toUpperCase()
}

async function writeJson(path, value) {
  await writeFile(path, `${JSON.stringify(value, null, 2)}\n`, 'utf8')
}

async function makeFixture(root) {
  const imageRoot = join(root, 'images')
  await mkdir(imageRoot, { recursive: true })
  const csvBytes = Buffer.from('review_id,decision\nZAP-0001,PENDING\nZAP-0002,TKx1\n', 'utf8')
  const imageA = Buffer.from('manifest-test-image-a')
  const imageB = Buffer.from('manifest-test-image-b')
  const csvPath = join(root, 'source.csv')
  const imageAPath = join(imageRoot, 'a.jpg')
  const imageBPath = join(imageRoot, 'b.jpg')
  await writeFile(csvPath, csvBytes)
  await writeFile(imageAPath, imageA)
  await writeFile(imageBPath, imageB)

  const raw = {
    schemaVersion: 1,
    queueVersion: 'zapit_manifest_test_v1',
    sourceCsvPath: 'source.csv',
    sourceCsvSha256: sha256(csvBytes),
    imageRoot: 'images',
    items: [
      {
        reviewId: 'ZAP-0001',
        inspectionGroup: '#AM0001',
        observationBundle: '#AM0001::A',
        sourceImagePath: 'images/a.jpg',
        sourceImageSha256: sha256(imageA),
        allowedDecisions: ['TKx1', 'TKx2', 'REx1', 'EXCLUDE'],
        boxRule: 'Marker bare selve tilkoblingspunktet.',
        decision: 'PENDING',
        suggestedDecision: 'TKx1',
        annotations: [],
        reviewerNote: '',
      },
      {
        reviewId: 'ZAP-0002',
        inspectionGroup: '#AM0002',
        observationBundle: '#AM0002::B',
        sourceImagePath: 'images/b.jpg',
        sourceImageSha256: sha256(imageB),
        allowedDecisions: ['TKx1', 'REx1', 'EXCLUDE'],
        boxRule: 'Én tett TK-boks rundt tilkoblingspunktet.',
        decision: 'TKx1',
        annotations: [{ className: 'stikkledning', bbox: { cx: 0.4, cy: 0.35, w: 0.16, h: 0.13 } }],
        reviewerNote: 'Kontrollert fasit.',
      },
    ],
  }
  const manifestPath = join(root, 'manifest.json')
  await writeJson(manifestPath, raw)
  return { raw, manifestPath, csvPath, imageRoot, imageAPath, imageBPath }
}

test('prepareManifest verifiserer identitet, stigrense, hash, tellinger og boksregler', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'ri-manifest-unit-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const fixture = await makeFixture(root)

  const manifest = await prepareManifest(fixture.manifestPath)
  assert.equal(manifest.queueVersion, 'zapit_manifest_test_v1')
  assert.equal(manifest.sourceCsvPath, fixture.csvPath)
  assert.equal(manifest.imageRoot, fixture.imageRoot)
  assert.deepEqual(manifest.counts, {
    itemCount: 2,
    pendingCount: 1,
    inspectionGroupCount: 2,
    observationBundleCount: 2,
  })
  assert.equal(manifest.items[1].annotations[0].className, 'stikkledning')
  assert.equal(manifest.items[0].suggestedDecision, 'TKx1')

  const duplicate = structuredClone(fixture.raw)
  duplicate.items[1].sourceImageSha256 = duplicate.items[0].sourceImageSha256
  const duplicatePath = join(root, 'manifest-duplicate.json')
  await writeJson(duplicatePath, duplicate)
  await assert.rejects(() => prepareManifest(duplicatePath), /samme bildefingeravtrykk/i)

  const outsideBytes = Buffer.from('outside-image')
  const outsidePath = join(root, 'outside.jpg')
  await writeFile(outsidePath, outsideBytes)
  const outside = structuredClone(fixture.raw)
  outside.items[0].sourceImagePath = 'outside.jpg'
  outside.items[0].sourceImageSha256 = sha256(outsideBytes)
  const outsideManifestPath = join(root, 'manifest-outside.json')
  await writeJson(outsideManifestPath, outside)
  await assert.rejects(() => prepareManifest(outsideManifestPath), /utenfor imageRoot/i)

  const wrongHash = structuredClone(fixture.raw)
  wrongHash.items[0].sourceImageSha256 = '0'.repeat(64)
  const wrongHashPath = join(root, 'manifest-wrong-hash.json')
  await writeJson(wrongHashPath, wrongHash)
  await assert.rejects(() => prepareManifest(wrongHashPath), /annen SHA-256/i)

  const wrongBoxCount = structuredClone(fixture.raw)
  wrongBoxCount.items[1].annotations = []
  const wrongBoxCountPath = join(root, 'manifest-wrong-box-count.json')
  await writeJson(wrongBoxCountPath, wrongBoxCount)
  await assert.rejects(() => prepareManifest(wrongBoxCountPath), /TKx1 krever nøyaktig én TK-boks/i)

  const oversizedBox = structuredClone(fixture.raw)
  oversizedBox.items[1].annotations[0].bbox = { cx: 0.5, cy: 0.5, w: 0.95, h: 0.2 }
  const oversizedBoxPath = join(root, 'manifest-oversized-box.json')
  await writeJson(oversizedBoxPath, oversizedBox)
  await assert.rejects(() => prepareManifest(oversizedBoxPath), /urimelig stort område/i)

  const pendingWithBox = structuredClone(fixture.raw)
  pendingWithBox.items[0].annotations = [{ className: 'stikkledning', bbox: { cx: 0.4, cy: 0.35, w: 0.16, h: 0.13 } }]
  const pendingWithBoxPath = join(root, 'manifest-pending-with-box.json')
  await writeJson(pendingWithBoxPath, pendingWithBox)
  await assert.rejects(() => prepareManifest(pendingWithBoxPath), /PENDING kan ikke ha fasitbokser/i)

  const invalidSuggestion = structuredClone(fixture.raw)
  invalidSuggestion.items[0].suggestedDecision = 'REx1'
  invalidSuggestion.items[0].allowedDecisions = ['TKx1', 'EXCLUDE']
  const invalidSuggestionPath = join(root, 'manifest-invalid-suggestion.json')
  await writeJson(invalidSuggestionPath, invalidSuggestion)
  await assert.rejects(() => prepareManifest(invalidSuggestionPath), /suggestedDecision er ugyldig eller ikke tillatt/i)

  const negative = structuredClone(fixture.raw)
  negative.items[0].allowedDecisions = ['TKx1', 'REx1', 'NEGATIVE', 'EXCLUDE']
  negative.items[0].decision = 'NEGATIVE'
  negative.items[0].suggestedDecision = ''
  negative.items[0].annotations = []
  const negativePath = join(root, 'manifest-negative.json')
  await writeJson(negativePath, negative)
  const preparedNegative = await prepareManifest(negativePath)
  assert.equal(preparedNegative.items[0].decision, 'NEGATIVE')
  assert.deepEqual(preparedNegative.items[0].annotations, [])

  const negativeWithBox = structuredClone(negative)
  negativeWithBox.items[0].annotations = [{ className: 'stikkledning', bbox: { cx: 0.4, cy: 0.35, w: 0.16, h: 0.13 } }]
  const negativeWithBoxPath = join(root, 'manifest-negative-with-box.json')
  await writeJson(negativeWithBoxPath, negativeWithBox)
  await assert.rejects(() => prepareManifest(negativeWithBoxPath), /NEGATIVE kan ikke ha positive fasitbokser/i)
})

test('commitManifest gjenopptar delimport, dedupliserer bilder og er idempotent etter cutover', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'ri-manifest-e2e-'))
  const fixture = await makeFixture(root)
  Object.assign(fixture.raw.items[0], {
    videoId: 'V-0000000000000001', videoSha256: 'a'.repeat(64), videoLinkStatus: 'tvetydig',
    videoLinkNotes: 'flere_videoer_uklart_valg', reportGroup: 'RPT-001',
  })
  await writeJson(fixture.manifestPath, fixture.raw)
  const unknownBytes = Buffer.from('unmapped-report-image')
  const unknownPath = join(fixture.imageRoot, 'c.jpg')
  await writeFile(unknownPath, unknownBytes)
  const csvBytes = Buffer.concat([await readFile(fixture.csvPath), Buffer.from('RTK-0001,PENDING\n')])
  await writeFile(fixture.csvPath, csvBytes)
  fixture.raw.sourceCsvSha256 = sha256(csvBytes)
  fixture.raw.items.push({...fixture.raw.items[0], reviewId:'RTK-0001', inspectionGroup:'RPT-0003',
    reportGroup:'RPT-0003', videoId:'', videoSha256:'', videoLinkStatus:'ukjent', videoLinkNotes:'',
    observationBundle:'RPT-0003::A', sourceImagePath:'images/c.jpg', sourceImageSha256:sha256(unknownBytes)})
  await writeJson(fixture.manifestPath, fixture.raw)
  const manifest = await prepareManifest(fixture.manifestPath)
  const app = createAppServer({
    dbPath: join(root, 'test.sqlite'),
    storageDir: join(root, 'uploads'),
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

  async function api(path, { method = 'GET', body, raw, contentType } = {}) {
    const headers = { origin: ORIGIN }
    if (cookie) headers.cookie = cookie
    let requestBody
    if (raw !== undefined) {
      requestBody = raw
      headers['content-type'] = contentType || 'application/octet-stream'
    } else if (body !== undefined) {
      requestBody = JSON.stringify(body)
      headers['content-type'] = 'application/json'
    }
    const response = await fetch(`${baseUrl}${path}`, { method, headers, body: requestBody })
    const setCookie = response.headers.get('set-cookie')
    if (setCookie) cookie = setCookie.split(';', 1)[0]
    const payload = (response.headers.get('content-type') || '').includes('application/json') ? await response.json() : null
    assert.equal(response.ok, true, payload?.error || `${method} ${path} feilet med ${response.status}`)
    return payload
  }

  const email = 'manifest@example.no'
  const password = 'SikkerImport123!'
  await createFirstAdmin({ dbPath: join(root, 'test.sqlite'), email, fullName: 'Manifestadministrator', password })
  await api('/api/auth/login', { method: 'POST', body: { email, password } })

  const created = await api('/api/review-queues', {
    method: 'POST',
    body: {
      name: manifest.queueVersion,
      schemaVersion: manifest.schemaVersion,
      sourceName: 'source.csv',
      sourceSha256: manifest.sourceCsvSha256,
    },
  })
  const first = manifest.items[0]
  const firstBytes = await readFile(first.sourceImagePath)
  const uploaded = await api('/api/uploads?kind=dataset_image&filename=a.jpg', {
    method: 'POST', raw: firstBytes, contentType: 'image/jpeg',
  })
  const imported = await api(`/api/review-queues/${encodeURIComponent(created.queue.id)}/items`, {
    method: 'POST', body: { ...first, imageFileId: uploaded.file.id },
  })
  assert.equal(imported.idempotent, false)
  assert.equal(app.db.prepare('SELECT COUNT(*) AS count FROM review_queue_items').get().count, 1)

  const log = []
  const committed = await commitManifest(manifest, {
    appUrl: baseUrl,
    email,
    password,
    logger: message => log.push(message),
  })
  assert.equal(committed.idempotent, false)
  assert.deepEqual(committed.counts, manifest.counts)
  assert.ok(committed.queue.cutoverAt)
  assert.equal(app.db.prepare('SELECT COUNT(*) AS count FROM review_queue_items').get().count, 3)
  assert.equal(app.db.prepare("SELECT COUNT(*) AS count FROM files WHERE kind='dataset_image'").get().count, 3)
  assert.match(log.at(-1), /Cutover fullført/i)

  const exported = await api(`/api/review-queues/${encodeURIComponent(created.queue.id)}/export`)
  assert.equal(exported.items.length, 3)
  assert.deepEqual(exported.items.map(item => item.reviewId).sort(), ['RTK-0001', 'ZAP-0001', 'ZAP-0002'])
  const ambiguous = exported.items.find(item=>item.reviewId==='ZAP-0001')
  const unknown = exported.items.find(item=>item.reviewId==='RTK-0001')
  assert.equal(ambiguous.decision, 'PENDING')
  assert.equal(ambiguous.suggestedDecision, 'TKx1')
  assert.equal(ambiguous.videoId, 'V-0000000000000001')
  assert.equal(ambiguous.videoSha256, 'a'.repeat(64))
  assert.equal(ambiguous.videoLinkStatus, 'tvetydig')
  assert.equal(ambiguous.reportGroup, 'RPT-001')
  assert.equal(exported.items.find(item=>item.reviewId==='ZAP-0002').decision, 'TKx1')

  const secondLog = []
  const repeated = await commitManifest(manifest, {
    appUrl: baseUrl,
    email,
    password,
    logger: message => secondLog.push(message),
  })
  assert.equal(repeated.idempotent, true)
  assert.equal(app.db.prepare('SELECT COUNT(*) AS count FROM review_queue_items').get().count, 3)
  assert.equal(app.db.prepare("SELECT COUNT(*) AS count FROM files WHERE kind='dataset_image'").get().count, 3)
  assert.match(secondLog.at(-1), /allerede importert og kontrollert/i)
  assert.equal(unknown.videoLinkStatus,'ukjent')
  assert.equal(unknown.reportGroup,'RPT-0003')
  assert.equal(unknown.decision,'PENDING')
  await assert.rejects(() => api(`/api/review-queue-items/${unknown.id}`, { method:'PATCH', body:{
    revision:unknown.revision,decision:'TKx1',videoLinkConfirmed:true,
    annotations:[{className:'stikkledning',bbox:{cx:.4,cy:.4,w:.2,h:.2}}]
  }}), /Uavklart videoidentitet/)
  const excluded = await api(`/api/review-queue-items/${unknown.id}`, {method:'PATCH',body:{
    revision:unknown.revision,decision:'EXCLUDE',annotations:[]
  }})
  assert.equal(excluded.item.decision,'EXCLUDE')
  const row = ambiguous
  const update = { revision: row.revision, decision: 'TKx1',
    annotations: [{ className: 'stikkledning', bbox: {cx: .4, cy: .4, w: .2, h: .2} }] }
  await assert.rejects(() => api(`/api/review-queue-items/${row.id}`, { method: 'PATCH', body: update }), /rørstrekk/i)
  const confirmed = await api(`/api/review-queue-items/${row.id}`, { method: 'PATCH',
    body: {...update, videoLinkConfirmed: true} })
  assert.equal(confirmed.item.videoLinkConfirmed, true)
  const { dataset } = await api('/api/datasets', { method: 'POST', body: {
    name: 'syntetisk', semanticVersion: '1.0', sourceFingerprint: 'test', splitSeed: 42,
    trainingSeed: 42, classMap: {'0':'stikkledning','1':'retningsendring'}
  } })
  await assert.rejects(() => api(`/api/review-queue-items/${unknown.id}/promote`, {
    method:'POST',body:{datasetVersionId:dataset.id}
  }), /Uavklart videoidentitet/)
  const promoted = await api(`/api/review-queue-items/${row.id}/promote`, {
    method: 'POST', body: { datasetVersionId: dataset.id } })
  assert.equal(promoted.datasetItem.videoSha256, 'a'.repeat(64))
  assert.equal(promoted.datasetItem.videoLinkConfirmed, true)
  assert.equal(promoted.datasetItem.reportGroup, 'RPT-001')

})
