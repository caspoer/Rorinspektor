import { DatabaseSync } from 'node:sqlite'
import { mkdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))

export function openDatabase(dbPath) {
  const resolved = resolve(dbPath)
  mkdirSync(dirname(resolved), { recursive: true })
  const db = new DatabaseSync(resolved)
  db.exec(readFileSync(resolve(here, 'schema.sql'), 'utf8'))
  const datasetColumns = new Set(db.prepare('PRAGMA table_info(dataset_items)').all().map(column => column.name))
  if (!datasetColumns.has('image_file_id')) db.exec('ALTER TABLE dataset_items ADD COLUMN image_file_id TEXT REFERENCES files(id) ON DELETE SET NULL')
  if (!datasetColumns.has('client_entry_id')) db.exec("ALTER TABLE dataset_items ADD COLUMN client_entry_id TEXT NOT NULL DEFAULT ''")
  db.exec('CREATE UNIQUE INDEX IF NOT EXISTS idx_dataset_items_version_client ON dataset_items(dataset_version_id, client_entry_id) WHERE client_entry_id <> \'\'')
  const datasetVersionColumns = new Set(db.prepare('PRAGMA table_info(dataset_versions)').all().map(column => column.name))
  if (!datasetVersionColumns.has('taxonomy_version')) db.exec("ALTER TABLE dataset_versions ADD COLUMN taxonomy_version TEXT NOT NULL DEFAULT 'fp-tk-re-v1'")
  if (!datasetVersionColumns.has('training_seed')) db.exec('ALTER TABLE dataset_versions ADD COLUMN training_seed INTEGER NOT NULL DEFAULT 42')
  const modelVersionColumns = new Set(db.prepare('PRAGMA table_info(model_versions)').all().map(column => column.name))
  const modelVersionMigrations = {
    subtype_report_file_id: 'TEXT REFERENCES files(id) ON DELETE SET NULL',
    visual_miss_report_file_id: 'TEXT REFERENCES files(id) ON DELETE SET NULL',
    taxonomy_version: "TEXT NOT NULL DEFAULT 'fp-tk-re-v1'",
    artifact_manifest_json: "TEXT NOT NULL DEFAULT '{}'",
  }
  for (const [column, definition] of Object.entries(modelVersionMigrations)) {
    if (!modelVersionColumns.has(column)) db.exec(`ALTER TABLE model_versions ADD COLUMN ${column} ${definition}`)
  }
  const reviewQueueItemColumns = new Set(db.prepare('PRAGMA table_info(review_queue_items)').all().map(column => column.name))
  if (!reviewQueueItemColumns.has('suggested_decision')) {
    db.exec("ALTER TABLE review_queue_items ADD COLUMN suggested_decision TEXT NOT NULL DEFAULT ''")
  }
  const reviewQueueColumns = new Set(db.prepare('PRAGMA table_info(review_queues)').all().map(column => column.name))
  const reviewQueueMigrations = {
    import_backup_name: "TEXT NOT NULL DEFAULT ''",
    import_backup_sha256: "TEXT NOT NULL DEFAULT ''",
    import_backup_size_bytes: 'INTEGER NOT NULL DEFAULT 0',
    import_backup_created_at: "TEXT NOT NULL DEFAULT ''",
    cutover_backup_name: "TEXT NOT NULL DEFAULT ''",
    cutover_backup_sha256: "TEXT NOT NULL DEFAULT ''",
    cutover_backup_size_bytes: 'INTEGER NOT NULL DEFAULT 0',
    cutover_backup_created_at: "TEXT NOT NULL DEFAULT ''",
  }
  for (const [column, definition] of Object.entries(reviewQueueMigrations)) {
    if (!reviewQueueColumns.has(column)) db.exec(`ALTER TABLE review_queues ADD COLUMN ${column} ${definition}`)
  }
  const segmentColumns = new Set(db.prepare('PRAGMA table_info(segments)').all().map(column => column.name))
  const segmentMigrations = {
    inspection_method: "TEXT NOT NULL DEFAULT ''",
    inspection_purpose: "TEXT NOT NULL DEFAULT ''",
    length_reference: "TEXT NOT NULL DEFAULT ''",
    surface_condition: "TEXT NOT NULL DEFAULT ''",
    pipe_shape: "TEXT NOT NULL DEFAULT ''",
    storage_medium: "TEXT NOT NULL DEFAULT ''",
    storage_reference: "TEXT NOT NULL DEFAULT ''",
    general_comment: "TEXT NOT NULL DEFAULT ''",
  }
  for (const [column, definition] of Object.entries(segmentMigrations)) {
    if (!segmentColumns.has(column)) db.exec(`ALTER TABLE segments ADD COLUMN ${column} ${definition}`)
  }
  const reportColumns = new Set(db.prepare('PRAGMA table_info(reports)').all().map(column => column.name))
  const reportMigrations = {
    review_checklist_json: "TEXT NOT NULL DEFAULT '{}'",
    approval_snapshot_sha256: "TEXT NOT NULL DEFAULT ''",
    approved_pdf_sha256: "TEXT NOT NULL DEFAULT ''",
  }
  for (const [column, definition] of Object.entries(reportMigrations)) {
    if (!reportColumns.has(column)) db.exec(`ALTER TABLE reports ADD COLUMN ${column} ${definition}`)
  }
  return db
}

export function nowIso() {
  return new Date().toISOString()
}

export function json(value, fallback) {
  if (value === undefined) return JSON.stringify(fallback)
  return JSON.stringify(value)
}

export function parseJson(value, fallback) {
  if (!value) return fallback
  try { return JSON.parse(value) } catch { return fallback }
}
