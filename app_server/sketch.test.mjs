import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

import { createAppServer } from './server.mjs'
import { createFirstAdmin } from './create-admin.mjs'
import { buildSketchFromJob } from '../src/lib/sketch/autoLayout.js'

const ORIGIN = 'http://localhost:5173'

test('skisse-API: lagring, revisjon, validering og tilgang', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-sketch-'))
  const dbPath = join(root, 'test.sqlite')
  const app = createAppServer({ dbPath, storageDir: join(root, 'uploads'), allowedOrigins: [ORIGIN] })
  await new Promise((resolve, reject) => {
    app.server.once('error', reject)
    app.server.listen(0, '127.0.0.1', resolve)
  })
  const baseUrl = `http://127.0.0.1:${app.server.address().port}`
  t.after(async () => {
    await app.close()
    await rm(root, { recursive: true, force: true })
  })

  const session = () => {
    let cookie = ''
    return async (path, { method = 'GET', body } = {}) => {
      const headers = { origin: ORIGIN }
      if (cookie) headers.cookie = cookie
      if (body !== undefined) headers['content-type'] = 'application/json'
      const response = await fetch(`${baseUrl}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
      const setCookie = response.headers.get('set-cookie')
      if (setCookie) cookie = setCookie.split(';', 1)[0]
      const text = await response.text()
      return { status: response.status, payload: text ? JSON.parse(text) : null }
    }
  }

  await createFirstAdmin({ dbPath, email: 'admin@example.no', fullName: 'Admin', password: 'SikkerTest123!' })
  const admin = session()
  assert.equal((await admin('/api/auth/login', { method: 'POST', body: { email: 'admin@example.no', password: 'SikkerTest123!' } })).status, 200)
  assert.equal((await admin('/api/users', { method: 'POST', body: { email: 'annen@example.no', fullName: 'Annen', role: 'inspector', password: 'SikkerTest123!' } })).status, 201)

  const job = (await admin('/api/jobs', { method: 'POST', body: { id: 'JOB-SKISSE', addr: 'Testveien 1', dato: '2026-12-18' } })).payload.job
  assert.equal(job.id, 'JOB-SKISSE')

  let result = await admin('/api/jobs/JOB-SKISSE/sketch')
  assert.equal(result.status, 200)
  assert.equal(result.payload.sketch, null)

  const { sketch } = buildSketchFromJob({
    id: 'JOB-SKISSE',
    segmenter: [{ id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 12, obs: [{ id: 'o1', status: 'confirmed', kode: 'LCA', avstand: 4, klokke: '3' }] }],
  }, { now: '2026-12-18T08:00:00.000Z' })

  result = await admin('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch } })
  assert.equal(result.status, 200)
  assert.equal(result.payload.sketch.revision, 1)
  assert.match(result.payload.sketch.sha256, /^[0-9A-F]{64}$/)
  assert.deepEqual(result.payload.sketch.data, sketch)

  result = await admin('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch: { ...sketch, updatedAt: '2026-12-18T08:05:00.000Z' } } })
  assert.equal(result.payload.sketch.revision, 2)

  result = await admin('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch, baseRevision: 1 } })
  assert.equal(result.status, 409, 'utdatert baseRevision avvises')

  result = await admin('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch: { ...sketch, elements: [{ id: 'x', type: 'ror', points: [] }] } } })
  assert.equal(result.status, 400)
  assert.ok(result.payload.details.some(detail => detail.includes('minst to punkter')))

  result = await admin('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch: { ...sketch, jobId: 'ANNEN' } } })
  assert.equal(result.status, 400)

  result = await admin('/api/jobs/JOB-SKISSE/sketch')
  assert.equal(result.payload.sketch.revision, 2)
  assert.equal(result.payload.sketch.data.updatedAt, '2026-12-18T08:05:00.000Z')

  const other = session()
  assert.equal((await other('/api/auth/login', { method: 'POST', body: { email: 'annen@example.no', password: 'SikkerTest123!' } })).status, 200)
  assert.equal((await other('/api/jobs/JOB-SKISSE/sketch')).status, 403)
  assert.equal((await other('/api/jobs/JOB-SKISSE/sketch', { method: 'PUT', body: { sketch } })).status, 403)

  const anonymous = session()
  assert.equal((await anonymous('/api/jobs/JOB-SKISSE/sketch')).status, 401)
})
