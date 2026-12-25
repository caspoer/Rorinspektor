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
  const reviewQueueItemSql = String(db.prepare("SELECT sql FROM sqlite_master WHERE type='table' AND name='review_queue_items'").get()?.sql || '')
  if (!reviewQueueItemSql.includes("'NEGATIVE'")) {
    db.exec('PRAGMA foreign_keys=OFF')
    try {
      db.exec(`BEGIN IMMEDIATE;
        CREATE TABLE review_queue_items_with_negative (
          id TEXT PRIMARY KEY,
          review_queue_id TEXT NOT NULL REFERENCES review_queues(id) ON DELETE CASCADE,
          review_id TEXT NOT NULL,
          image_file_id TEXT NOT NULL REFERENCES files(id),
          inspection_group TEXT NOT NULL,
          observation_bundle TEXT NOT NULL DEFAULT '',
          source_image_path TEXT NOT NULL,
          source_image_sha256 TEXT NOT NULL,
          allowed_decisions_json TEXT NOT NULL DEFAULT '[]',
          box_rule TEXT NOT NULL DEFAULT '',
          decision TEXT NOT NULL DEFAULT 'PENDING' CHECK (decision IN ('PENDING', 'TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE')),
          suggested_decision TEXT NOT NULL DEFAULT '' CHECK (suggested_decision IN ('', 'TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE')),
          annotations_json TEXT NOT NULL DEFAULT '[]',
          reviewer_note TEXT NOT NULL DEFAULT '',
          reviewed_by_user_id TEXT REFERENCES users(id),
          reviewed_at TEXT,
          revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
          promoted_dataset_item_id TEXT REFERENCES dataset_items(id) ON DELETE SET NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          UNIQUE(review_queue_id, review_id)
        );
        INSERT INTO review_queue_items_with_negative (
          id, review_queue_id, review_id, image_file_id, inspection_group, observation_bundle,
          source_image_path, source_image_sha256, allowed_decisions_json, box_rule, decision,
          suggested_decision, annotations_json, reviewer_note, reviewed_by_user_id, reviewed_at,
          revision, promoted_dataset_item_id, created_at, updated_at
        ) SELECT
          id, review_queue_id, review_id, image_file_id, inspection_group, observation_bundle,
          source_image_path, source_image_sha256, allowed_decisions_json, box_rule, decision,
          suggested_decision, annotations_json, reviewer_note, reviewed_by_user_id, reviewed_at,
          revision, promoted_dataset_item_id, created_at, updated_at
        FROM review_queue_items;
        DROP TABLE review_queue_items;
        ALTER TABLE review_queue_items_with_negative RENAME TO review_queue_items;
        CREATE INDEX idx_review_queue_items_queue_decision ON review_queue_items(review_queue_id, decision);
        CREATE INDEX idx_review_queue_items_group ON review_queue_items(review_queue_id, inspection_group);
        COMMIT;`)
    } catch (error) {
      try { db.exec('ROLLBACK') } catch { /* transaksjonen kan allerede være avsluttet */ }
      throw error
    } finally {
      db.exec('PRAGMA foreign_keys=ON')
    }
    const violations = db.prepare('PRAGMA foreign_key_check').all()
    if (violations.length) throw new Error('Migrering av vurderingskøens beslutninger brøt databasens fremmednøkler.')
  }
  // Add video provenance after the pre-existing legacy queue migration.
  const videoColumns = {
    video_id: "TEXT NOT NULL DEFAULT ''",
    video_sha256: "TEXT NOT NULL DEFAULT ''",
    video_link_status: "TEXT NOT NULL DEFAULT ''",
    video_link_notes: "TEXT NOT NULL DEFAULT ''",
    report_group: "TEXT NOT NULL DEFAULT ''",
    video_link_confirmed: 'INTEGER NOT NULL DEFAULT 0',
    invalidated_reason: "TEXT NOT NULL DEFAULT ''",
  }
  for (const table of ['dataset_items', 'review_queue_items']) {
    const existingColumns = new Set(db.prepare(`PRAGMA table_info(${table})`).all().map(column => column.name))
    for (const [column, definition] of Object.entries(videoColumns)) {
      if (!existingColumns.has(column)) db.exec(`ALTER TABLE ${table} ADD COLUMN ${column} ${definition}`)
    }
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
