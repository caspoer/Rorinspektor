// Local audit/marking of the registered 15 invalid ML-009 candidates.
// Input must be the old, independently identified manifest. No guess by date or prefix.
import { DatabaseSync } from 'node:sqlite'
import { existsSync, readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

const REASON = 'ML-009: ugyldig rapportfoto/funn-kobling; ikke bruk til trening'

export function invalidateCandidates(db, queueId, manifest, commit = false) {
  const items = manifest.items
  if (!Array.isArray(items) || items.length !== 15 || new Set(items.map(i => i.reviewId)).size !== 15) {
    throw new Error('Krever nøyaktig 15 forskjellige review-ID-er fra den gamle, kontrollerte køen.')
  }
  const queue = db.prepare('SELECT source_sha256 FROM review_queues WHERE id=?').get(queueId)
  if (!queue || queue.source_sha256.toUpperCase() !== String(manifest.sourceCsvSha256 || '').toUpperCase()) {
    throw new Error('Køens kilde-CSV-hash stemmer ikke med manifestet.')
  }
  const lookup = db.prepare('SELECT id, source_image_sha256, promoted_dataset_item_id, invalidated_reason FROM review_queue_items WHERE review_queue_id=? AND review_id=?')
  const rows = items.map(item => {
    const row = lookup.get(queueId, item.reviewId)
    if (!row || !/^[a-f0-9]{64}$/i.test(item.sourceImageSha256 || '') || row.source_image_sha256.toUpperCase() !== item.sourceImageSha256.toUpperCase()) {
      throw new Error('Review-ID eller bildefingeravtrykk avviker; ingen markering.')
    }
    return row
  })
  const promoted = rows.filter(row => row.promoted_dataset_item_id)
  if (commit) {
    const queueUpdate = db.prepare("UPDATE review_queue_items SET invalidated_reason=?, revision=revision+1 WHERE id=? AND invalidated_reason=''")
    const datasetUpdate = db.prepare("UPDATE dataset_items SET invalidated_reason=? WHERE id=? AND invalidated_reason=''")
    for (const row of rows) queueUpdate.run(REASON, row.id)
    for (const row of promoted) datasetUpdate.run(REASON, row.promoted_dataset_item_id)
  }
  return { matched: rows.length, promoted: promoted.length, alreadyInvalidated: rows.filter(r => r.invalidated_reason).length, committed: commit }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [dbPath, queueId, manifestPath, flag] = process.argv.slice(2)
  if (!dbPath || !queueId || !manifestPath || (flag && flag !== '--commit')) {
    console.error('Bruk: node scripts/invalidate_ml009_candidates.mjs <db> <queueId> <gammelt manifest.json> [--commit]')
    process.exitCode = 2
  } else if (!existsSync(dbPath)) {
    console.error('Databasefilen finnes ikke.')
    process.exitCode = 1
  } else {
    const commit = flag === '--commit'
    const db = new DatabaseSync(dbPath, { readOnly: !commit })
    try {
      const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
      if (commit) db.exec('BEGIN IMMEDIATE')
      const result = invalidateCandidates(db, queueId, manifest, commit)
      if (commit) db.exec('COMMIT')
      console.log(JSON.stringify(result, null, 2))
    } catch (error) {
      if (commit) try { db.exec('ROLLBACK') } catch { /* no transaction */ }
      console.error(error.message)
      process.exitCode = 1
    } finally { db.close() }
  }
}
