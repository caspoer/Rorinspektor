import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

import { createAppServer } from '../app_server/server.mjs'
import { commitManifest, prepareManifest } from './import_review_queue_manifest.mjs'

const manifestPath = process.argv[2]
if (!manifestPath) {
  console.error('Bruk: node scripts/accept_review_queue_manifest.mjs <manifest.json>')
  process.exitCode = 2
} else {
  const manifest = await prepareManifest(resolve(manifestPath))
  const artifactRoot = await mkdtemp(join(tmpdir(), 'ri-review-acceptance-'))
  const origin = 'http://localhost:5173'
  const app = createAppServer({
    dbPath: join(artifactRoot, 'acceptance.sqlite'),
    storageDir: join(artifactRoot, 'uploads'),
    allowedOrigins: [origin],
    maxUploadBytes: 512 * 1024 * 1024,
  })
  try {
    await new Promise((accept, reject) => {
      app.server.once('error', reject)
      app.server.listen(0, '127.0.0.1', accept)
    })
    const address = app.server.address()
    const appUrl = `http://127.0.0.1:${address.port}`
    const email = `acceptance-${randomUUID()}@example.invalid`
    const password = `Acceptance-${randomUUID()}!9a`
    const bootstrap = await fetch(`${appUrl}/api/auth/bootstrap`, {
      method: 'POST',
      headers: { origin, 'content-type': 'application/json' },
      body: JSON.stringify({ email, fullName: 'Isolert manifestakseptanse', password }),
    })
    assert.equal(bootstrap.status, 201, `Bootstrap feilet: ${bootstrap.status} ${await bootstrap.text()}`)

    const logs = []
    const result = await commitManifest(manifest, {
      appUrl,
      email,
      password,
      logger: message => logs.push(message),
    })
    assert.equal(result.idempotent, false)
    assert.ok(result.queue.cutoverAt)
    assert.deepEqual(result.counts, manifest.counts)

    const dbCounts = app.db.prepare(`SELECT
      COUNT(*) AS item_count,
      SUM(CASE WHEN decision='PENDING' THEN 1 ELSE 0 END) AS pending_count,
      SUM(CASE WHEN suggested_decision<>'' THEN 1 ELSE 0 END) AS suggested_count,
      SUM(CASE WHEN decision='EXCLUDE' THEN 1 ELSE 0 END) AS exclude_count,
      SUM(CASE WHEN decision='REx1' THEN 1 ELSE 0 END) AS final_re_count,
      SUM(CASE WHEN decision IN ('TKx1','TKx2') THEN 1 ELSE 0 END) AS final_tk_count
      FROM review_queue_items`).get()
    const normalizedCounts = Object.fromEntries(Object.entries(dbCounts).map(([key, value]) => [key, Number(value)]))
    assert.equal(normalizedCounts.item_count, manifest.counts.itemCount)
    assert.equal(normalizedCounts.pending_count, manifest.counts.pendingCount)
    assert.equal(normalizedCounts.suggested_count, manifest.items.filter(item => item.suggestedDecision).length)

    const queue = app.db.prepare('SELECT source_sha256, cutover_at FROM review_queues').get()
    assert.equal(queue.source_sha256, manifest.sourceCsvSha256)
    assert.ok(queue.cutover_at)

    console.log(JSON.stringify({
      mode: 'isolated-acceptance',
      artifactRoot,
      queueVersion: manifest.queueVersion,
      sourceCsvSha256: manifest.sourceCsvSha256,
      counts: normalizedCounts,
      cutoverAt: queue.cutover_at,
      finalLog: logs.at(-1),
      realDatabaseChanged: false,
    }, null, 2))
  } finally {
    await app.close()
  }
}
