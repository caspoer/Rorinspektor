PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'employee', 'inspector')),
  password_salt TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  owner_user_id TEXT NOT NULL REFERENCES users(id),
  assigned_user_id TEXT REFERENCES users(id),
  oppdrag_nr TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  customer TEXT NOT NULL DEFAULT '',
  contact TEXT NOT NULL DEFAULT '',
  company TEXT NOT NULL DEFAULT '',
  operator_name TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  marking TEXT NOT NULL DEFAULT '',
  present_person TEXT NOT NULL DEFAULT '',
  customer_reference TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  inspection_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'aktiv' CHECK (status IN ('aktiv', 'fullfort', 'sendt', 'arkivert')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS segments (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  name TEXT NOT NULL DEFAULT '',
  from_node TEXT NOT NULL DEFAULT '',
  to_node TEXT NOT NULL DEFAULT '',
  direction TEXT NOT NULL DEFAULT '',
  asset_id TEXT NOT NULL DEFAULT '',
  dimension_mm INTEGER,
  pipe_type TEXT NOT NULL DEFAULT '',
  material TEXT NOT NULL DEFAULT '',
  drainage TEXT NOT NULL DEFAULT '',
  pipe_use TEXT NOT NULL DEFAULT '',
  prework TEXT NOT NULL DEFAULT '',
  camera_type TEXT NOT NULL DEFAULT '',
  length_m REAL,
  speed_mps REAL,
  standard TEXT NOT NULL DEFAULT '',
  inspection_method TEXT NOT NULL DEFAULT '',
  inspection_purpose TEXT NOT NULL DEFAULT '',
  length_reference TEXT NOT NULL DEFAULT '',
  surface_condition TEXT NOT NULL DEFAULT '',
  pipe_shape TEXT NOT NULL DEFAULT '',
  storage_medium TEXT NOT NULL DEFAULT '',
  storage_reference TEXT NOT NULL DEFAULT '',
  general_comment TEXT NOT NULL DEFAULT '',
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
  id TEXT PRIMARY KEY,
  owner_user_id TEXT NOT NULL REFERENCES users(id),
  job_id TEXT REFERENCES jobs(id) ON DELETE CASCADE,
  segment_id TEXT REFERENCES segments(id) ON DELETE SET NULL,
  observation_id TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('video', 'image', 'report_pdf', 'report_docx', 'dataset_image', 'model', 'other')),
  original_name TEXT NOT NULL,
  stored_name TEXT NOT NULL UNIQUE,
  content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
  byte_size INTEGER NOT NULL CHECK (byte_size >= 0),
  sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS observations (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  segment_id TEXT REFERENCES segments(id) ON DELETE CASCADE,
  created_by_user_id TEXT NOT NULL REFERENCES users(id),
  observation_type TEXT NOT NULL,
  code TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL DEFAULT '',
  severity INTEGER CHECK (severity BETWEEN 1 AND 5),
  clock_position TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  distance_m REAL,
  frame_time_s REAL,
  confidence REAL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected')),
  bbox_cx REAL,
  bbox_cy REAL,
  bbox_w REAL,
  bbox_h REAL,
  source_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  created_by_user_id TEXT NOT NULL REFERENCES users(id),
  approved_by_user_id TEXT REFERENCES users(id),
  version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'superseded')),
  standard TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  content_json TEXT NOT NULL DEFAULT '{}',
  pdf_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  docx_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  review_checklist_json TEXT NOT NULL DEFAULT '{}',
  approval_snapshot_sha256 TEXT NOT NULL DEFAULT '',
  approved_pdf_sha256 TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  approved_at TEXT,
  UNIQUE(job_id, version)
);

CREATE TABLE IF NOT EXISTS dataset_versions (
  id TEXT PRIMARY KEY,
  created_by_user_id TEXT NOT NULL REFERENCES users(id),
  name TEXT NOT NULL,
  semantic_version TEXT NOT NULL,
  source_fingerprint TEXT NOT NULL,
  split_seed INTEGER NOT NULL,
  training_seed INTEGER NOT NULL DEFAULT 42,
  taxonomy_version TEXT NOT NULL DEFAULT 'fp-tk-re-v1',
  class_map_json TEXT NOT NULL,
  split_manifest_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'frozen', 'retired')),
  created_at TEXT NOT NULL,
  UNIQUE(name, semantic_version)
);

CREATE TABLE IF NOT EXISTS dataset_items (
  id TEXT PRIMARY KEY,
  dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id) ON DELETE CASCADE,
  image_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  client_entry_id TEXT NOT NULL DEFAULT '',
  inspection_group TEXT NOT NULL,
  video_id TEXT NOT NULL DEFAULT '',
  video_sha256 TEXT NOT NULL DEFAULT '',
  video_link_status TEXT NOT NULL DEFAULT '',
  video_link_notes TEXT NOT NULL DEFAULT '',
  report_group TEXT NOT NULL DEFAULT '',
  video_link_confirmed INTEGER NOT NULL DEFAULT 0,
  invalidated_reason TEXT NOT NULL DEFAULT '',
  source_image_path TEXT NOT NULL,
  source_label_path TEXT NOT NULL DEFAULT '',
  image_sha256 TEXT NOT NULL,
  split TEXT CHECK (split IN ('train', 'val', 'test') OR split IS NULL),
  is_negative INTEGER NOT NULL DEFAULT 0 CHECK (is_negative IN (0, 1)),
  review_status TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'approved', 'excluded')),
  annotations_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  UNIQUE(dataset_version_id, source_image_path),
  UNIQUE(dataset_version_id, client_entry_id)
);

CREATE TABLE IF NOT EXISTS review_queues (
  id TEXT PRIMARY KEY,
  created_by_user_id TEXT NOT NULL REFERENCES users(id),
  name TEXT NOT NULL,
  schema_version INTEGER NOT NULL,
  source_name TEXT NOT NULL,
  source_sha256 TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
  created_at TEXT NOT NULL,
  import_backup_name TEXT NOT NULL DEFAULT '',
  import_backup_sha256 TEXT NOT NULL DEFAULT '',
  import_backup_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (import_backup_size_bytes >= 0),
  import_backup_created_at TEXT NOT NULL DEFAULT '',
  cutover_at TEXT NOT NULL,
  cutover_backup_name TEXT NOT NULL DEFAULT '',
  cutover_backup_sha256 TEXT NOT NULL DEFAULT '',
  cutover_backup_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (cutover_backup_size_bytes >= 0),
  cutover_backup_created_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS review_queue_items (
  id TEXT PRIMARY KEY,
  review_queue_id TEXT NOT NULL REFERENCES review_queues(id) ON DELETE CASCADE,
  review_id TEXT NOT NULL,
  image_file_id TEXT NOT NULL REFERENCES files(id),
  inspection_group TEXT NOT NULL,
  video_id TEXT NOT NULL DEFAULT '',
  video_sha256 TEXT NOT NULL DEFAULT '',
  video_link_status TEXT NOT NULL DEFAULT '',
  video_link_notes TEXT NOT NULL DEFAULT '',
  report_group TEXT NOT NULL DEFAULT '',
  video_link_confirmed INTEGER NOT NULL DEFAULT 0,
  invalidated_reason TEXT NOT NULL DEFAULT '',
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

CREATE TABLE IF NOT EXISTS model_versions (
  id TEXT PRIMARY KEY,
  dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id),
  created_by_user_id TEXT NOT NULL REFERENCES users(id),
  weights_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  subtype_report_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  visual_miss_report_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  seed INTEGER NOT NULL,
  best_epoch INTEGER,
  validation_threshold REAL,
  taxonomy_version TEXT NOT NULL DEFAULT 'fp-tk-re-v1',
  class_map_json TEXT NOT NULL,
  metrics_json TEXT NOT NULL DEFAULT '{}',
  environment_json TEXT NOT NULL DEFAULT '{}',
  artifact_manifest_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'baseline', 'retired')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS operational_model_activations (
  id TEXT PRIMARY KEY,
  model_version_id TEXT NOT NULL REFERENCES model_versions(id),
  activated_by_user_id TEXT NOT NULL REFERENCES users(id),
  weights_sha256 TEXT NOT NULL,
  contract_sha256 TEXT NOT NULL,
  contract_json TEXT NOT NULL,
  review_json TEXT NOT NULL,
  backup_manifest_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
  activated_at TEXT NOT NULL,
  retired_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_expires ON sessions(user_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_jobs_owner_status ON jobs(owner_user_id, status);
CREATE INDEX IF NOT EXISTS idx_jobs_assigned_status ON jobs(assigned_user_id, status);
CREATE INDEX IF NOT EXISTS idx_segments_job_sort ON segments(job_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_observations_job_segment ON observations(job_id, segment_id);
CREATE INDEX IF NOT EXISTS idx_files_job_kind ON files(job_id, kind);
CREATE INDEX IF NOT EXISTS idx_reports_job_version ON reports(job_id, version DESC);
CREATE INDEX IF NOT EXISTS idx_dataset_items_version_group ON dataset_items(dataset_version_id, inspection_group);
CREATE INDEX IF NOT EXISTS idx_dataset_items_version_split ON dataset_items(dataset_version_id, split);
CREATE INDEX IF NOT EXISTS idx_review_queue_items_queue_decision ON review_queue_items(review_queue_id, decision);
CREATE INDEX IF NOT EXISTS idx_review_queue_items_group ON review_queue_items(review_queue_id, inspection_group);
CREATE INDEX IF NOT EXISTS idx_models_dataset_status ON model_versions(dataset_version_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_operational_model ON operational_model_activations(status) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_model_activations_model ON operational_model_activations(model_version_id, activated_at DESC);

PRAGMA optimize;
