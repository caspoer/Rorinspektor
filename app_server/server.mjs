import { createHash, randomUUID } from 'node:crypto'
import { copyFileSync, createReadStream, createWriteStream, existsSync, mkdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { backup as backupDatabase } from 'node:sqlite'
import { basename, dirname, extname, resolve } from 'node:path'
import { once } from 'node:events'
import { fileURLToPath } from 'node:url'

import { clearSessionCookie, newSessionToken, normalizeEmail, parseCookies, passwordRecord, sessionCookie, tokenHash, verifyPassword } from './auth.mjs'
import { json, nowIso, openDatabase, parseJson } from './db.mjs'
import { normalizeVideoIdentity, unresolvedVideoLink, videoSplitGroups, assertVideoSplit } from './video_identity.mjs'
import { approvalChecklistComplete, REPORT_REVIEW_CHECKLIST_VERSION, REPORT_SCHEMA_VERSION, validateReportSnapshot } from '../src/lib/reportSnapshot.js'
import { buildPdfBytes, reportPdfFilename, snapshotToPdfData } from '../src/lib/exportPdf.js'

const JSON_LIMIT = 5 * 1024 * 1024
const DEFAULT_UPLOAD_LIMIT = 8 * 1024 * 1024 * 1024
const ROLES = new Set(['admin', 'employee', 'inspector'])
const FILE_KINDS = new Set(['video', 'image', 'report_pdf', 'report_docx', 'dataset_image', 'model', 'other'])
const REVIEW_QUEUE_TAXONOMY_VERSION = 'fp-tk-re-v1'
const REVIEW_DECISIONS = new Set(['PENDING', 'TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE'])
const REVIEW_POSITIVE_DECISIONS = new Set(['TKx1', 'TKx2', 'REx1'])
const REVIEW_PROMOTABLE_DECISIONS = new Set([...REVIEW_POSITIVE_DECISIONS, 'NEGATIVE'])
const MISS_CLASSIFICATIONS = new Set([
  'no_response', 'low_confidence', 'localization_error',
  'wrong_structure', 'evaluator_error', 'ground_truth_problem',
])
const DATASET_TAXONOMY_CONFIG_PATH = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'server', 'dataset_taxonomies.json')
const DATASET_TAXONOMY_CONFIG = JSON.parse(readFileSync(DATASET_TAXONOMY_CONFIG_PATH, 'utf8'))
if (DATASET_TAXONOMY_CONFIG.schemaVersion !== 1 || !DATASET_TAXONOMY_CONFIG.taxonomies) {
  throw new Error('server/dataset_taxonomies.json har ukjent eller ugyldig skjema.')
}
const DATASET_TAXONOMIES = Object.freeze(DATASET_TAXONOMY_CONFIG.taxonomies)

class HttpError extends Error {
  constructor(status, message, details) {
    super(message)
    this.status = status
    this.details = details
  }
}

function sendJson(res, status, payload, headers = {}) {
  const body = Buffer.from(JSON.stringify(payload))
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'content-length': body.length, ...headers })
  res.end(body)
}

function publicUser(row) {
  return row ? { id: row.id, email: row.email, fullName: row.full_name, role: row.role } : null
}

async function readJson(req) {
  let total = 0
  const chunks = []
  for await (const chunk of req) {
    total += chunk.length
    if (total > JSON_LIMIT) throw new HttpError(413, 'JSON-innholdet er for stort.')
    chunks.push(chunk)
  }
  if (!chunks.length) return {}
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')) } catch { throw new HttpError(400, 'Ugyldig JSON.') }
}

async function sha256File(path) {
  const hash = createHash('sha256')
  for await (const chunk of createReadStream(path)) hash.update(chunk)
  return hash.digest('hex').toUpperCase()
}

function requireText(value, name, max = 500) {
  const text = String(value || '').trim()
  if (!text) throw new HttpError(400, `${name} mangler.`)
  if (text.length > max) throw new HttpError(400, `${name} er for langt.`)
  return text
}

function optionalText(value, max = 4000) {
  const text = String(value || '').trim()
  if (text.length > max) throw new HttpError(400, 'Tekstfeltet er for langt.')
  return text
}

function numberOrNull(value) {
  if (value === '' || value === null || value === undefined) return null
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) throw new HttpError(400, 'Ugyldig tallverdi.')
  return parsed
}

function mapJob(row) {
  if (!row) return null
  return {
    id: row.id,
    ownerUserId: row.owner_user_id,
    assignedUserId: row.assigned_user_id,
    oppdragNr: row.oppdrag_nr,
    addr: row.address,
    kunde: row.customer,
    kontakt: row.contact,
    firma: row.company,
    operatør: row.operator_name,
    epost: row.email,
    telefon: row.phone,
    merking: row.marking,
    tilStede: row.present_person,
    vaarRef: row.customer_reference,
    beskrivelse: row.description,
    dato: row.inspection_date,
    status: row.status,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  }
}

function mapSegment(row) {
  return {
    id: row.id, jobId: row.job_id, navn: row.name, fraKum: row.from_node, tilKum: row.to_node,
    retning: row.direction, ledId: row.asset_id, dim: row.dimension_mm, rortype: row.pipe_type,
    material: row.material, avrenning: row.drainage, rorBruk: row.pipe_use, forarbeid: row.prework,
    kameratype: row.camera_type, lengde: row.length_m, hastighet: row.speed_mps, standard: row.standard,
    inspeksjonsmetode: row.inspection_method, inspeksjonsformal: row.inspection_purpose,
    lengdeReferanse: row.length_reference, overflateforhold: row.surface_condition, rorform: row.pipe_shape,
    lagringsmedium: row.storage_medium, lagringsreferanse: row.storage_reference, generellKommentar: row.general_comment,
    sortOrder: row.sort_order, createdAt: row.created_at, updatedAt: row.updated_at,
  }
}

function writeObservation(db, { jobId, segmentId, userId, observation, timestamp }) {
  const bbox = observation.bbox || null
  const observationStatus = ['pending', 'confirmed', 'rejected'].includes(observation.status) ? observation.status : 'pending'
  db.prepare(`INSERT INTO observations (id, job_id, segment_id, created_by_user_id, observation_type, code, name, severity, clock_position, note, distance_m, frame_time_s, confidence, status, bbox_cx, bbox_cy, bbox_w, bbox_h, source_file_id, created_at, updated_at)
              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
              ON CONFLICT(id) DO UPDATE SET segment_id=excluded.segment_id, observation_type=excluded.observation_type, code=excluded.code,
                name=excluded.name, severity=excluded.severity, clock_position=excluded.clock_position, note=excluded.note,
                distance_m=excluded.distance_m, frame_time_s=excluded.frame_time_s, confidence=excluded.confidence, status=excluded.status,
                bbox_cx=excluded.bbox_cx, bbox_cy=excluded.bbox_cy, bbox_w=excluded.bbox_w, bbox_h=excluded.bbox_h,
                source_file_id=excluded.source_file_id, updated_at=excluded.updated_at`)
    .run(observation.id, jobId, segmentId, userId, requireText(observation.type || observation.observation_type, 'Observasjonstype', 160),
      optionalText(observation.kode, 40), optionalText(observation.navn, 300), numberOrNull(observation.grad), optionalText(observation.klokke, 40),
      optionalText(observation.merknad, 4000), numberOrNull(observation.avstand), numberOrNull(observation.frameTime), numberOrNull(observation.confidence),
      observationStatus, bbox ? numberOrNull(bbox.cx) : null, bbox ? numberOrNull(bbox.cy) : null, bbox ? numberOrNull(bbox.w) : null,
      bbox ? numberOrNull(bbox.h) : null, optionalText(observation.sourceFileId, 160) || null,
      optionalText(observation.createdAt, 40) || timestamp, timestamp)
}

function mapObservation(row) {
  return {
    id: row.id, jobId: row.job_id, segmentId: row.segment_id, createdByUserId: row.created_by_user_id,
    type: row.observation_type, kode: row.code, navn: row.name, grad: row.severity,
    klokke: row.clock_position, merknad: row.note, avstand: row.distance_m, frameTime: row.frame_time_s,
    confidence: row.confidence, status: row.status,
    bbox: row.bbox_cx === null ? null : { cx: row.bbox_cx, cy: row.bbox_cy, w: row.bbox_w, h: row.bbox_h },
    sourceFileId: row.source_file_id, createdAt: row.created_at, updatedAt: row.updated_at,
  }
}

function mapReport(row) {
  return {
    id: row.id, jobId: row.job_id, createdByUserId: row.created_by_user_id, approvedByUserId: row.approved_by_user_id,
    version: row.version, status: row.status, standard: row.standard, title: row.title, summary: row.summary,
    content: parseJson(row.content_json, {}), pdfFileId: row.pdf_file_id, docxFileId: row.docx_file_id,
    reviewChecklist: parseJson(row.review_checklist_json, {}),
    approvalSnapshotSha256: row.approval_snapshot_sha256 || '', approvedPdfSha256: row.approved_pdf_sha256 || '',
    createdAt: row.created_at, approvedAt: row.approved_at,
  }
}

function mapDataset(row) {
  if (!row) return null
  return {
    id: row.id,
    createdByUserId: row.created_by_user_id,
    name: row.name,
    semanticVersion: row.semantic_version,
    sourceFingerprint: row.source_fingerprint,
    splitSeed: row.split_seed,
    trainingSeed: row.training_seed,
    taxonomyVersion: row.taxonomy_version,
    classMap: parseJson(row.class_map_json, {}),
    splitManifest: parseJson(row.split_manifest_json, {}),
    status: row.status,
    createdAt: row.created_at,
    itemCount: row.item_count == null ? undefined : Number(row.item_count),
    approvedCount: row.approved_count == null ? undefined : Number(row.approved_count),
  }
}

function checkedVideoIdentity(row, status = 400) {
  try { return normalizeVideoIdentity(row) } catch (error) { throw new HttpError(status, error.message) }
}

function mapVideoIdentity(row) {
  return {
    videoId: row.video_id || '', videoSha256: row.video_sha256 || '',
    videoLinkStatus: row.video_link_status || '', videoLinkNotes: row.video_link_notes || '',
    reportGroup: row.report_group || '', videoLinkConfirmed: Boolean(row.video_link_confirmed),
    invalidatedReason: row.invalidated_reason || '',
  }
}

function videoValues(identity) {
  return [identity.videoId, identity.videoSha256, identity.videoLinkStatus, identity.videoLinkNotes, identity.reportGroup]
}

function mapDatasetItem(row) {
  if (!row) return null
  return {
    id: row.id,
    clientEntryId: row.client_entry_id,
    datasetVersionId: row.dataset_version_id,
    imageFileId: row.image_file_id,
    imageUrl: row.image_file_id ? `/api/files/${encodeURIComponent(row.image_file_id)}` : null,
    inspectionGroup: row.inspection_group,
    ...mapVideoIdentity(row),
    sourceImagePath: row.source_image_path,
    sourceLabelPath: row.source_label_path,
    imageSha256: row.image_sha256,
    split: row.split,
    isNegative: Boolean(row.is_negative),
    reviewStatus: row.review_status,
    annotations: parseJson(row.annotations_json, []),
    createdAt: row.created_at,
  }
}

function mapModel(row) {
  if (!row) return null
  return {
    id: row.id,
    datasetVersionId: row.dataset_version_id,
    createdByUserId: row.created_by_user_id,
    weightsFileId: row.weights_file_id,
    subtypeReportFileId: row.subtype_report_file_id,
    visualMissReportFileId: row.visual_miss_report_file_id,
    name: row.name,
    seed: Number(row.seed),
    bestEpoch: row.best_epoch == null ? null : Number(row.best_epoch),
    validationThreshold: row.validation_threshold == null ? null : Number(row.validation_threshold),
    taxonomyVersion: row.taxonomy_version,
    classMap: parseJson(row.class_map_json, {}),
    metrics: parseJson(row.metrics_json, {}),
    environment: parseJson(row.environment_json, {}),
    artifactManifest: parseJson(row.artifact_manifest_json, {}),
    status: row.status,
    createdAt: row.created_at,
    operationalActivation: row.activation_id ? {
      id: row.activation_id,
      status: row.activation_status,
      weightsSha256: row.activation_weights_sha256,
      contractSha256: row.activation_contract_sha256,
      review: parseJson(row.activation_review_json, {}),
      backupManifest: parseJson(row.activation_backup_manifest_json, {}),
      activatedByUserId: row.activated_by_user_id,
      activatedAt: row.activated_at,
    } : null,
  }
}

function buildOperationalModelContract({ activationId, model, dataset, taxonomy, artifactManifest, review, user, activatedAt }) {
  return {
    schemaVersion: 1,
    status: 'approved',
    model: {
      id: model.id,
      name: model.name,
      weightsSha256: artifactManifest.checkpoint.sha256,
      taxonomyVersion: model.taxonomy_version,
      classMap: parseJson(model.class_map_json, {}),
      datasetVersionId: dataset.id,
      datasetFingerprint: dataset.source_fingerprint,
      bestEpoch: Number(model.best_epoch),
      trainingSeed: Number(model.seed),
    },
    inference: {
      validationThreshold: Number(model.validation_threshold),
      thresholdSelection: {
        split: 'validation',
        frozen: true,
        diagnosticOnly: true,
        diagnosticThreshold: Number(artifactManifest.evaluation.thresholdSelection.diagnosticThreshold),
      },
      operationalAggregates: operationalAggregatesForTaxonomy(taxonomy),
    },
    evidence: {
      subtypeReport: artifactManifest.reports.subtype,
      visualMissReport: artifactManifest.reports.visualMiss,
      subtypeEvaluation: artifactManifest.evaluation.subtypeEvaluation,
      visualMissAnalysis: artifactManifest.evaluation.visualMissAnalysis,
      evaluationKeyByClass: { ...taxonomy.evaluationKeyByClass },
      environment: artifactManifest.environment,
    },
    approval: {
      activationId,
      approvedByUserId: user.id,
      approvedAt: activatedAt,
      review,
    },
  }
}

function mapReviewQueue(row) {
  if (!row) return null
  return {
    id: row.id,
    createdByUserId: row.created_by_user_id,
    name: row.name,
    schemaVersion: Number(row.schema_version),
    sourceName: row.source_name,
    sourceSha256: row.source_sha256,
    status: row.status,
    createdAt: row.created_at,
    importBackup: row.import_backup_name ? {
      fileName: row.import_backup_name,
      sha256: row.import_backup_sha256,
      sizeBytes: Number(row.import_backup_size_bytes),
      createdAt: row.import_backup_created_at,
    } : null,
    cutoverAt: row.cutover_at,
    cutoverBackup: row.cutover_backup_name ? {
      fileName: row.cutover_backup_name,
      sha256: row.cutover_backup_sha256,
      sizeBytes: Number(row.cutover_backup_size_bytes),
      createdAt: row.cutover_backup_created_at,
    } : null,
    itemCount: row.item_count == null ? undefined : Number(row.item_count),
    pendingCount: row.pending_count == null ? undefined : Number(row.pending_count),
    reviewedCount: row.reviewed_count == null ? undefined : Number(row.reviewed_count),
    promotedCount: row.promoted_count == null ? undefined : Number(row.promoted_count),
  }
}

function mapReviewQueueItem(row) {
  if (!row) return null
  return {
    id: row.id,
    reviewQueueId: row.review_queue_id,
    reviewId: row.review_id,
    imageFileId: row.image_file_id,
    imageUrl: `/api/files/${encodeURIComponent(row.image_file_id)}`,
    inspectionGroup: row.inspection_group,
    ...mapVideoIdentity(row),
    observationBundle: row.observation_bundle,
    sourceImagePath: row.source_image_path,
    sourceImageSha256: row.source_image_sha256,
    allowedDecisions: parseJson(row.allowed_decisions_json, []),
    boxRule: row.box_rule,
    decision: row.decision,
    suggestedDecision: row.suggested_decision || '',
    annotations: parseJson(row.annotations_json, []),
    reviewerNote: row.reviewer_note,
    reviewedByUserId: row.reviewed_by_user_id,
    reviewedAt: row.reviewed_at,
    revision: Number(row.revision),
    promotedDatasetItemId: row.promoted_dataset_item_id,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  }
}

function requireSha256(value, name = 'SHA-256') {
  const digest = requireText(value, name, 64).toUpperCase()
  if (!/^[A-F0-9]{64}$/.test(digest)) throw new HttpError(400, `${name} må være 64 heksadesimale tegn.`)
  return digest
}

function validateReviewAnnotations(decisionValue, annotationsValue) {
  const decision = String(decisionValue || 'PENDING')
  if (!REVIEW_DECISIONS.has(decision)) throw new HttpError(400, 'Ugyldig vurderingsbeslutning.')
  const annotations = Array.isArray(annotationsValue) ? annotationsValue : []
  const normalized = annotations.map(annotation => {
    if (!['stikkledning', 'retningsendring'].includes(annotation?.className)) {
      throw new HttpError(400, 'Vurderingskøen tillater bare TK og RE som positive klasser.')
    }
    const bbox = annotation.bbox
    if (!bbox || !['cx', 'cy', 'w', 'h'].every(field => Number.isFinite(Number(bbox[field])))) {
      throw new HttpError(400, 'En vurderingsboks mangler gyldige YOLO-koordinater.')
    }
    const normalizedBox = Object.fromEntries(['cx', 'cy', 'w', 'h'].map(field => [field, Number(bbox[field])]))
    const { cx, cy, w, h } = normalizedBox
    if (w <= 0 || h <= 0 || w > 0.9 || h > 0.9 || w * h > 0.45 || cx - w / 2 < 0 || cx + w / 2 > 1 || cy - h / 2 < 0 || cy + h / 2 > 1) {
      throw new HttpError(400, 'Vurderingsboksen er utenfor bildet eller dekker et urimelig stort område.')
    }
    return { ...annotation, className: annotation.className, bbox: normalizedBox }
  })

  const tk = normalized.filter(annotation => annotation.className === 'stikkledning').length
  const re = normalized.filter(annotation => annotation.className === 'retningsendring').length
  if (decision === 'PENDING' && normalized.length !== 0) throw new HttpError(400, 'PENDING kan ikke ha fasitbokser.')
  if (decision === 'TKx1' && (tk !== 1 || re !== 0)) throw new HttpError(400, 'TKx1 krever nøyaktig én TK-boks.')
  if (decision === 'TKx2' && (tk !== 2 || re !== 0)) throw new HttpError(400, 'TKx2 krever nøyaktig to TK-bokser.')
  if (decision === 'REx1' && (tk !== 0 || re !== 1)) throw new HttpError(400, 'REx1 krever nøyaktig én RE-boks.')
  if (decision === 'NEGATIVE' && normalized.length !== 0) throw new HttpError(400, 'NEGATIVE kan ikke ha positive treningsbokser.')
  if (decision === 'EXCLUDE' && normalized.length !== 0) throw new HttpError(400, 'EXCLUDE kan ikke ha treningsbokser.')
  return { decision, annotations: normalized }
}

function normalizeAllowedDecisions(value) {
  if (!Array.isArray(value) || value.length === 0) throw new HttpError(400, 'Tillatte beslutninger mangler.')
  const normalized = [...new Set(value.map(decision => String(decision || '').trim()).filter(Boolean))]
  if (normalized.some(decision => !REVIEW_DECISIONS.has(decision) || decision === 'PENDING')) {
    throw new HttpError(400, 'Listen over tillatte beslutninger inneholder en ugyldig verdi.')
  }
  return normalized
}

function normalizeSuggestedDecision(value, allowedDecisions, decision = 'PENDING') {
  const suggestedDecision = String(value || '').trim()
  if (!suggestedDecision) return ''
  if (!REVIEW_DECISIONS.has(suggestedDecision) || suggestedDecision === 'PENDING') {
    throw new HttpError(400, 'Foreslått beslutning inneholder en ugyldig verdi.')
  }
  if (!allowedDecisions.includes(suggestedDecision)) {
    throw new HttpError(400, 'Foreslått beslutning er ikke tillatt for denne køposten.')
  }
  if (decision !== 'PENDING' && suggestedDecision !== decision) {
    throw new HttpError(400, 'Foreslått og endelig beslutning kan ikke være forskjellige.')
  }
  return suggestedDecision
}

function validateDatasetAnnotations(body, taxonomyClassMap) {
  const annotations = Array.isArray(body.annotations) ? body.annotations : []
  const reviewStatus = ['pending', 'approved', 'excluded'].includes(body.reviewStatus) ? body.reviewStatus : 'pending'
  const isNegative = body.isNegative === true
  const allowedClasses = new Set(Object.values(taxonomyClassMap))
  if (isNegative && annotations.length) throw new HttpError(400, 'Et negativt bilde kan ikke samtidig ha positive bokser.')
  if (reviewStatus === 'approved' && !isNegative && annotations.length === 0) {
    throw new HttpError(400, 'Et godkjent positivt bilde må ha minst én annotasjon.')
  }
  for (const annotation of annotations) {
    if (!allowedClasses.has(annotation.className)) {
      throw new HttpError(400, `Klassen ${String(annotation?.className || '(mangler)')} finnes ikke i datasettets versjonerte taksonomi.`)
    }
    const bbox = annotation.bbox
    if (!bbox || !['cx', 'cy', 'w', 'h'].every(field => Number.isFinite(Number(bbox[field])))) {
      if (reviewStatus === 'approved') throw new HttpError(400, 'Godkjent positiv annotasjon mangler gyldig boks.')
      continue
    }
    const cx = Number(bbox.cx); const cy = Number(bbox.cy); const w = Number(bbox.w); const h = Number(bbox.h)
    if (w <= 0 || h <= 0 || w > 0.9 || h > 0.9 || w * h > 0.45 || cx - w / 2 < 0 || cx + w / 2 > 1 || cy - h / 2 < 0 || cy + h / 2 > 1) {
      throw new HttpError(400, 'Boksen er utenfor bildet eller dekker et urimelig stort område.')
    }
  }
  return { annotations, reviewStatus, isNegative }
}

function splitForInspectionGroup(group, seed) {
  const bucket = BigInt(`0x${createHash('sha256').update(`${seed}:${group}`).digest('hex')}`) % 100n
  if (bucket < 70n) return 'train'
  if (bucket < 85n) return 'val'
  return 'test'
}

function taxonomyForVersion(version) {
  const taxonomy = DATASET_TAXONOMIES[version]
  if (!taxonomy) throw new HttpError(400, `Ukjent taksonomiversjon: ${version}.`)
  operationalAggregatesForTaxonomy(taxonomy)
  return taxonomy
}

function operationalAggregatesForTaxonomy(taxonomy) {
  const classNames = new Set(Object.values(taxonomy?.classMap || {}))
  const aggregates = taxonomy?.operationalAggregates
  if (!aggregates || typeof aggregates !== 'object' || Array.isArray(aggregates) || !Object.keys(aggregates).length) {
    throw new HttpError(500, 'Taksonomien mangler operasjonelle aggregater.')
  }
  const normalized = {}
  for (const [rawName, rawMembers] of Object.entries(aggregates)) {
    const name = String(rawName || '').trim()
    const members = Array.isArray(rawMembers) ? rawMembers.map(member => String(member || '').trim()) : []
    if (!name || !members.length || members.some(member => !member)
      || new Set(members).size !== members.length || members.some(member => !classNames.has(member))) {
      throw new HttpError(500, `Taksonomien har et ugyldig operasjonelt aggregat: ${name || '(uten navn)'}.`)
    }
    normalized[name] = members
  }
  const fp = new Set(normalized.FP || [])
  if (fp.size !== 2 || !fp.has('stikkledning') || !fp.has('retningsendring')) {
    throw new HttpError(500, 'Taksonomien må definere FP som nøyaktig TK ∪ RE.')
  }
  return normalized
}

function validateVisualMissAnalysis(value, { taxonomy, subtypeEvaluation, validationThreshold, diagnosticThreshold }) {
  if (!value || value.schemaVersion !== 1) throw new HttpError(400, 'Den strukturerte visuelle missanalysen mangler eller har feil skjema.')
  if (Number(value.officialThreshold) !== validationThreshold || Number(value.diagnosticThreshold) !== diagnosticThreshold) {
    throw new HttpError(409, 'Missanalysens terskler avviker fra den frosne evalueringen.')
  }
  const evaluationKeys = new Set(Object.values(taxonomy.evaluationKeyByClass))
  const targets = Array.isArray(value.targetEvaluationKeys)
    ? [...new Set(value.targetEvaluationKeys.map(key => String(key || '').trim()).filter(Boolean))]
    : []
  if (!targets.length || targets.some(key => !evaluationKeys.has(key))) {
    throw new HttpError(400, 'Missanalysen mangler gyldige målklasser.')
  }
  if (evaluationKeys.has('TK') && !targets.includes('TK')) {
    throw new HttpError(409, 'TK må være med i den strukturerte visuelle missanalysen.')
  }
  for (const evaluationKey of evaluationKeys) {
    const result = subtypeEvaluation.classes[evaluationKey]
    if (result.groundTruth > 0 && result.matches === 0 && !targets.includes(evaluationKey)) {
      throw new HttpError(409, `Klassen ${evaluationKey} har null treff og må være med i missanalysen.`)
    }
  }

  const cases = Array.isArray(value.cases) ? value.cases : []
  const seenIds = new Set()
  const normalizedCases = cases.map(item => {
    const caseId = requireText(item?.caseId, 'Miss-ID', 200)
    if (seenIds.has(caseId)) throw new HttpError(400, `Missanalysen inneholder duplikat-ID ${caseId}.`)
    seenIds.add(caseId)
    const evaluationKey = requireText(item?.evaluationKey, 'Missklasse', 30)
    if (!targets.includes(evaluationKey)) throw new HttpError(400, `Miss ${caseId} viser til en klasse som ikke er valgt for analysen.`)
    const classification = requireText(item?.classification, 'Missklassifisering', 80)
    if (!MISS_CLASSIFICATIONS.has(classification)) throw new HttpError(400, `Miss ${caseId} har ukjent klassifisering.`)
    const officialPredictions = Number(item?.officialPredictions)
    const diagnosticPredictions = Number(item?.diagnosticPredictions)
    if (!Number.isSafeInteger(officialPredictions) || officialPredictions < 0
      || !Number.isSafeInteger(diagnosticPredictions) || diagnosticPredictions < 0) {
      throw new HttpError(400, `Miss ${caseId} mangler gyldige prediksjonstellinger.`)
    }
    if (officialPredictions > diagnosticPredictions) {
      throw new HttpError(409, `Miss ${caseId} har flere prediksjoner ved offisiell terskel enn ved diagnostisk terskel.`)
    }
    const nearest = item?.nearestPrediction == null ? null : {
      confidence: Number(item.nearestPrediction.confidence),
      iou: Number(item.nearestPrediction.iou),
    }
    if (nearest && (!Number.isFinite(nearest.confidence) || nearest.confidence < 0 || nearest.confidence > 1
      || !Number.isFinite(nearest.iou) || nearest.iou < 0 || nearest.iou > 1)) {
      throw new HttpError(400, `Miss ${caseId} har ugyldig confidence eller IoU.`)
    }
    if (classification === 'no_response' && (officialPredictions !== 0 || diagnosticPredictions !== 0 || nearest !== null)) {
      throw new HttpError(409, `Miss ${caseId} kan ikke klassifiseres som ingen respons når en lavterskelprediksjon finnes.`)
    }
    if (classification === 'low_confidence' && (officialPredictions !== 0 || diagnosticPredictions < 1
      || !nearest || nearest.confidence < diagnosticThreshold || nearest.confidence >= validationThreshold || nearest.iou < 0.5)) {
      throw new HttpError(409, `Miss ${caseId} oppfyller ikke regelen for lav confidence.`)
    }
    if (classification === 'localization_error' && (diagnosticPredictions < 1 || !nearest
      || nearest.confidence < diagnosticThreshold || nearest.iou >= 0.5)) {
      throw new HttpError(409, `Miss ${caseId} oppfyller ikke regelen for lokaliseringsfeil.`)
    }
    if (classification === 'wrong_structure' && (diagnosticPredictions < 1 || !nearest || nearest.confidence < diagnosticThreshold)) {
      throw new HttpError(409, `Miss ${caseId} oppfyller ikke regelen for feil struktur.`)
    }
    if (classification === 'evaluator_error' && (officialPredictions < 1 || !nearest
      || nearest.confidence < validationThreshold || nearest.iou < 0.5)) {
      throw new HttpError(409, `Miss ${caseId} oppfyller ikke regelen for evaluatorfeil.`)
    }
    return {
      caseId,
      evaluationKey,
      inspectionGroup: requireText(item?.inspectionGroup, 'Inspeksjonsgruppe', 200),
      overlayPath: requireText(item?.overlayPath, 'Overlay-referanse', 1000),
      classification,
      officialPredictions,
      diagnosticPredictions,
      nearestPrediction: nearest,
    }
  })

  for (const evaluationKey of targets) {
    const result = subtypeEvaluation.classes[evaluationKey]
    const expectedMisses = result.groundTruth - result.matches
    const actualMisses = normalizedCases.filter(item => item.evaluationKey === evaluationKey).length
    if (actualMisses !== expectedMisses) {
      throw new HttpError(409, `Missanalysen har ${actualMisses} av ${expectedMisses} forventede miss for ${evaluationKey}.`)
    }
  }
  return {
    schemaVersion: 1,
    targetEvaluationKeys: targets,
    officialThreshold: validationThreshold,
    diagnosticThreshold,
    cases: normalizedCases,
  }
}

function classMapForTaxonomy(version) {
  return { ...taxonomyForVersion(version).classMap }
}

function publicTaxonomy(version, taxonomy) {
  return {
    version,
    label: taxonomy.label,
    status: taxonomy.status,
    trainingSupported: taxonomy.trainingSupported,
    classMap: { ...taxonomy.classMap },
    evaluationKeyByClass: { ...taxonomy.evaluationKeyByClass },
    operationalAggregates: operationalAggregatesForTaxonomy(taxonomy),
    freezePolicy: { ...taxonomy.freezePolicy },
  }
}

function sameClassMap(actual, expected) {
  if (!actual || typeof actual !== 'object' || Array.isArray(actual)) return false
  const actualEntries = Object.entries(actual).sort(([a], [b]) => Number(a) - Number(b))
  const expectedEntries = Object.entries(expected).sort(([a], [b]) => Number(a) - Number(b))
  return JSON.stringify(actualEntries) === JSON.stringify(expectedEntries)
}

function sameFlatObject(actual, expected) {
  if (!actual || typeof actual !== 'object' || Array.isArray(actual)) return false
  const ordered = value => Object.entries(value).sort(([left], [right]) => left.localeCompare(right))
  return JSON.stringify(ordered(actual)) === JSON.stringify(ordered(expected))
}

function sameStringArrayMap(actual, expected) {
  if (!actual || typeof actual !== 'object' || Array.isArray(actual)) return false
  const canonical = value => Object.entries(value)
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([key, members]) => [key, Array.isArray(members) ? [...members].sort() : members])
  return JSON.stringify(canonical(actual)) === JSON.stringify(canonical(expected))
}

function frozenDatasetManifest(dataset, items) {
  const taxonomyVersion = dataset.taxonomy_version
  const taxonomy = taxonomyForVersion(taxonomyVersion)
  const taxonomyClassMap = classMapForTaxonomy(taxonomyVersion)
  const freezePolicy = taxonomy.freezePolicy
  if (!sameClassMap(parseJson(dataset.class_map_json, {}), taxonomyClassMap)) {
    throw new HttpError(409, 'Datasettets klassekart samsvarer ikke med den versjonerte taksonomien.')
  }
  const pending = items.filter(item => !item.invalidated_reason && item.review_status === 'pending')
  if (pending.length) throw new HttpError(409, `${pending.length} datasettbilder mangler endelig gjennomgang.`)
  const approved = items.filter(item => !item.invalidated_reason && item.review_status === 'approved')
  if (approved.some(item => item.video_link_status === 'tvetydig' && !item.video_link_confirmed)) throw new HttpError(409, 'Tvetydig videokobling mangler operatørbekreftelse.')
  let aliases, videoIdentity
  try {
    aliases = videoSplitGroups(approved)
    videoIdentity = assertVideoSplit(approved.map(item => ({ ...item, split: splitForInspectionGroup(aliases.get(item.inspection_group), dataset.split_seed) })))
  } catch (error) { throw new HttpError(409, error.message) }
  const emptyClassCounts = () => Object.fromEntries(Object.values(taxonomyClassMap).map(className => [className, 0]))
  const classCounts = emptyClassCounts()
  let confirmedNegatives = 0
  const digestFacts = new Map()
  const groupSplit = Object.create(null)
  const splitStats = Object.fromEntries(['train', 'val', 'test'].map(split => [split, {
    images: 0, groups: new Set(), negatives: 0, classes: emptyClassCounts(),
  }]))

  for (const item of approved) {
    const annotations = parseJson(item.annotations_json, [])
    const isNegative = Boolean(item.is_negative)
    const digestFact = digestFacts.get(item.image_sha256)
    if (digestFact) {
      if (digestFact.group !== item.inspection_group) throw new HttpError(409, 'Et identisk bilde er registrert i flere inspeksjonsgrupper.')
      if (digestFact.negative !== isNegative) throw new HttpError(409, 'Et identisk bilde er både godkjent som normalt og som positivt funn.')
      throw new HttpError(409, 'Datasettet inneholder identiske bilder. Fjern duplikatene før frysing.')
    }
    digestFacts.set(item.image_sha256, { group: item.inspection_group, negative: isNegative })

    const group = aliases.get(item.inspection_group)
    const split = splitForInspectionGroup(group, dataset.split_seed)
    groupSplit[group] = split
    const stats = splitStats[split]
    stats.images += 1
    stats.groups.add(group)
    if (isNegative) {
      confirmedNegatives += 1
      stats.negatives += 1
    }
    for (const annotation of annotations) {
      if (!(annotation.className in classCounts) || !annotation.bbox) throw new HttpError(409, 'Godkjent positiv annotasjon har ugyldig klasse eller mangler boks.')
      classCounts[annotation.className] += 1
      stats.classes[annotation.className] += 1
    }
  }

  const tooSmall = Object.entries(classCounts).filter(([, count]) => count < freezePolicy.minBoxesPerClass)
  if (tooSmall.length) throw new HttpError(409, `Minst ${freezePolicy.minBoxesPerClass} bokser kreves per klasse: ${tooSmall.map(([name, count]) => `${name}=${count}`).join(', ')}.`)
  const ratio = Math.max(...Object.values(classCounts)) / Math.min(...Object.values(classCounts))
  if (ratio > freezePolicy.maxClassRatio) throw new HttpError(409, `Klasseubalansen er ${ratio.toFixed(2)}:1; maksimum er ${freezePolicy.maxClassRatio}:1.`)
  if (confirmedNegatives < freezePolicy.minConfirmedNegatives) throw new HttpError(409, `Minst ${freezePolicy.minConfirmedNegatives} eksplisitt bekreftede normalbilder kreves; fant ${confirmedNegatives}.`)

  for (const [split, stats] of Object.entries(splitStats)) {
    const missing = freezePolicy.requireEveryClassInEverySplit
      ? Object.entries(stats.classes).filter(([, count]) => count === 0).map(([name]) => name)
      : []
    const missingNegatives = freezePolicy.requireNegativesInEverySplit && stats.negatives === 0
    if (missing.length || missingNegatives) {
      throw new HttpError(409, `${split} mangler ${[...missing, ...(missingNegatives ? ['normalbilder'] : [])].join(', ')}; samle flere uavhengige inspeksjonsgrupper.`)
    }
  }

  return {
    strategy: 'sha256(seed:inspection_group)',
    ratios: { train: 0.70, val: 0.15, test: 0.15 },
    splitSeed: dataset.split_seed,
    trainingSeed: dataset.training_seed,
    taxonomyVersion,
    classMap: taxonomyClassMap,
    evaluationKeyByClass: { ...taxonomy.evaluationKeyByClass },
    operationalAggregates: operationalAggregatesForTaxonomy(taxonomy),
    freezePolicy: { ...freezePolicy },
    classCounts,
    confirmedNegatives,
    groupAliases: Object.fromEntries(aliases),
    videoIdentity,
    groupSplit: Object.fromEntries(Object.entries(groupSplit).sort(([a], [b]) => a.localeCompare(b))),
    splits: Object.fromEntries(Object.entries(splitStats).map(([split, stats]) => [split, {
      images: stats.images,
      groups: stats.groups.size,
      negatives: stats.negatives,
      classes: stats.classes,
    }])),
  }
}

function route(pathname, pattern) {
  const match = pathname.match(pattern)
  return match ? match.groups || {} : null
}

export function createAppServer({
  dbPath = resolve('app_data', 'rorinspektor.sqlite'),
  storageDir = resolve('app_data', 'uploads'),
  backupDir,
  operationalModelDir = resolve('server'),
  allowedOrigins = ['http://localhost:5173'],
  secureCookies = false,
  sessionTtlMs = 12 * 60 * 60 * 1000,
  maxUploadBytes = DEFAULT_UPLOAD_LIMIT,
} = {}) {
  const db = openDatabase(dbPath)
  const uploads = resolve(storageDir)
  const tempUploads = resolve(uploads, '.tmp')
  const backups = resolve(backupDir || resolve(dirname(dbPath), 'backups'))
  const operationalModels = resolve(operationalModelDir)
  const operationalModelBackups = resolve(operationalModels, 'model_backups')
  const operationalWeightsPath = resolve(operationalModels, 'best.pt')
  const operationalContractPath = resolve(operationalModels, 'model_contract.json')
  mkdirSync(tempUploads, { recursive: true })
  mkdirSync(backups, { recursive: true })
  const origins = new Set(allowedOrigins)

  async function createVerifiedDatabaseBackup(prefix, identity, timestamp) {
    const identityFingerprint = createHash('sha256').update(identity).digest('hex').slice(0, 12)
    const timeKey = timestamp.replace(/[^0-9]/g, '').slice(0, 17)
    const fileName = `${prefix}-${timeKey}-${identityFingerprint}-${randomUUID()}.sqlite`
    const backupPath = resolve(backups, fileName)
    await backupDatabase(db, backupPath)
    return {
      fileName,
      sha256: await sha256File(backupPath),
      sizeBytes: statSync(backupPath).size,
      createdAt: timestamp,
    }
  }

  async function assertRecordedBackup(backup, label) {
    if (!backup?.fileName || !backup.sha256 || !backup.createdAt || !Number.isSafeInteger(backup.sizeBytes) || backup.sizeBytes <= 0) {
      throw new HttpError(409, `${label} mangler eller er ufullstendig.`)
    }
    if (basename(backup.fileName) !== backup.fileName) throw new HttpError(409, `${label} har ugyldig filnavn.`)
    const backupPath = resolve(backups, backup.fileName)
    if (!existsSync(backupPath)) throw new HttpError(409, `${label} finnes ikke på serveren.`)
    const sizeBytes = statSync(backupPath).size
    if (sizeBytes !== backup.sizeBytes || await sha256File(backupPath) !== backup.sha256) {
      throw new HttpError(409, `${label} består ikke integritetskontrollen.`)
    }
  }

  function corsHeaders(req) {
    const origin = req.headers.origin
    if (!origin || !origins.has(origin)) return {}
    return { 'access-control-allow-origin': origin, 'access-control-allow-credentials': 'true', vary: 'Origin' }
  }

  function assertMutationOrigin(req) {
    const origin = req.headers.origin
    if (origin && !origins.has(origin)) throw new HttpError(403, 'Ugyldig origin.')
  }

  function authenticate(req) {
    const token = parseCookies(req.headers.cookie).ri_session
    if (!token) throw new HttpError(401, 'Innlogging kreves.')
    const now = nowIso()
    db.prepare('DELETE FROM sessions WHERE expires_at <= ?').run(now)
    const user = db.prepare(`
      SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
      WHERE s.token_hash = ? AND s.expires_at > ? AND u.disabled = 0
    `).get(tokenHash(token), now)
    if (!user) throw new HttpError(401, 'Sesjonen er utløpt.')
    return user
  }

  function requireRole(user, roles) {
    if (!roles.includes(user.role)) throw new HttpError(403, 'Du har ikke tilgang til denne handlingen.')
  }

  function jobRowFor(user, jobId) {
    const row = db.prepare('SELECT * FROM jobs WHERE id = ?').get(jobId)
    if (!row) throw new HttpError(404, 'Oppdraget finnes ikke.')
    if (user.role !== 'admin' && row.owner_user_id !== user.id && row.assigned_user_id !== user.id) {
      throw new HttpError(403, 'Du har ikke tilgang til oppdraget.')
    }
    return row
  }

  function createSession(userId) {
    const token = newSessionToken()
    const createdAt = nowIso()
    const expiresAt = new Date(Date.now() + sessionTtlMs).toISOString()
    db.prepare('INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)')
      .run(tokenHash(token), userId, expiresAt, createdAt)
    return token
  }

  async function storeUpload(req, { user, jobId, segmentId, observationId, kind, filename, contentType }) {
    if (!FILE_KINDS.has(kind)) throw new HttpError(400, 'Ugyldig filtypekategori.')
    if (jobId) jobRowFor(user, jobId)
    const originalName = basename(requireText(filename, 'Filnavn', 255))
    const extension = extname(originalName).toLowerCase().replace(/[^.a-z0-9]/g, '').slice(0, 12)
    const id = randomUUID()
    const storedName = `${id}${extension}`
    const tempPath = resolve(tempUploads, `${id}.upload`)
    const finalPath = resolve(uploads, storedName)
    const declaredLength = Number(req.headers['content-length'] || 0)
    if (declaredLength > maxUploadBytes) throw new HttpError(413, 'Filen er større enn tillatt grense.')
    const hash = createHash('sha256')
    let byteSize = 0
    const stream = createWriteStream(tempPath, { flags: 'wx' })
    let sha256
    try {
      for await (const chunk of req) {
        byteSize += chunk.length
        if (byteSize > maxUploadBytes) throw new HttpError(413, 'Filen er større enn tillatt grense.')
        hash.update(chunk)
        if (!stream.write(chunk)) await once(stream, 'drain')
      }
      stream.end()
      await once(stream, 'finish')
      sha256 = hash.digest('hex').toUpperCase()
      if (kind === 'dataset_image') {
        const existing = db.prepare(`SELECT * FROM files
          WHERE owner_user_id=? AND kind='dataset_image' AND sha256=? AND byte_size=?
          ORDER BY created_at, id LIMIT 1`).get(user.id, sha256, byteSize)
        if (existing && existsSync(resolve(uploads, existing.stored_name))) {
          unlinkSync(tempPath)
          return existing
        }
      }
      renameSync(tempPath, finalPath)
    } catch (error) {
      stream.destroy()
      if (existsSync(tempPath)) unlinkSync(tempPath)
      throw error
    }
    const createdAt = nowIso()
    try {
      db.prepare(`
        INSERT INTO files (id, owner_user_id, job_id, segment_id, observation_id, kind, original_name, stored_name, content_type, byte_size, sha256, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(id, user.id, jobId || null, segmentId || null, observationId || null, kind, originalName, storedName,
        optionalText(contentType || 'application/octet-stream', 255), byteSize, sha256, createdAt)
    } catch (error) {
      if (existsSync(finalPath)) unlinkSync(finalPath)
      throw error
    }
    return db.prepare('SELECT * FROM files WHERE id = ?').get(id)
  }

  async function requireStoredArtifactFile(user, fileId, { label, kinds, exactName = '' }) {
    const id = requireText(fileId, `${label} fil-ID`, 160)
    const file = db.prepare('SELECT * FROM files WHERE id=?').get(id)
    if (!file || !kinds.includes(file.kind)) throw new HttpError(409, `${label} mangler eller har feil filtypekategori.`)
    if (user.role !== 'admin' && file.owner_user_id !== user.id) throw new HttpError(403, `${label} tilhører en annen bruker.`)
    if (exactName && file.original_name.toLowerCase() !== exactName.toLowerCase()) {
      throw new HttpError(409, `${label} må være filen ${exactName}.`)
    }
    const filePath = resolve(uploads, file.stored_name)
    if (!existsSync(filePath) || statSync(filePath).size !== Number(file.byte_size) || Number(file.byte_size) <= 0) {
      throw new HttpError(409, `${label} mangler, er tom eller har feil filstørrelse på disk.`)
    }
    if (await sha256File(filePath) !== file.sha256) throw new HttpError(409, `${label} har endrede bytes på disk.`)
    return file
  }

  async function deployOperationalModel({ sourceWeightsPath, weightsSha256, contractBytes, contractSha256, activationId, activatedAt }) {
    mkdirSync(operationalModels, { recursive: true })
    mkdirSync(operationalModelBackups, { recursive: true })
    const suffix = `${activatedAt.replace(/[^0-9]/g, '').slice(0, 17)}-${activationId}`
    const temporaryWeightsPath = resolve(operationalModels, `.best-${activationId}.tmp`)
    const temporaryContractPath = resolve(operationalModels, `.model-contract-${activationId}.tmp`)
    const previousWeightsPath = existsSync(operationalWeightsPath)
      ? resolve(operationalModelBackups, `best-${suffix}.pt`)
      : null
    const previousContractPath = existsSync(operationalContractPath)
      ? resolve(operationalModelBackups, `model-contract-${suffix}.json`)
      : null
    const previousWeightsSha256 = previousWeightsPath ? await sha256File(operationalWeightsPath) : null
    const previousContractSha256 = previousContractPath ? await sha256File(operationalContractPath) : null
    let newWeightsInstalled = false
    let newContractInstalled = false

    const restore = () => {
      if (newContractInstalled && existsSync(operationalContractPath)) unlinkSync(operationalContractPath)
      if (newWeightsInstalled && existsSync(operationalWeightsPath)) unlinkSync(operationalWeightsPath)
      if (previousWeightsPath && existsSync(previousWeightsPath)) renameSync(previousWeightsPath, operationalWeightsPath)
      if (previousContractPath && existsSync(previousContractPath)) renameSync(previousContractPath, operationalContractPath)
      if (existsSync(temporaryWeightsPath)) unlinkSync(temporaryWeightsPath)
      if (existsSync(temporaryContractPath)) unlinkSync(temporaryContractPath)
    }

    try {
      if (existsSync(temporaryWeightsPath) || existsSync(temporaryContractPath)) {
        throw new HttpError(409, 'En midlertidig aktiveringsfil finnes allerede.')
      }
      copyFileSync(sourceWeightsPath, temporaryWeightsPath)
      writeFileSync(temporaryContractPath, contractBytes, { flag: 'wx' })
      if (await sha256File(temporaryWeightsPath) !== weightsSha256) {
        throw new HttpError(409, 'Kandidatvektene endret seg under klargjøring av aktiveringen.')
      }
      if (await sha256File(temporaryContractPath) !== contractSha256) {
        throw new HttpError(500, 'Modellkontrakten besto ikke integritetskontrollen.')
      }
      if (previousContractPath) renameSync(operationalContractPath, previousContractPath)
      if (previousWeightsPath) renameSync(operationalWeightsPath, previousWeightsPath)
      renameSync(temporaryWeightsPath, operationalWeightsPath)
      newWeightsInstalled = true
      renameSync(temporaryContractPath, operationalContractPath)
      newContractInstalled = true
    } catch (error) {
      try { restore() } catch (restoreError) {
        console.error('Kunne ikke gjenopprette forrige operasjonelle modell etter aktiveringsfeil.', restoreError)
      }
      throw error
    }

    return {
      backupManifest: {
        previousWeights: previousWeightsPath ? { fileName: basename(previousWeightsPath), sha256: previousWeightsSha256 } : null,
        previousContract: previousContractPath ? { fileName: basename(previousContractPath), sha256: previousContractSha256 } : null,
      },
      rollback: restore,
    }
  }

  function storeGeneratedPdf({ user, jobId, filename, bytes }) {
    jobRowFor(user, jobId)
    const buffer = Buffer.from(bytes)
    if (!buffer.length || buffer.subarray(0, 4).toString('ascii') !== '%PDF') {
      throw new HttpError(500, 'Serveren genererte ikke en gyldig PDF-fil.')
    }
    const id = randomUUID()
    const storedName = `${id}.pdf`
    const finalPath = resolve(uploads, storedName)
    const originalName = basename(requireText(filename, 'Filnavn', 255))
    const sha256 = createHash('sha256').update(buffer).digest('hex').toUpperCase()
    writeFileSync(finalPath, buffer, { flag: 'wx' })
    try {
      db.prepare(`
        INSERT INTO files (id, owner_user_id, job_id, segment_id, observation_id, kind, original_name, stored_name, content_type, byte_size, sha256, created_at)
        VALUES (?, ?, ?, NULL, NULL, 'report_pdf', ?, ?, 'application/pdf', ?, ?, ?)
      `).run(id, user.id, jobId, originalName, storedName, buffer.length, sha256, nowIso())
    } catch (error) {
      if (existsSync(finalPath)) unlinkSync(finalPath)
      throw error
    }
    return db.prepare('SELECT * FROM files WHERE id = ?').get(id)
  }

  function reportPhotoBase64(snapshot, jobId) {
    const result = {}
    const fileIds = [...new Set((snapshot.observations || []).map(observation => observation.photoFileId).filter(Boolean))]
    for (const fileId of fileIds) {
      const file = db.prepare('SELECT * FROM files WHERE id = ?').get(fileId)
      if (!file || file.job_id !== jobId || file.kind !== 'image') {
        throw new HttpError(409, `Observasjonsfoto ${fileId} mangler eller tilhører feil oppdrag.`)
      }
      const path = resolve(uploads, file.stored_name)
      if (!existsSync(path)) throw new HttpError(409, `Observasjonsfoto ${fileId} mangler på lagringsmediet.`)
      result[fileId] = readFileSync(path).toString('base64')
    }
    return result
  }

  const server = createServer(async (req, res) => {
    const headers = corsHeaders(req)
    try {
      const url = new URL(req.url || '/', 'http://localhost')
      const pathname = url.pathname

      if (req.method === 'OPTIONS') {
        res.writeHead(204, { ...headers, 'access-control-allow-methods': 'GET,POST,PATCH,DELETE,OPTIONS', 'access-control-allow-headers': 'content-type,x-file-name,x-file-kind' })
        return res.end()
      }

      if (req.method === 'GET' && pathname === '/api/health') {
        const users = db.prepare('SELECT COUNT(*) AS count FROM users').get().count
        return sendJson(res, 200, { status: 'ok', service: 'rorinspektor-app-api', requiresBootstrap: users === 0 }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/auth/login') {
        assertMutationOrigin(req)
        const body = await readJson(req)
        const user = db.prepare('SELECT * FROM users WHERE email = ? AND disabled = 0').get(normalizeEmail(body.email))
        if (!user || !verifyPassword(body.password, user.password_salt, user.password_hash)) throw new HttpError(401, 'Feil e-post eller passord.')
        const token = createSession(user.id)
        return sendJson(res, 200, { user: publicUser(user) }, { ...headers, 'set-cookie': sessionCookie(token, { secure: secureCookies, maxAgeSeconds: Math.floor(sessionTtlMs / 1000) }) })
      }

      if (req.method === 'POST' && pathname === '/api/auth/logout') {
        assertMutationOrigin(req)
        const token = parseCookies(req.headers.cookie).ri_session
        if (token) db.prepare('DELETE FROM sessions WHERE token_hash = ?').run(tokenHash(token))
        return sendJson(res, 200, { ok: true }, { ...headers, 'set-cookie': clearSessionCookie({ secure: secureCookies }) })
      }

      if (req.method === 'GET' && pathname === '/api/auth/me') {
        return sendJson(res, 200, { user: publicUser(authenticate(req)) }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/users') {
        assertMutationOrigin(req)
        const currentUser = authenticate(req)
        requireRole(currentUser, ['admin'])
        const body = await readJson(req)
        const roleName = String(body.role || 'inspector')
        if (!ROLES.has(roleName)) throw new HttpError(400, 'Ugyldig rolle.')
        const email = normalizeEmail(body.email)
        if (!email.includes('@')) throw new HttpError(400, 'Ugyldig e-postadresse.')
        const password = passwordRecord(body.password)
        const id = randomUUID()
        const timestamp = nowIso()
        try {
          db.prepare(`INSERT INTO users (id, email, full_name, role, password_salt, password_hash, created_at, updated_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?)`)
            .run(id, email, requireText(body.fullName, 'Navn', 160), roleName, password.salt, password.hash, timestamp, timestamp)
        } catch (error) {
          if (String(error.message).includes('UNIQUE')) throw new HttpError(409, 'E-postadressen finnes allerede.')
          throw error
        }
        return sendJson(res, 201, { user: publicUser(db.prepare('SELECT * FROM users WHERE id = ?').get(id)) }, headers)
      }

      if (req.method === 'GET' && pathname === '/api/jobs') {
        const user = authenticate(req)
        const rows = user.role === 'admin'
          ? db.prepare('SELECT * FROM jobs ORDER BY inspection_date DESC, created_at DESC').all()
          : db.prepare('SELECT * FROM jobs WHERE owner_user_id = ? OR assigned_user_id = ? ORDER BY inspection_date DESC, created_at DESC').all(user.id, user.id)
        return sendJson(res, 200, { jobs: rows.map(mapJob) }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/jobs') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const body = await readJson(req)
        const id = optionalText(body.id, 160) || randomUUID()
        const timestamp = nowIso()
        const status = ['aktiv', 'fullfort', 'sendt', 'arkivert'].includes(body.status) ? body.status : 'aktiv'
        db.prepare(`
          INSERT INTO jobs (id, owner_user_id, assigned_user_id, oppdrag_nr, address, customer, contact, company, operator_name, email, phone,
            marking, present_person, customer_reference, description, inspection_date, status, created_at, updated_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        `).run(id, user.id, optionalText(body.assignedUserId, 160) || null, optionalText(body.oppdragNr, 160), optionalText(body.addr, 500),
          optionalText(body.kunde, 300), optionalText(body.kontakt, 300), optionalText(body.firma, 300), optionalText(body.operatør, 300),
          optionalText(body.epost, 300), optionalText(body.telefon, 80), optionalText(body.merking, 300), optionalText(body.tilStede, 300),
          optionalText(body.vaarRef, 300), optionalText(body.beskrivelse, 4000), optionalText(body.dato, 32) || timestamp.slice(0, 10), status, timestamp, timestamp)
        return sendJson(res, 201, { job: mapJob(db.prepare('SELECT * FROM jobs WHERE id = ?').get(id)) }, headers)
      }

      let params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)\/sync$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const body = await readJson(req)
        const snapshot = body.job || body
        if (String(snapshot.id || '') !== params.jobId) throw new HttpError(400, 'Oppdrags-ID i URL og innhold er ikke lik.')
        const existingJob = db.prepare('SELECT * FROM jobs WHERE id = ?').get(params.jobId)
        if (existingJob) jobRowFor(user, params.jobId)
        const segments = Array.isArray(snapshot.segmenter) ? snapshot.segmenter : []
        const timestamp = nowIso()

        for (const segment of segments) {
          const segmentId = requireText(segment.id, 'Segment-ID', 160)
          const existingSegment = db.prepare('SELECT job_id FROM segments WHERE id = ?').get(segmentId)
          if (existingSegment && existingSegment.job_id !== params.jobId) throw new HttpError(409, `Segment-ID ${segmentId} tilhører et annet oppdrag.`)
          for (const observation of Array.isArray(segment.obs) ? segment.obs : []) {
            const observationId = requireText(observation.id, 'Observasjons-ID', 160)
            const existingObservation = db.prepare('SELECT job_id FROM observations WHERE id = ?').get(observationId)
            if (existingObservation && existingObservation.job_id !== params.jobId) throw new HttpError(409, `Observasjons-ID ${observationId} tilhører et annet oppdrag.`)
          }
        }

        db.exec('BEGIN IMMEDIATE')
        try {
          const status = ['aktiv', 'fullfort', 'sendt', 'arkivert'].includes(snapshot.status) ? snapshot.status : 'aktiv'
          db.prepare(`INSERT INTO jobs (id, owner_user_id, assigned_user_id, oppdrag_nr, address, customer, contact, company, operator_name, email, phone, marking, present_person, customer_reference, description, inspection_date, status, created_at, updated_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                      ON CONFLICT(id) DO UPDATE SET assigned_user_id=excluded.assigned_user_id, oppdrag_nr=excluded.oppdrag_nr, address=excluded.address,
                        customer=excluded.customer, contact=excluded.contact, company=excluded.company, operator_name=excluded.operator_name,
                        email=excluded.email, phone=excluded.phone, marking=excluded.marking, present_person=excluded.present_person,
                        customer_reference=excluded.customer_reference, description=excluded.description, inspection_date=excluded.inspection_date,
                        status=excluded.status, updated_at=excluded.updated_at`)
            .run(params.jobId, existingJob?.owner_user_id || user.id, optionalText(snapshot.assignedUserId, 160) || null,
              optionalText(snapshot.oppdragNr, 160), optionalText(snapshot.addr, 500), optionalText(snapshot.kunde, 300), optionalText(snapshot.kontakt, 300),
              optionalText(snapshot.firma, 300), optionalText(snapshot.operatør, 300), optionalText(snapshot.epost, 300), optionalText(snapshot.telefon, 80),
              optionalText(snapshot.merking, 300), optionalText(snapshot.tilStede, 300), optionalText(snapshot.vaarRef, 300), optionalText(snapshot.beskrivelse, 4000),
              optionalText(snapshot.dato, 32) || timestamp.slice(0, 10), status, optionalText(snapshot.createdAt, 40) || timestamp, timestamp)

          let observationCount = 0
          for (const [sortOrder, segment] of segments.entries()) {
            db.prepare(`INSERT INTO segments (id, job_id, name, from_node, to_node, direction, asset_id, dimension_mm, pipe_type, material, drainage, pipe_use, prework, camera_type, length_m, speed_mps, standard, inspection_method, inspection_purpose, length_reference, surface_condition, pipe_shape, storage_medium, storage_reference, general_comment, sort_order, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET name=excluded.name, from_node=excluded.from_node, to_node=excluded.to_node,
                          direction=excluded.direction, asset_id=excluded.asset_id, dimension_mm=excluded.dimension_mm, pipe_type=excluded.pipe_type,
                          material=excluded.material, drainage=excluded.drainage, pipe_use=excluded.pipe_use, prework=excluded.prework,
                          camera_type=excluded.camera_type, length_m=excluded.length_m, speed_mps=excluded.speed_mps, standard=excluded.standard,
                          inspection_method=excluded.inspection_method, inspection_purpose=excluded.inspection_purpose,
                          length_reference=excluded.length_reference, surface_condition=excluded.surface_condition, pipe_shape=excluded.pipe_shape,
                          storage_medium=excluded.storage_medium, storage_reference=excluded.storage_reference, general_comment=excluded.general_comment,
                          sort_order=excluded.sort_order, updated_at=excluded.updated_at`)
              .run(segment.id, params.jobId, optionalText(segment.navn, 300), optionalText(segment.fraKum, 160), optionalText(segment.tilKum, 160),
                optionalText(segment.retning, 160), optionalText(segment.ledId, 160), numberOrNull(segment.dim), optionalText(segment.rortype, 160),
                optionalText(segment.material, 160), optionalText(segment.avrenning, 160), optionalText(segment.rorBruk, 160), optionalText(segment.forarbeid, 300),
                optionalText(segment.kameratype, 160), numberOrNull(segment.lengde), numberOrNull(segment.hastighet), optionalText(segment.standard, 300),
                optionalText(segment.inspeksjonsmetode, 300), optionalText(segment.inspeksjonsformal, 300), optionalText(segment.lengdeReferanse, 300),
                optionalText(segment.overflateforhold, 500), optionalText(segment.rorform, 160), optionalText(segment.lagringsmedium, 160),
                optionalText(segment.lagringsreferanse, 300), optionalText(segment.generellKommentar, 4000),
                Number.isInteger(segment.sortOrder) ? segment.sortOrder : sortOrder, optionalText(segment.createdAt, 40) || timestamp, timestamp)

            for (const observation of Array.isArray(segment.obs) ? segment.obs : []) {
              writeObservation(db, { jobId: params.jobId, segmentId: segment.id, userId: user.id, observation, timestamp })
              observationCount += 1
            }
          }

          if (body.replaceChildren === true) {
            const segmentIds = segments.map(segment => segment.id)
            if (segmentIds.length) {
              const placeholders = segmentIds.map(() => '?').join(',')
              db.prepare(`DELETE FROM segments WHERE job_id = ? AND id NOT IN (${placeholders})`).run(params.jobId, ...segmentIds)
            } else {
              db.prepare('DELETE FROM segments WHERE job_id = ?').run(params.jobId)
            }
            for (const segment of segments) {
              const observationIds = (Array.isArray(segment.obs) ? segment.obs : []).map(observation => observation.id)
              if (observationIds.length) {
                const placeholders = observationIds.map(() => '?').join(',')
                db.prepare(`DELETE FROM observations WHERE job_id = ? AND segment_id = ? AND id NOT IN (${placeholders})`)
                  .run(params.jobId, segment.id, ...observationIds)
              } else {
                db.prepare('DELETE FROM observations WHERE job_id = ? AND segment_id = ?').run(params.jobId, segment.id)
              }
            }
          }
          db.exec('COMMIT')
          return sendJson(res, existingJob ? 200 : 201, {
            job: mapJob(db.prepare('SELECT * FROM jobs WHERE id = ?').get(params.jobId)),
            synced: { segments: segments.length, observations: observationCount },
          }, headers)
        } catch (error) {
          db.exec('ROLLBACK')
          throw error
        }
      }

      params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)\/segments\/(?<segmentId>[^/]+)\/review-observations$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        jobRowFor(user, params.jobId)
        const body = await readJson(req)
        const { jobId, segmentId } = params
        if (!Array.isArray(body?.observations) || !body.observations.length) {
          throw new HttpError(400, 'Minst én bekreftet observasjon kreves.')
        }
        const timestamp = nowIso()
        const observations = db.prepare('SELECT * FROM observations WHERE job_id=? AND segment_id=? ORDER BY rowid')
        db.exec('BEGIN IMMEDIATE')
        let saved
        try {
          if (!db.prepare('SELECT id FROM segments WHERE job_id=? AND id=?').get(jobId, segmentId)) {
            throw new HttpError(404, 'Fant ikke rørstrekket i oppdraget.')
          }
          const findExisting = db.prepare('SELECT job_id, segment_id, source_file_id FROM observations WHERE id=?')
          for (const observation of body.observations) {
            const id = requireText(observation?.id, 'Observasjons-ID', 160)
            if (!id.startsWith('OBS-REVIEW-') || observation.status !== 'confirmed') {
              throw new HttpError(400, 'Bare bekreftede AI-funn kan lagres her.')
            }
            const existing = findExisting.get(id)
            if (existing && (existing.job_id !== jobId || existing.segment_id !== segmentId)) {
              throw new HttpError(409, 'Observasjonen er knyttet til et annet rørstrekk.')
            }
            writeObservation(db, { jobId, segmentId, userId: user.id, timestamp,
              observation: { ...observation, id, sourceFileId: existing?.source_file_id } })
          }
          db.prepare('UPDATE jobs SET updated_at=? WHERE id=?').run(timestamp, jobId)
          saved = observations.all(jobId, segmentId).map(mapObservation)
          db.exec('COMMIT')
        } catch (error) {
          db.exec('ROLLBACK')
          throw error
        }
        return sendJson(res, 200, { observations: saved }, headers)
      }

      params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)$/)
      if (params && req.method === 'GET') {
        const user = authenticate(req)
        const row = jobRowFor(user, params.jobId)
        const segments = db.prepare('SELECT * FROM segments WHERE job_id = ? ORDER BY sort_order, created_at').all(row.id).map(mapSegment)
        const observations = db.prepare('SELECT * FROM observations WHERE job_id = ? ORDER BY distance_m, created_at').all(row.id).map(mapObservation)
        const reports = db.prepare('SELECT * FROM reports WHERE job_id = ? ORDER BY version DESC').all(row.id).map(mapReport)
        const files = db.prepare('SELECT id, job_id AS jobId, segment_id AS segmentId, observation_id AS observationId, kind, original_name AS originalName, content_type AS contentType, byte_size AS byteSize, sha256, created_at AS createdAt FROM files WHERE job_id = ? ORDER BY created_at').all(row.id)
        return sendJson(res, 200, { job: { ...mapJob(row), segmenter: segments }, observations, reports, files }, headers)
      }

      if (params && req.method === 'PATCH') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const current = jobRowFor(user, params.jobId)
        const body = await readJson(req)
        const merged = { ...mapJob(current), ...body }
        const status = ['aktiv', 'fullfort', 'sendt', 'arkivert'].includes(merged.status) ? merged.status : current.status
        const timestamp = nowIso()
        db.prepare(`UPDATE jobs SET assigned_user_id=?, oppdrag_nr=?, address=?, customer=?, contact=?, company=?, operator_name=?, email=?, phone=?, marking=?, present_person=?, customer_reference=?, description=?, inspection_date=?, status=?, updated_at=? WHERE id=?`)
          .run(optionalText(merged.assignedUserId, 160) || null, optionalText(merged.oppdragNr, 160), optionalText(merged.addr, 500), optionalText(merged.kunde, 300),
            optionalText(merged.kontakt, 300), optionalText(merged.firma, 300), optionalText(merged.operatør, 300), optionalText(merged.epost, 300), optionalText(merged.telefon, 80),
            optionalText(merged.merking, 300), optionalText(merged.tilStede, 300), optionalText(merged.vaarRef, 300), optionalText(merged.beskrivelse, 4000),
            optionalText(merged.dato, 32), status, timestamp, current.id)
        return sendJson(res, 200, { job: mapJob(db.prepare('SELECT * FROM jobs WHERE id = ?').get(current.id)) }, headers)
      }

      if (params && req.method === 'DELETE') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const row = jobRowFor(user, params.jobId)
        if (user.role !== 'admin' && row.owner_user_id !== user.id) throw new HttpError(403, 'Bare eier eller administrator kan slette oppdraget.')
        db.prepare('DELETE FROM jobs WHERE id = ?').run(row.id)
        return sendJson(res, 200, { ok: true }, headers)
      }

      params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)\/segments$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        jobRowFor(user, params.jobId)
        const body = await readJson(req)
        const id = optionalText(body.id, 160) || randomUUID()
        const timestamp = nowIso()
        db.prepare(`INSERT INTO segments (id, job_id, name, from_node, to_node, direction, asset_id, dimension_mm, pipe_type, material, drainage, pipe_use, prework, camera_type, length_m, speed_mps, standard, inspection_method, inspection_purpose, length_reference, surface_condition, pipe_shape, storage_medium, storage_reference, general_comment, sort_order, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
          .run(id, params.jobId, optionalText(body.navn, 300), optionalText(body.fraKum, 160), optionalText(body.tilKum, 160), optionalText(body.retning, 160),
            optionalText(body.ledId, 160), numberOrNull(body.dim), optionalText(body.rortype, 160), optionalText(body.material, 160), optionalText(body.avrenning, 160),
            optionalText(body.rorBruk, 160), optionalText(body.forarbeid, 300), optionalText(body.kameratype, 160), numberOrNull(body.lengde), numberOrNull(body.hastighet),
            optionalText(body.standard, 300), optionalText(body.inspeksjonsmetode, 300), optionalText(body.inspeksjonsformal, 300),
            optionalText(body.lengdeReferanse, 300), optionalText(body.overflateforhold, 500), optionalText(body.rorform, 160),
            optionalText(body.lagringsmedium, 160), optionalText(body.lagringsreferanse, 300), optionalText(body.generellKommentar, 4000),
            Number.isInteger(body.sortOrder) ? body.sortOrder : 0, timestamp, timestamp)
        return sendJson(res, 201, { segment: mapSegment(db.prepare('SELECT * FROM segments WHERE id = ?').get(id)) }, headers)
      }

      params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)\/observations$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        jobRowFor(user, params.jobId)
        const body = await readJson(req)
        const id = optionalText(body.id, 160) || randomUUID()
        const timestamp = nowIso()
        const bbox = body.bbox || null
        const status = ['pending', 'confirmed', 'rejected'].includes(body.status) ? body.status : 'pending'
        db.prepare(`INSERT INTO observations (id, job_id, segment_id, created_by_user_id, observation_type, code, name, severity, clock_position, note, distance_m, frame_time_s, confidence, status, bbox_cx, bbox_cy, bbox_w, bbox_h, source_file_id, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
          .run(id, params.jobId, optionalText(body.segmentId, 160) || null, user.id, requireText(body.type || body.observation_type, 'Observasjonstype', 160),
            optionalText(body.kode, 40), optionalText(body.navn, 300), numberOrNull(body.grad), optionalText(body.klokke, 40), optionalText(body.merknad, 4000),
            numberOrNull(body.avstand), numberOrNull(body.frameTime), numberOrNull(body.confidence), status,
            bbox ? numberOrNull(bbox.cx) : null, bbox ? numberOrNull(bbox.cy) : null, bbox ? numberOrNull(bbox.w) : null, bbox ? numberOrNull(bbox.h) : null,
            optionalText(body.sourceFileId, 160) || null, timestamp, timestamp)
        return sendJson(res, 201, { observation: mapObservation(db.prepare('SELECT * FROM observations WHERE id = ?').get(id)) }, headers)
      }

      params = route(pathname, /^\/api\/jobs\/(?<jobId>[^/]+)\/reports$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        jobRowFor(user, params.jobId)
        const body = await readJson(req)
        if (body.content?.schemaVersion !== REPORT_SCHEMA_VERSION) {
          throw new HttpError(400, `Rapportutkastet må bruke rapportsnapshot versjon ${REPORT_SCHEMA_VERSION}.`)
        }
        if (String(body.content?.job?.id || '') !== params.jobId) {
          throw new HttpError(400, 'Oppdrags-ID i rapportsnapshotet samsvarer ikke med rapportens oppdrag.')
        }
        const version = db.prepare('SELECT COALESCE(MAX(version), 0) + 1 AS version FROM reports WHERE job_id = ?').get(params.jobId).version
        const id = randomUUID()
        const timestamp = nowIso()
        db.prepare(`INSERT INTO reports (id, job_id, created_by_user_id, version, status, standard, title, summary, content_json, created_at)
                    VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)`)
          .run(id, params.jobId, user.id, version, optionalText(body.standard, 300), optionalText(body.title, 500), optionalText(body.summary, 10000), json(body.content, {}), timestamp)
        return sendJson(res, 201, { report: mapReport(db.prepare('SELECT * FROM reports WHERE id = ?').get(id)) }, headers)
      }

      params = route(pathname, /^\/api\/reports\/(?<reportId>[^/]+)\/approve$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const report = db.prepare('SELECT * FROM reports WHERE id = ?').get(params.reportId)
        if (!report) throw new HttpError(404, 'Rapporten finnes ikke.')
        jobRowFor(user, report.job_id)
        const body = await readJson(req)
        if (report.status !== 'draft') throw new HttpError(409, 'Bare et rapportutkast kan godkjennes.')
        if (body.confirmed !== true) throw new HttpError(400, 'Operatørkontrollen må bekreftes eksplisitt.')
        if (body.checklistVersion !== REPORT_REVIEW_CHECKLIST_VERSION || !approvalChecklistComplete(body.checklist)) {
          throw new HttpError(400, 'Alle punktene i operatørens kontrolliste må bekreftes før godkjenning.')
        }
        if (!report.pdf_file_id && !report.docx_file_id) throw new HttpError(409, 'Rapporten må ha en lagret PDF- eller DOCX-fil før godkjenning.')
        const snapshot = parseJson(report.content_json, {})
        const validation = validateReportSnapshot(snapshot)
        if (!validation.valid) throw new HttpError(409, 'Rapportgrunnlaget er ikke komplett nok for godkjenning.', validation.errors)
        if (String(snapshot.job?.id || '') !== report.job_id) throw new HttpError(409, 'Rapportsnapshotet tilhører et annet oppdrag.')
        const timestamp = nowIso()
        const sourceSnapshotSha256 = createHash('sha256').update(JSON.stringify(snapshot)).digest('hex').toUpperCase()
        const approvedSnapshot = {
          ...snapshot,
          review: {
            required: true,
            status: 'approved',
            checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION,
            checklist: body.checklist,
            approvedBy: { id: user.id, fullName: user.full_name, email: user.email },
            approvedAt: timestamp,
            sourceSnapshotSha256,
          },
        }
        const pdfData = snapshotToPdfData(approvedSnapshot, reportPhotoBase64(approvedSnapshot, report.job_id))
        const pdfMeta = {
          status: 'approved', version: report.version, generatedAt: timestamp, approvedAt: timestamp,
          approvedBy: approvedSnapshot.review.approvedBy, sourceSnapshotSha256,
          gradingBasis: approvedSnapshot.gradingBasis,
        }
        const pdfBytes = buildPdfBytes(pdfData.job, pdfData.observations, pdfData.reportText, pdfMeta)
        const finalFile = storeGeneratedPdf({
          user, jobId: report.job_id, filename: reportPdfFilename(pdfData.job, pdfMeta), bytes: pdfBytes,
        })
        db.exec('BEGIN IMMEDIATE')
        try {
          db.prepare("UPDATE reports SET status='superseded' WHERE job_id=? AND status='approved' AND id<>?").run(report.job_id, report.id)
          db.prepare(`UPDATE reports SET status='approved', approved_by_user_id=?, approved_at=?, content_json=?, pdf_file_id=?,
                      review_checklist_json=?, approval_snapshot_sha256=?, approved_pdf_sha256=? WHERE id=?`)
            .run(user.id, timestamp, json(approvedSnapshot, {}), finalFile.id, json(body.checklist, {}),
              sourceSnapshotSha256, finalFile.sha256, report.id)
          db.exec('COMMIT')
        } catch (error) {
          db.exec('ROLLBACK')
          db.prepare('DELETE FROM files WHERE id = ?').run(finalFile.id)
          const finalPath = resolve(uploads, finalFile.stored_name)
          if (existsSync(finalPath)) unlinkSync(finalPath)
          throw error
        }
        return sendJson(res, 200, {
          report: mapReport(db.prepare('SELECT * FROM reports WHERE id = ?').get(report.id)),
          pdfArtifact: { id: finalFile.id, sha256: finalFile.sha256, byteSize: finalFile.byte_size },
        }, headers)
      }

      params = route(pathname, /^\/api\/reports\/(?<reportId>[^/]+)\/artifacts$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const report = db.prepare('SELECT * FROM reports WHERE id = ?').get(params.reportId)
        if (!report) throw new HttpError(404, 'Rapporten finnes ikke.')
        jobRowFor(user, report.job_id)
        if (report.status !== 'draft') throw new HttpError(409, 'Bare rapportutkast kan få nye dokumentfiler.')
        const body = await readJson(req)
        const file = db.prepare('SELECT * FROM files WHERE id = ?').get(requireText(body.fileId, 'Fil-ID', 160))
        if (!file) throw new HttpError(404, 'Dokumentfilen finnes ikke.')
        if (file.job_id !== report.job_id) throw new HttpError(409, 'Dokumentfilen tilhører et annet oppdrag.')
        if (body.kind === 'pdf' && file.kind === 'report_pdf') {
          db.prepare('UPDATE reports SET pdf_file_id = ? WHERE id = ?').run(file.id, report.id)
        } else if (body.kind === 'docx' && file.kind === 'report_docx') {
          db.prepare('UPDATE reports SET docx_file_id = ? WHERE id = ?').run(file.id, report.id)
        } else {
          throw new HttpError(400, 'Filformatet samsvarer ikke med rapporttypen.')
        }
        return sendJson(res, 200, { report: mapReport(db.prepare('SELECT * FROM reports WHERE id = ?').get(report.id)) }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/uploads') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        const file = await storeUpload(req, {
          user,
          jobId: url.searchParams.get('jobId') || null,
          segmentId: url.searchParams.get('segmentId') || null,
          observationId: url.searchParams.get('observationId') || null,
          kind: url.searchParams.get('kind') || req.headers['x-file-kind'] || 'other',
          filename: url.searchParams.get('filename') || req.headers['x-file-name'],
          contentType: req.headers['content-type'],
        })
        return sendJson(res, 201, { file: { id: file.id, jobId: file.job_id, segmentId: file.segment_id, observationId: file.observation_id, kind: file.kind, originalName: file.original_name, contentType: file.content_type, byteSize: file.byte_size, sha256: file.sha256, createdAt: file.created_at } }, headers)
      }

      params = route(pathname, /^\/api\/files\/(?<fileId>[^/]+)$/)
      if (params && req.method === 'GET') {
        const user = authenticate(req)
        const file = db.prepare('SELECT * FROM files WHERE id = ?').get(params.fileId)
        if (!file) throw new HttpError(404, 'Filen finnes ikke.')
        if (file.job_id) jobRowFor(user, file.job_id)
        else if (file.kind === 'dataset_image' && ['admin', 'inspector'].includes(user.role)) {
          // Dataset images are shared between the roles that curate the common training set.
        } else if (user.role !== 'admin' && file.owner_user_id !== user.id) throw new HttpError(403, 'Du har ikke tilgang til filen.')
        const filePath = resolve(uploads, file.stored_name)
        const size = statSync(filePath).size
        const range = req.headers.range?.match(/^bytes=(\d*)-(\d*)$/)
        if (range) {
          const start = range[1] ? Number(range[1]) : 0
          const end = range[2] ? Math.min(Number(range[2]), size - 1) : size - 1
          if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end < start || start >= size) throw new HttpError(416, 'Ugyldig byteområde.')
          res.writeHead(206, { ...headers, 'content-type': file.content_type, 'content-length': end - start + 1, 'content-range': `bytes ${start}-${end}/${size}`, 'accept-ranges': 'bytes', 'content-disposition': `inline; filename*=UTF-8''${encodeURIComponent(file.original_name)}` })
          return createReadStream(filePath, { start, end }).pipe(res)
        }
        res.writeHead(200, { ...headers, 'content-type': file.content_type, 'content-length': size, 'accept-ranges': 'bytes', 'content-disposition': `inline; filename*=UTF-8''${encodeURIComponent(file.original_name)}` })
        return createReadStream(filePath).pipe(res)
      }

      if (req.method === 'GET' && pathname === '/api/review-queues') {
        authenticate(req)
        const queues = db.prepare(`
          SELECT q.*,
            COUNT(i.id) AS item_count,
            SUM(CASE WHEN i.decision='PENDING' THEN 1 ELSE 0 END) AS pending_count,
            SUM(CASE WHEN i.decision<>'PENDING' THEN 1 ELSE 0 END) AS reviewed_count,
            SUM(CASE WHEN i.promoted_dataset_item_id IS NOT NULL THEN 1 ELSE 0 END) AS promoted_count
          FROM review_queues q
          LEFT JOIN review_queue_items i ON i.review_queue_id=q.id
          GROUP BY q.id
          ORDER BY q.created_at DESC
        `).all().map(mapReviewQueue)
        return sendJson(res, 200, { queues }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/review-queues') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const body = await readJson(req)
        const sourceSha256 = requireSha256(body.sourceSha256, 'Køfilens SHA-256')
        const existing = db.prepare('SELECT * FROM review_queues WHERE source_sha256=?').get(sourceSha256)
        if (existing) return sendJson(res, 200, { queue: mapReviewQueue(existing), idempotent: true }, headers)
        const schemaVersion = Number(body.schemaVersion)
        if (!Number.isSafeInteger(schemaVersion) || schemaVersion < 1) throw new HttpError(400, 'Ugyldig versjon for importmanifestet.')
        const id = optionalText(body.id, 160) || randomUUID()
        const name = requireText(body.name, 'Kønavn', 300)
        const sourceName = requireText(body.sourceName, 'Kildenavn', 500)
        if (db.prepare('SELECT 1 FROM review_queues WHERE id=?').get(id)) throw new HttpError(409, 'Review-køens ID er allerede i bruk.')
        const timestamp = nowIso()
        const importBackup = await createVerifiedDatabaseBackup('review-import', sourceSha256, timestamp)
        db.prepare(`INSERT INTO review_queues
          (id, created_by_user_id, name, schema_version, source_name, source_sha256, status, created_at,
           import_backup_name, import_backup_sha256, import_backup_size_bytes, import_backup_created_at, cutover_at)
          VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, '')`)
          .run(id, user.id, name, schemaVersion, sourceName, sourceSha256, timestamp,
            importBackup.fileName, importBackup.sha256, importBackup.sizeBytes, importBackup.createdAt)
        return sendJson(res, 201, { queue: mapReviewQueue(db.prepare('SELECT * FROM review_queues WHERE id=?').get(id)), idempotent: false }, headers)
      }

      params = route(pathname, /^\/api\/review-queues\/(?<queueId>[^/]+)\/items$/)
      if (params && req.method === 'GET') {
        authenticate(req)
        const queue = db.prepare('SELECT * FROM review_queues WHERE id=?').get(params.queueId)
        if (!queue) throw new HttpError(404, 'Vurderingskøen finnes ikke.')
        const decision = url.searchParams.get('decision')
        if (decision && !REVIEW_DECISIONS.has(decision)) throw new HttpError(400, 'Ugyldig beslutningsfilter.')
        const rows = decision
          ? db.prepare('SELECT * FROM review_queue_items WHERE review_queue_id=? AND decision=? ORDER BY review_id').all(queue.id, decision)
          : db.prepare('SELECT * FROM review_queue_items WHERE review_queue_id=? ORDER BY review_id').all(queue.id)
        return sendJson(res, 200, { queue: mapReviewQueue(queue), items: rows.map(mapReviewQueueItem) }, headers)
      }

      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const queue = db.prepare('SELECT * FROM review_queues WHERE id=?').get(params.queueId)
        if (!queue) throw new HttpError(404, 'Vurderingskøen finnes ikke.')
        if (queue.status !== 'active') throw new HttpError(409, 'En arkivert vurderingskø kan ikke endres.')
        if (queue.cutover_at) throw new HttpError(409, 'Importen er avsluttet. Nye poster kan ikke legges til etter cutover.')
        const body = await readJson(req)
        const reviewId = requireText(body.reviewId, 'Review-ID', 160)
        const identity = checkedVideoIdentity(body)
        const imageFile = db.prepare('SELECT * FROM files WHERE id=?').get(requireText(body.imageFileId, 'Bildefil-ID', 160))
        if (!imageFile || imageFile.kind !== 'dataset_image') throw new HttpError(400, 'Købildet må være lastet opp som dataset_image.')
        if (imageFile.owner_user_id !== user.id && user.role !== 'admin') throw new HttpError(403, 'Købildet tilhører en annen bruker.')
        const sourceImageSha256 = requireSha256(body.sourceImageSha256, 'Bildefilens SHA-256')
        if (imageFile.sha256 !== sourceImageSha256) throw new HttpError(409, 'Bildefilens SHA-256 samsvarer ikke med importmanifestet.')
        const allowedDecisions = normalizeAllowedDecisions(body.allowedDecisions)
        const validated = validateReviewAnnotations(body.decision, body.annotations)
        if (validated.decision !== 'PENDING' && !allowedDecisions.includes(validated.decision)) {
          throw new HttpError(400, 'Beslutningen er ikke tillatt for denne køposten.')
        }
        if (unresolvedVideoLink(identity) && REVIEW_PROMOTABLE_DECISIONS.has(validated.decision)) throw new HttpError(400, 'Uavklart videoidentitet; kun PENDING/EXCLUDE.')
        if (identity.videoLinkStatus === 'tvetydig' && REVIEW_PROMOTABLE_DECISIONS.has(validated.decision)) throw new HttpError(400, 'Tvetydig video må vurderes i appen etter import.')
        const suggestedDecision = normalizeSuggestedDecision(body.suggestedDecision, allowedDecisions, validated.decision)
        const boxRule = optionalText(body.boxRule, 4000)
        const reviewerNote = optionalText(body.reviewerNote, 4000)
        const immutable = {
          imageFileId: imageFile.id,
          inspectionGroup: requireText(body.inspectionGroup, 'Inspeksjonsgruppe', 300),
          observationBundle: optionalText(body.observationBundle, 300),
          sourceImagePath: requireText(body.sourceImagePath, 'Kildebildesti', 2000),
          sourceImageSha256,
        }
        const existing = db.prepare('SELECT * FROM review_queue_items WHERE review_queue_id=? AND review_id=?').get(queue.id, reviewId)
        if (existing) {
          const same = existing.image_file_id === immutable.imageFileId
            && existing.inspection_group === immutable.inspectionGroup
            && existing.observation_bundle === immutable.observationBundle
            && existing.source_image_path === immutable.sourceImagePath
            && existing.source_image_sha256 === immutable.sourceImageSha256
            && JSON.stringify(parseJson(existing.allowed_decisions_json, [])) === JSON.stringify(allowedDecisions)
            && existing.box_rule === boxRule
            && existing.decision === validated.decision
            && (existing.suggested_decision || '') === suggestedDecision
            && JSON.stringify(parseJson(existing.annotations_json, [])) === JSON.stringify(validated.annotations)
            && existing.reviewer_note === reviewerNote
            && JSON.stringify(videoValues(mapVideoIdentity(existing))) === JSON.stringify(videoValues(identity))
            && !existing.invalidated_reason
          if (!same) throw new HttpError(409, `Review-ID ${reviewId} finnes allerede med annet kildegrunnlag.`)
          return sendJson(res, 200, { item: mapReviewQueueItem(existing), idempotent: true }, headers)
        }
        const duplicateImage = db.prepare('SELECT review_id, inspection_group, source_image_path FROM review_queue_items WHERE review_queue_id=? AND source_image_sha256=?')
          .get(queue.id, immutable.sourceImageSha256)
        if (duplicateImage) {
          throw new HttpError(409, `Bildefilen finnes allerede i køen som ${duplicateImage.review_id}. Samme SHA-256 kan ikke importeres under flere review-ID-er.`)
        }
        const id = randomUUID()
        const timestamp = nowIso()
        const reviewed = validated.decision === 'PENDING' ? null : timestamp
        db.prepare(`INSERT INTO review_queue_items
          (id, review_queue_id, review_id, image_file_id, inspection_group, observation_bundle, source_image_path,
           source_image_sha256, allowed_decisions_json, box_rule, decision, suggested_decision, annotations_json, reviewer_note,
           reviewed_by_user_id, reviewed_at, revision, created_at, updated_at, video_id, video_sha256, video_link_status, video_link_notes, report_group)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)`)
          .run(id, queue.id, reviewId, immutable.imageFileId, immutable.inspectionGroup, immutable.observationBundle,
            immutable.sourceImagePath, immutable.sourceImageSha256, json(allowedDecisions, []), boxRule,
            validated.decision, suggestedDecision, json(validated.annotations, []), reviewerNote,
            reviewed ? user.id : null, reviewed, timestamp, timestamp, ...videoValues(identity))
        return sendJson(res, 201, { item: mapReviewQueueItem(db.prepare('SELECT * FROM review_queue_items WHERE id=?').get(id)), idempotent: false }, headers)
      }

      params = route(pathname, /^\/api\/review-queues\/(?<queueId>[^/]+)\/cutover$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const queue = db.prepare('SELECT * FROM review_queues WHERE id=?').get(params.queueId)
        if (!queue) throw new HttpError(404, 'Vurderingskøen finnes ikke.')
        if (queue.status !== 'active') throw new HttpError(409, 'En arkivert vurderingskø kan ikke aktiveres.')
        const body = await readJson(req)
        if (body.confirmed !== true) throw new HttpError(400, 'Cutover krever uttrykkelig bekreftelse.')

        const stats = db.prepare(`SELECT
          COUNT(*) AS item_count,
          SUM(CASE WHEN decision='PENDING' THEN 1 ELSE 0 END) AS pending_count,
          COUNT(DISTINCT inspection_group) AS inspection_group_count,
          COUNT(DISTINCT NULLIF(observation_bundle,'')) AS observation_bundle_count
          FROM review_queue_items WHERE review_queue_id=?`).get(queue.id)
        const actual = {
          itemCount: Number(stats.item_count || 0),
          pendingCount: Number(stats.pending_count || 0),
          inspectionGroupCount: Number(stats.inspection_group_count || 0),
          observationBundleCount: Number(stats.observation_bundle_count || 0),
        }
        const expected = {
          itemCount: Number(body.expectedItemCount),
          pendingCount: Number(body.expectedPendingCount),
          inspectionGroupCount: Number(body.expectedInspectionGroupCount),
          observationBundleCount: Number(body.expectedObservationBundleCount),
        }
        if (Object.values(expected).some(value => !Number.isSafeInteger(value) || value < 0)) {
          throw new HttpError(400, 'Cutover krever forventet antall poster, ventende, inspeksjonsgrupper og observasjonsbunter.')
        }
        if (Object.keys(expected).some(key => expected[key] !== actual[key])) {
          throw new HttpError(409, 'Køtellingene samsvarer ikke med importmanifestet.', { expected, actual })
        }
        if (actual.itemCount === 0) throw new HttpError(409, 'En tom vurderingskø kan ikke aktiveres.')

        const invalidFile = db.prepare(`SELECT i.review_id FROM review_queue_items i
          LEFT JOIN files f ON f.id=i.image_file_id
          WHERE i.review_queue_id=? AND (f.id IS NULL OR f.kind<>'dataset_image' OR f.sha256<>i.source_image_sha256)
          LIMIT 1`).get(queue.id)
        if (invalidFile) throw new HttpError(409, `Bildefilen for ${invalidFile.review_id} mangler eller har feil SHA-256.`)
        const duplicateImage = db.prepare(`SELECT source_image_sha256, COUNT(*) AS count
          FROM review_queue_items WHERE review_queue_id=? GROUP BY source_image_sha256 HAVING COUNT(*)>1 LIMIT 1`).get(queue.id)
        if (duplicateImage) throw new HttpError(409, 'Samme bildefingeravtrykk finnes flere ganger i importen.')

        await assertRecordedBackup({
          fileName: queue.import_backup_name,
          sha256: queue.import_backup_sha256,
          sizeBytes: Number(queue.import_backup_size_bytes),
          createdAt: queue.import_backup_created_at,
        }, 'Databasens backup fra før importen')

        if (queue.cutover_at) {
          return sendJson(res, 200, { queue: mapReviewQueue(queue), counts: actual, idempotent: true }, headers)
        }
        const timestamp = nowIso()
        const backup = await createVerifiedDatabaseBackup('review-cutover', queue.id, timestamp)
        const updated = db.prepare(`UPDATE review_queues
          SET cutover_at=?, cutover_backup_name=?, cutover_backup_sha256=?,
              cutover_backup_size_bytes=?, cutover_backup_created_at=?
          WHERE id=? AND cutover_at=''`)
          .run(timestamp, backup.fileName, backup.sha256, backup.sizeBytes, backup.createdAt, queue.id)
        if (Number(updated.changes) !== 1) {
          const concurrentQueue = db.prepare('SELECT * FROM review_queues WHERE id=?').get(queue.id)
          if (concurrentQueue?.cutover_at) {
            return sendJson(res, 200, { queue: mapReviewQueue(concurrentQueue), counts: actual, idempotent: true }, headers)
          }
          throw new Error('Cutover kunne ikke registreres etter fullført databasebackup.')
        }
        return sendJson(res, 200, {
          queue: mapReviewQueue(db.prepare('SELECT * FROM review_queues WHERE id=?').get(queue.id)),
          counts: actual,
          idempotent: false,
        }, headers)
      }

      params = route(pathname, /^\/api\/review-queue-items\/(?<itemId>[^/]+)$/)
      if (params && req.method === 'PATCH') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const existing = db.prepare(`SELECT i.*, q.status AS queue_status FROM review_queue_items i
          JOIN review_queues q ON q.id=i.review_queue_id WHERE i.id=?`).get(params.itemId)
        if (!existing) throw new HttpError(404, 'Vurderingsposten finnes ikke.')
        if (existing.invalidated_reason) throw new HttpError(409, 'Vurderingsposten er ugyldiggjort.')
        if (existing.queue_status !== 'active') throw new HttpError(409, 'En arkivert vurderingskø kan ikke endres.')
        const queue = db.prepare('SELECT cutover_at FROM review_queues WHERE id=?').get(existing.review_queue_id)
        if (!queue?.cutover_at) throw new HttpError(409, 'Vurderingskøen er ikke aktivert gjennom kontrollert cutover.')
        if (existing.promoted_dataset_item_id) {
          throw new HttpError(409, 'En promotert vurderingspost er låst. Korreksjoner må gjøres i en ny datasettversjon med eksplisitt tilbakekalling.')
        }
        const body = await readJson(req)
        const expectedRevision = Number(body.revision)
        if (!Number.isSafeInteger(expectedRevision) || expectedRevision < 0) throw new HttpError(400, 'Gyldig revisjonsnummer mangler.')
        const validated = validateReviewAnnotations(body.decision, body.annotations)
        const allowedDecisions = parseJson(existing.allowed_decisions_json, [])
        if (validated.decision !== 'PENDING' && !allowedDecisions.includes(validated.decision)) {
          throw new HttpError(400, 'Beslutningen er ikke tillatt for denne køposten.')
        }
        if (unresolvedVideoLink(existing) && REVIEW_PROMOTABLE_DECISIONS.has(validated.decision)) throw new HttpError(400, 'Uavklart videoidentitet; bygg rapportkøen på nytt med video-mapping.')
        const videoLinkConfirmed = existing.video_link_status === 'tvetydig' && REVIEW_PROMOTABLE_DECISIONS.has(validated.decision)
        if (videoLinkConfirmed && body.videoLinkConfirmed !== true) throw new HttpError(400, 'Bekreft at bildet tilhører rapportens rørstrekk.')
        const suggestedDecision = validated.decision === 'PENDING'
          ? normalizeSuggestedDecision(body.suggestedDecision === undefined ? existing.suggested_decision : body.suggestedDecision, allowedDecisions, validated.decision)
          : ''
        const timestamp = nowIso()
        const reviewedAt = validated.decision === 'PENDING' ? null : timestamp
        const changed = db.prepare(`UPDATE review_queue_items SET decision=?, suggested_decision=?, annotations_json=?, reviewer_note=?,
          reviewed_by_user_id=?, reviewed_at=?, video_link_confirmed=?, revision=revision+1, updated_at=? WHERE id=? AND revision=?`)
          .run(validated.decision, suggestedDecision, json(validated.annotations, []), optionalText(body.reviewerNote, 4000),
            reviewedAt ? user.id : null, reviewedAt, videoLinkConfirmed ? 1 : 0, timestamp, existing.id, expectedRevision)
        if (changed.changes !== 1) throw new HttpError(409, 'Vurderingsposten ble endret av en annen bruker. Last inn siste revisjon før du lagrer.')
        return sendJson(res, 200, { item: mapReviewQueueItem(db.prepare('SELECT * FROM review_queue_items WHERE id=?').get(existing.id)) }, headers)
      }

      params = route(pathname, /^\/api\/review-queue-items\/(?<itemId>[^/]+)\/promote$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const item = db.prepare(`SELECT i.*, q.status AS queue_status FROM review_queue_items i
          JOIN review_queues q ON q.id=i.review_queue_id WHERE i.id=?`).get(params.itemId)
        if (!item) throw new HttpError(404, 'Vurderingsposten finnes ikke.')
        if (item.invalidated_reason) throw new HttpError(409, 'Vurderingsposten er ugyldiggjort.')
        if (unresolvedVideoLink(item)) throw new HttpError(409, 'Uavklart videoidentitet kan ikke promoteres.')
        if (item.video_link_status === 'tvetydig' && !item.video_link_confirmed) throw new HttpError(409, 'Tvetydig videokobling er ikke bekreftet.')
        if (item.queue_status !== 'active') throw new HttpError(409, 'En arkivert vurderingskø kan ikke promoteres.')
        const queue = db.prepare('SELECT cutover_at FROM review_queues WHERE id=?').get(item.review_queue_id)
        if (!queue?.cutover_at) throw new HttpError(409, 'Vurderingskøen er ikke aktivert gjennom kontrollert cutover.')
        if (!REVIEW_PROMOTABLE_DECISIONS.has(item.decision)) {
          throw new HttpError(409, 'Bare ferdig godkjente TK/RE-poster og eksplisitt bekreftede NEGATIVE-poster kan promoteres.')
        }
        const body = await readJson(req)
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id=?').get(requireText(body.datasetVersionId, 'Datasettversjon', 160))
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        if (dataset.status !== 'draft') throw new HttpError(409, 'Vurderingsposter kan bare promoteres til et datasettutkast.')
        if (dataset.taxonomy_version !== REVIEW_QUEUE_TAXONOMY_VERSION) {
          throw new HttpError(409, `TK/RE-vurderingskøen kan bare promoteres til taksonomien ${REVIEW_QUEUE_TAXONOMY_VERSION}. Flerklassedatasett krever ny full vurdering av alle aktive klasser.`)
        }
        const annotations = parseJson(item.annotations_json, [])
        const classNames = new Set(Object.values(parseJson(dataset.class_map_json, {})))
        if (annotations.some(annotation => !classNames.has(annotation.className))) {
          throw new HttpError(409, 'Datasettets klassekart samsvarer ikke med vurderingspostens klasser.')
        }
        if (item.promoted_dataset_item_id) {
          const promoted = db.prepare('SELECT * FROM dataset_items WHERE id=?').get(item.promoted_dataset_item_id)
          if (promoted?.dataset_version_id === dataset.id) {
            return sendJson(res, 200, { item: mapReviewQueueItem(item), datasetItem: mapDatasetItem(promoted), idempotent: true }, headers)
          }
          throw new HttpError(409, 'Vurderingsposten er allerede promotert til en annen datasettversjon.')
        }

        const file = db.prepare('SELECT * FROM files WHERE id=?').get(item.image_file_id)
        if (!file || file.kind !== 'dataset_image' || file.sha256 !== item.source_image_sha256) {
          throw new HttpError(409, 'Købildet mangler eller har et annet fingeravtrykk enn ved import.')
        }
        const existingDatasetItem = db.prepare('SELECT * FROM dataset_items WHERE dataset_version_id=? AND client_entry_id=?').get(dataset.id, item.review_id)
        if (existingDatasetItem) throw new HttpError(409, 'Review-ID-en finnes allerede i datasettutkastet uten gyldig kobling tilbake til køen.')
        const datasetItemId = randomUUID()
        const timestamp = nowIso()
        const isNegative = item.decision === 'NEGATIVE'
        const enrichedAnnotations = annotations.map(annotation => ({
          ...annotation,
          metadata: {
            ...(annotation.metadata || {}), reviewId: item.review_id, reviewQueueId: item.review_queue_id,
            observationBundle: item.observation_bundle, boxRule: item.box_rule,
          },
        }))
        db.exec('BEGIN IMMEDIATE')
        try {
          db.prepare(`INSERT INTO dataset_items
            (id, dataset_version_id, image_file_id, client_entry_id, inspection_group, source_image_path,
             source_label_path, image_sha256, split, is_negative, review_status, annotations_json, created_at, video_id, video_sha256, video_link_status, video_link_notes, report_group, video_link_confirmed)
             VALUES (?, ?, ?, ?, ?, ?, '', ?, NULL, ?, 'approved', ?, ?, ?, ?, ?, ?, ?, ?)`)
            .run(datasetItemId, dataset.id, file.id, item.review_id, item.inspection_group, item.source_image_path,
              item.source_image_sha256, isNegative ? 1 : 0, json(enrichedAnnotations, []), timestamp, ...videoValues(checkedVideoIdentity(item, 409)), item.video_link_confirmed)
          db.prepare(`UPDATE review_queue_items SET promoted_dataset_item_id=?, revision=revision+1, updated_at=? WHERE id=?`)
            .run(datasetItemId, timestamp, item.id)
          db.exec('COMMIT')
        } catch (error) {
          try { db.exec('ROLLBACK') } catch { /* transaksjonen kan allerede være rullet tilbake */ }
          throw error
        }
        return sendJson(res, 201, {
          item: mapReviewQueueItem(db.prepare('SELECT * FROM review_queue_items WHERE id=?').get(item.id)),
          datasetItem: mapDatasetItem(db.prepare('SELECT * FROM dataset_items WHERE id=?').get(datasetItemId)),
          idempotent: false,
        }, headers)
      }

      params = route(pathname, /^\/api\/review-queues\/(?<queueId>[^/]+)\/export$/)
      if (params && req.method === 'GET') {
        authenticate(req)
        const queue = db.prepare('SELECT * FROM review_queues WHERE id=?').get(params.queueId)
        if (!queue) throw new HttpError(404, 'Vurderingskøen finnes ikke.')
        const items = db.prepare('SELECT * FROM review_queue_items WHERE review_queue_id=? ORDER BY review_id').all(queue.id).map(mapReviewQueueItem)
        return sendJson(res, 200, {
          schemaVersion: 1,
          exportedAt: nowIso(),
          queue: mapReviewQueue(queue),
          items,
        }, headers)
      }

      if (req.method === 'GET' && pathname === '/api/datasets') {
        authenticate(req)
        const datasets = db.prepare(`
          SELECT d.*,
            COUNT(i.id) AS item_count,
            SUM(CASE WHEN i.review_status = 'approved' THEN 1 ELSE 0 END) AS approved_count
          FROM dataset_versions d
          LEFT JOIN dataset_items i ON i.dataset_version_id = d.id
          GROUP BY d.id
          ORDER BY d.created_at DESC
        `).all().map(mapDataset)
        return sendJson(res, 200, { datasets }, headers)
      }

      if (req.method === 'GET' && pathname === '/api/dataset-taxonomies') {
        authenticate(req)
        const taxonomies = Object.entries(DATASET_TAXONOMIES).map(([version, taxonomy]) => publicTaxonomy(version, taxonomy))
        return sendJson(res, 200, { schemaVersion: DATASET_TAXONOMY_CONFIG.schemaVersion, taxonomies }, headers)
      }

      if (req.method === 'POST' && pathname === '/api/datasets') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const body = await readJson(req)
        if (body.status && body.status !== 'draft') throw new HttpError(400, 'Nye datasettversjoner må opprettes som utkast og fryses gjennom kontrollporten.')
        const splitSeed = Number(body.splitSeed)
        if (!Number.isSafeInteger(splitSeed)) throw new HttpError(400, 'Split-seed må være et heltall.')
        const trainingSeed = Number(body.trainingSeed)
        if (!Number.isSafeInteger(trainingSeed)) throw new HttpError(400, 'Treningsseed må være et heltall.')
        const taxonomyVersion = optionalText(body.taxonomyVersion, 120) || 'fp-tk-re-v1'
        const taxonomyClassMap = classMapForTaxonomy(taxonomyVersion)
        if (!sameClassMap(body.classMap, taxonomyClassMap)) {
          throw new HttpError(400, 'Klassekartet samsvarer ikke med valgt taksonomiversjon.')
        }
        const id = randomUUID()
        const timestamp = nowIso()
        db.prepare(`INSERT INTO dataset_versions (id, created_by_user_id, name, semantic_version, source_fingerprint, split_seed, training_seed, taxonomy_version, class_map_json, split_manifest_json, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
          .run(id, user.id, requireText(body.name, 'Datasett-navn', 300), requireText(body.semanticVersion, 'Datasettversjon', 80),
            requireText(body.sourceFingerprint, 'Kildefingeravtrykk', 256), splitSeed, trainingSeed, taxonomyVersion, json(taxonomyClassMap, {}), json(body.splitManifest, {}),
            'draft', timestamp)
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(id)
        return sendJson(res, 201, { dataset: mapDataset(dataset) }, headers)
      }

      params = route(pathname, /^\/api\/datasets\/(?<datasetId>[^/]+)\/freeze$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const body = await readJson(req)
        if (body.confirmed !== true) throw new HttpError(400, 'Frysing krever uttrykkelig bekreftelse.')
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(params.datasetId)
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        if (dataset.status !== 'draft') throw new HttpError(409, 'Bare et datasettutkast kan fryses.')
        if (!Number.isSafeInteger(Number(dataset.split_seed))) throw new HttpError(409, 'Datasettet mangler gyldig split-seed.')
        if (!Number.isSafeInteger(Number(dataset.training_seed))) throw new HttpError(409, 'Datasettet mangler gyldig treningsseed.')
        const items = db.prepare('SELECT * FROM dataset_items WHERE dataset_version_id = ? ORDER BY id').all(dataset.id)
        const manifest = frozenDatasetManifest(dataset, items)
        for (const item of items.filter(candidate => !candidate.invalidated_reason && candidate.review_status === 'approved')) {
          if (!item.image_file_id) throw new HttpError(409, `Datasettbildet ${item.client_entry_id || item.id} mangler serverfil.`)
          const file = db.prepare('SELECT * FROM files WHERE id=?').get(item.image_file_id)
          if (!file || file.kind !== 'dataset_image' || file.sha256 !== item.image_sha256) {
            throw new HttpError(409, `Datasettbildet ${item.client_entry_id || item.id} mangler eller har feil registrert SHA-256.`)
          }
          const filePath = resolve(uploads, file.stored_name)
          if (!existsSync(filePath) || statSync(filePath).size !== Number(file.byte_size)) {
            throw new HttpError(409, `Datasettbildet ${item.client_entry_id || item.id} mangler eller har feil filstørrelse på disk.`)
          }
          const actualSha256 = await sha256File(filePath)
          if (actualSha256 !== item.image_sha256) {
            throw new HttpError(409, `Datasettbildet ${item.client_entry_id || item.id} har endrede bytes på disk.`)
          }
        }
        const fingerprintInput = {
          splitSeed: dataset.split_seed,
          trainingSeed: dataset.training_seed,
          taxonomyVersion: dataset.taxonomy_version,
          classMap: manifest.classMap,
          evaluationKeyByClass: manifest.evaluationKeyByClass,
          operationalAggregates: manifest.operationalAggregates,
          freezePolicy: manifest.freezePolicy,
          items: items.map(item => ({
            clientEntryId: item.client_entry_id,
            inspectionGroup: item.inspection_group,
            ...mapVideoIdentity(item),
            sourceImagePath: item.source_image_path,
            imageSha256: item.image_sha256,
            reviewStatus: item.review_status,
            isNegative: Boolean(item.is_negative),
            annotations: parseJson(item.annotations_json, []),
          })),
        }
        const sourceFingerprint = `SHA256:${createHash('sha256').update(JSON.stringify(fingerprintInput)).digest('hex').toUpperCase()}`

        db.exec('BEGIN IMMEDIATE')
        try {
          const setSplit = db.prepare('UPDATE dataset_items SET split = ? WHERE id = ?')
          for (const item of items) {
            const split = item.review_status === 'approved' && !item.invalidated_reason ? manifest.groupSplit[manifest.groupAliases[item.inspection_group]] : null
            setSplit.run(split, item.id)
          }
          db.prepare("UPDATE dataset_versions SET source_fingerprint=?, class_map_json=?, split_manifest_json=?, status='frozen' WHERE id=?")
            .run(sourceFingerprint, json(manifest.classMap, {}), json(manifest, {}), dataset.id)
          db.exec('COMMIT')
        } catch (error) {
          try { db.exec('ROLLBACK') } catch { /* transaksjonen kan allerede være rullet tilbake */ }
          throw error
        }

        const frozen = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(dataset.id)
        return sendJson(res, 200, { dataset: mapDataset(frozen), manifest }, headers)
      }

      params = route(pathname, /^\/api\/datasets\/(?<datasetId>[^/]+)\/items$/)
      if (params && req.method === 'GET') {
        authenticate(req)
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(params.datasetId)
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        const items = db.prepare('SELECT * FROM dataset_items WHERE dataset_version_id = ? ORDER BY created_at, id').all(dataset.id).map(mapDatasetItem)
        return sendJson(res, 200, { dataset: mapDataset(dataset), items }, headers)
      }

      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(params.datasetId)
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        if (dataset.status === 'frozen') throw new HttpError(409, 'Et frosset datasett kan ikke endres.')
        const body = await readJson(req)
        const split = body.split == null ? null : String(body.split)
        if (split && !['train', 'val', 'test'].includes(split)) throw new HttpError(400, 'Ugyldig split.')
        const file = db.prepare('SELECT * FROM files WHERE id = ?').get(requireText(body.imageFileId, 'Bildefil-ID', 160))
        if (!file || file.kind !== 'dataset_image') throw new HttpError(400, 'Bildefilen må være lastet opp som dataset_image.')
        if (file.owner_user_id !== user.id && user.role !== 'admin') throw new HttpError(403, 'Bildefilen tilhører en annen bruker.')
        const taxonomyClassMap = classMapForTaxonomy(dataset.taxonomy_version)
        if (!sameClassMap(parseJson(dataset.class_map_json, {}), taxonomyClassMap)) {
          throw new HttpError(409, 'Datasettets klassekart samsvarer ikke med den versjonerte taksonomien.')
        }
        const validated = validateDatasetAnnotations(body, taxonomyClassMap)
        let identity = checkedVideoIdentity(body)
        if (unresolvedVideoLink(identity) && validated.reviewStatus === 'approved') throw new HttpError(400, 'Uavklart videoidentitet kan ikke godkjennes.')
        if (identity.videoLinkStatus === 'tvetydig' && validated.reviewStatus === 'approved' && body.videoLinkConfirmed !== true) throw new HttpError(400, 'Tvetydig videokobling må bekreftes.')
        const clientEntryId = optionalText(body.clientEntryId, 160) || randomUUID()
        const existing = db.prepare('SELECT * FROM dataset_items WHERE dataset_version_id = ? AND client_entry_id = ?').get(dataset.id, clientEntryId)
        const id = existing?.id || randomUUID()
        const sourceImagePath = optionalText(body.sourceImagePath, 2000) || `file:${file.id}`
        if (existing) {
          const previous = checkedVideoIdentity(existing, 409)
          if (previous.videoId || previous.videoSha256 || previous.videoLinkStatus || previous.reportGroup) {
            if ((identity.videoId && identity.videoId !== previous.videoId)
              || (identity.videoSha256 && identity.videoSha256 !== previous.videoSha256)
              || (identity.reportGroup && identity.reportGroup !== previous.reportGroup)
              || (identity.videoLinkStatus && identity.videoLinkStatus !== previous.videoLinkStatus)) {
              throw new HttpError(409, 'Eksisterende videoidentitet kan ikke overskrives.')
            }
            identity = previous
            if (unresolvedVideoLink(previous) && validated.reviewStatus === 'approved') throw new HttpError(400, 'Uavklart videoidentitet kan ikke godkjennes.')
            if (previous.videoLinkStatus === 'tvetydig' && validated.reviewStatus === 'approved'
              && body.videoLinkConfirmed !== true && !existing.video_link_confirmed) throw new HttpError(400, 'Tvetydig videokobling må bekreftes.')
          }
          if (existing.invalidated_reason) throw new HttpError(409, 'Datasettposten er ugyldiggjort.')
          const promotedSource = db.prepare('SELECT review_id FROM review_queue_items WHERE promoted_dataset_item_id=?').get(existing.id)
          if (promotedSource) throw new HttpError(409, `Datasettposten er låst fordi den er promotert fra vurderingskøen som ${promotedSource.review_id}.`)
          db.prepare(`UPDATE dataset_items SET image_file_id=?, inspection_group=?, source_image_path=?, source_label_path=?, image_sha256=?, split=?, is_negative=?, review_status=?, annotations_json=?, video_id=?, video_sha256=?, video_link_status=?, video_link_notes=?, report_group=?, video_link_confirmed=? WHERE id=?`)
            .run(file.id, requireText(body.inspectionGroup, 'Inspeksjonsgruppe', 300), sourceImagePath, optionalText(body.sourceLabelPath, 2000),
              file.sha256, split, validated.isNegative ? 1 : 0, validated.reviewStatus, json(validated.annotations, []), ...videoValues(identity), body.videoLinkConfirmed === true || existing.video_link_confirmed ? 1 : 0, id)
        } else {
          db.prepare(`INSERT INTO dataset_items (id, dataset_version_id, image_file_id, client_entry_id, inspection_group, source_image_path, source_label_path, image_sha256, split, is_negative, review_status, annotations_json, created_at, video_id, video_sha256, video_link_status, video_link_notes, report_group, video_link_confirmed)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
            .run(id, dataset.id, file.id, clientEntryId, requireText(body.inspectionGroup, 'Inspeksjonsgruppe', 300), sourceImagePath,
              optionalText(body.sourceLabelPath, 2000), file.sha256, split, validated.isNegative ? 1 : 0, validated.reviewStatus, json(validated.annotations, []), nowIso(), ...videoValues(identity), body.videoLinkConfirmed === true ? 1 : 0)
        }
        const item = db.prepare('SELECT * FROM dataset_items WHERE id = ?').get(id)
        return sendJson(res, existing ? 200 : 201, { item: mapDatasetItem(item) }, headers)
      }

      params = route(pathname, /^\/api\/dataset-items\/(?<itemId>[^/]+)$/)
      if (params && req.method === 'DELETE') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const item = db.prepare(`SELECT i.*, d.status AS dataset_status FROM dataset_items i JOIN dataset_versions d ON d.id=i.dataset_version_id WHERE i.id=?`).get(params.itemId)
        if (!item) throw new HttpError(404, 'Datasettoppføringen finnes ikke.')
        if (item.dataset_status === 'frozen') throw new HttpError(409, 'Et frosset datasett kan ikke endres.')
        const promotedSource = db.prepare('SELECT review_id FROM review_queue_items WHERE promoted_dataset_item_id=?').get(item.id)
        if (promotedSource) throw new HttpError(409, `Datasettposten er låst fordi den er promotert fra vurderingskøen som ${promotedSource.review_id}.`)
        db.prepare('DELETE FROM dataset_items WHERE id = ?').run(item.id)
        return sendJson(res, 200, { deleted: true, id: item.id }, headers)
      }

      params = route(pathname, /^\/api\/datasets\/(?<datasetId>[^/]+)\/models$/)
      if (params && req.method === 'GET') {
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const dataset = db.prepare('SELECT id FROM dataset_versions WHERE id=?').get(params.datasetId)
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        const models = db.prepare(`SELECT m.*, a.id AS activation_id, a.status AS activation_status,
          a.weights_sha256 AS activation_weights_sha256, a.contract_sha256 AS activation_contract_sha256,
          a.review_json AS activation_review_json, a.backup_manifest_json AS activation_backup_manifest_json,
          a.activated_by_user_id, a.activated_at
          FROM model_versions m
          LEFT JOIN operational_model_activations a ON a.model_version_id=m.id AND a.status='active'
          WHERE m.dataset_version_id=? ORDER BY m.created_at DESC, m.id DESC`).all(params.datasetId)
        return sendJson(res, 200, { models: models.map(mapModel) }, headers)
      }
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id = ?').get(params.datasetId)
        if (!dataset) throw new HttpError(404, 'Datasettversjonen finnes ikke.')
        if (dataset.status !== 'frozen') throw new HttpError(409, 'En modell kan bare registreres mot en kontrollert og frosset datasettversjon.')
        const taxonomy = taxonomyForVersion(dataset.taxonomy_version)
        if (!taxonomy.trainingSupported) {
          throw new HttpError(409, `Taksonomien ${dataset.taxonomy_version} kan annoteres og fryses, men treningspipelinen støtter den ikke ennå.`)
        }
        const frozenManifest = parseJson(dataset.split_manifest_json, {})
        if (!sameClassMap(frozenManifest.classMap, taxonomy.classMap)
          || !sameFlatObject(frozenManifest.evaluationKeyByClass, taxonomy.evaluationKeyByClass)
          || !sameStringArrayMap(frozenManifest.operationalAggregates, operationalAggregatesForTaxonomy(taxonomy))
          || !sameFlatObject(frozenManifest.freezePolicy, taxonomy.freezePolicy)) {
          throw new HttpError(409, 'Det frosne datasettmanifestet samsvarer ikke med gjeldende versjonerte taksonomikontrakt.')
        }
        const body = await readJson(req)
        const taxonomyVersion = requireText(body.taxonomyVersion, 'Taksonomiversjon', 100)
        if (taxonomyVersion !== dataset.taxonomy_version) throw new HttpError(409, 'Modellen og datasettet har ulik taksonomiversjon.')
        const seed = Number(body.seed)
        if (!Number.isSafeInteger(seed) || seed !== Number(dataset.training_seed)) throw new HttpError(409, 'Modellens seed må være identisk med datasettets frosne treningsseed.')
        const bestEpoch = Number(body.bestEpoch)
        if (!Number.isSafeInteger(bestEpoch) || bestEpoch < 1) throw new HttpError(400, 'Beste epoke må være et positivt heltall.')
        const validationThreshold = Number(body.validationThreshold)
        if (!Number.isFinite(validationThreshold) || validationThreshold <= 0 || validationThreshold > 1) {
          throw new HttpError(400, 'Den frosne valideringsterskelen må være større enn 0 og høyst 1.')
        }
        const datasetClassMap = parseJson(dataset.class_map_json, {})
        if (!sameClassMap(body.classMap, datasetClassMap)) throw new HttpError(409, 'Modellens klassekart avviker fra det frosne datasettet.')
        const thresholdSelection = body.thresholdSelection
        if (!thresholdSelection || thresholdSelection.split !== 'validation' || thresholdSelection.frozen !== true || thresholdSelection.diagnosticOnly !== true) {
          throw new HttpError(409, 'Terskelen må være valgt på validering, frosset som offisiell måling og lavterskelkjøring må være diagnostisk.')
        }
        const diagnosticThreshold = Number(thresholdSelection.diagnosticThreshold)
        if (!Number.isFinite(diagnosticThreshold) || diagnosticThreshold <= 0 || diagnosticThreshold >= validationThreshold) {
          throw new HttpError(400, 'Diagnostisk terskel må være positiv og lavere enn den frosne terskelen.')
        }
        const environment = body.environment
        for (const field of ['gpu', 'cuda', 'pytorch', 'ultralytics']) {
          if (!environment || typeof environment[field] !== 'string' || !environment[field].trim()) {
            throw new HttpError(400, `Modellmiljøet mangler ${field}.`)
          }
        }
        const subtypeEvaluation = body.subtypeEvaluation
        const groupsEvaluated = Number(subtypeEvaluation?.groupsEvaluated)
        if (!Number.isSafeInteger(groupsEvaluated) || groupsEvaluated < 1) throw new HttpError(400, 'Subtype-rapporten mangler antall evaluerte inspeksjonsgrupper.')
        const subtypeClasses = subtypeEvaluation?.classes
        const normalizedSubtypeClasses = {}
        for (const evaluationKey of Object.values(taxonomy.evaluationKeyByClass)) {
          const matches = Number(subtypeClasses?.[evaluationKey]?.matches)
          const groundTruth = Number(subtypeClasses?.[evaluationKey]?.groundTruth)
          if (!Number.isSafeInteger(matches) || !Number.isSafeInteger(groundTruth) || matches < 0 || groundTruth < 0 || matches > groundTruth) {
            throw new HttpError(400, `Subtype-rapporten har ugyldig ${evaluationKey}-resultat.`)
          }
          normalizedSubtypeClasses[evaluationKey] = { matches, groundTruth }
        }
        const normalizedSubtypeEvaluation = { groupsEvaluated, classes: normalizedSubtypeClasses }
        const visualMissAnalysis = validateVisualMissAnalysis(body.visualMissAnalysis, {
          taxonomy,
          subtypeEvaluation: normalizedSubtypeEvaluation,
          validationThreshold,
          diagnosticThreshold,
        })
        const weightsFile = await requireStoredArtifactFile(user, body.weightsFileId, { label: 'Modellvektene', kinds: ['model'], exactName: 'best.pt' })
        const subtypeReportFile = await requireStoredArtifactFile(user, body.subtypeReportFileId, { label: 'Subtype-rapporten', kinds: ['other'] })
        const visualMissReportFile = await requireStoredArtifactFile(user, body.visualMissReportFileId, { label: 'Den visuelle missrapporten', kinds: ['other'] })
        const visualMissArtifact = { fileId: visualMissReportFile.id, sha256: visualMissReportFile.sha256, byteSize: Number(visualMissReportFile.byte_size) }
        const artifactManifest = {
          schemaVersion: 1,
          dataset: {
            id: dataset.id,
            semanticVersion: dataset.semantic_version,
            fingerprint: dataset.source_fingerprint,
            taxonomyVersion,
            splitSeed: Number(dataset.split_seed),
            trainingSeed: seed,
            classMap: datasetClassMap,
            evaluationKeyByClass: { ...taxonomy.evaluationKeyByClass },
            operationalAggregates: operationalAggregatesForTaxonomy(taxonomy),
            splitManifest: parseJson(dataset.split_manifest_json, {}),
          },
          checkpoint: { fileId: weightsFile.id, filename: weightsFile.original_name, sha256: weightsFile.sha256, byteSize: Number(weightsFile.byte_size), bestEpoch },
          evaluation: { validationThreshold, thresholdSelection, subtypeEvaluation: normalizedSubtypeEvaluation, visualMissAnalysis },
          reports: {
            subtype: { fileId: subtypeReportFile.id, sha256: subtypeReportFile.sha256, byteSize: Number(subtypeReportFile.byte_size) },
            visualMiss: visualMissArtifact,
            ...(taxonomyVersion === 'fp-tk-re-v1' ? { visualTkMiss: visualMissArtifact } : {}),
          },
          environment,
        }
        const id = randomUUID()
        db.prepare(`INSERT INTO model_versions
          (id, dataset_version_id, created_by_user_id, weights_file_id, subtype_report_file_id, visual_miss_report_file_id,
           name, seed, best_epoch, validation_threshold, taxonomy_version, class_map_json, metrics_json, environment_json,
           artifact_manifest_json, status, created_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
          .run(id, params.datasetId, user.id, weightsFile.id, subtypeReportFile.id, visualMissReportFile.id,
            requireText(body.name, 'Modellnavn', 300), seed, bestEpoch, validationThreshold, taxonomyVersion,
            json(datasetClassMap, {}), json({ ...(body.metrics || {}), subtypeEvaluation: normalizedSubtypeEvaluation, visualMissAnalysis }, {}), json(environment, {}),
            json(artifactManifest, {}), ['candidate', 'baseline', 'retired'].includes(body.status) ? body.status : 'candidate', nowIso())
        return sendJson(res, 201, { model: mapModel(db.prepare('SELECT * FROM model_versions WHERE id = ?').get(id)) }, headers)
      }

      if (req.method === 'GET' && pathname === '/api/models/active') {
        const user = authenticate(req)
        requireRole(user, ['admin', 'inspector'])
        const active = db.prepare(`SELECT m.*, a.id AS activation_id, a.status AS activation_status,
          a.weights_sha256 AS activation_weights_sha256, a.contract_sha256 AS activation_contract_sha256,
          a.review_json AS activation_review_json, a.backup_manifest_json AS activation_backup_manifest_json,
          a.activated_by_user_id, a.activated_at
          FROM operational_model_activations a JOIN model_versions m ON m.id=a.model_version_id
          WHERE a.status='active'`).get()
        return sendJson(res, 200, { model: mapModel(active) }, headers)
      }

      params = route(pathname, /^\/api\/models\/(?<modelId>[^/]+)\/activate$/)
      if (params && req.method === 'POST') {
        assertMutationOrigin(req)
        const user = authenticate(req)
        requireRole(user, ['admin'])
        const model = db.prepare('SELECT * FROM model_versions WHERE id=?').get(params.modelId)
        if (!model) throw new HttpError(404, 'Modellkandidaten finnes ikke.')
        if (model.status !== 'candidate') throw new HttpError(409, 'Bare en kandidatmodell kan aktiveres.')
        const dataset = db.prepare('SELECT * FROM dataset_versions WHERE id=?').get(model.dataset_version_id)
        if (!dataset || dataset.status !== 'frozen') throw new HttpError(409, 'Modellens frosne datasettversjon mangler.')
        const taxonomy = taxonomyForVersion(model.taxonomy_version)
        if (taxonomy.status !== 'active') throw new HttpError(409, 'En taksonomi med utkaststatus kan ikke aktiveres operasjonelt.')
        if (!sameClassMap(parseJson(model.class_map_json, {}), taxonomy.classMap)) {
          throw new HttpError(409, 'Modellens klassekart avviker fra den aktive taksonomien.')
        }

        const body = await readJson(req)
        const review = body.review
        if (!review || review.subtypeReportApproved !== true || review.visualMissReportApproved !== true
          || review.validationThresholdApproved !== true || review.deploymentApproved !== true) {
          throw new HttpError(409, 'Aktivering krever eksplisitt godkjenning av subtype-rapport, visuell missrapport, valideringsterskel og utrulling.')
        }
        const operatorNotes = requireText(review.operatorNotes, 'Operatørens godkjenningsnotat', 4000)
        const artifactManifest = parseJson(model.artifact_manifest_json, {})
        const subtypeEvaluation = artifactManifest.evaluation?.subtypeEvaluation
        for (const evaluationKey of Object.values(taxonomy.evaluationKeyByClass)) {
          const matches = Number(subtypeEvaluation?.classes?.[evaluationKey]?.matches)
          const groundTruth = Number(subtypeEvaluation?.classes?.[evaluationKey]?.groundTruth)
          if (!Number.isSafeInteger(groundTruth) || groundTruth < 1) {
            throw new HttpError(409, `Aktivering krever fasitobservasjoner for ${evaluationKey} i subtype-evalueringen.`)
          }
          if (!Number.isSafeInteger(matches) || matches < 1 || matches > groundTruth) {
            throw new HttpError(409, `Modellen har subtype-kollaps for ${evaluationKey} og kan ikke aktiveres.`)
          }
        }

        const weightsFile = await requireStoredArtifactFile(user, model.weights_file_id, { label: 'Modellvektene', kinds: ['model'], exactName: 'best.pt' })
        const subtypeReportFile = await requireStoredArtifactFile(user, model.subtype_report_file_id, { label: 'Subtype-rapporten', kinds: ['other'] })
        const visualMissReportFile = await requireStoredArtifactFile(user, model.visual_miss_report_file_id, { label: 'Den visuelle missrapporten', kinds: ['other'] })
        if (artifactManifest.checkpoint?.sha256 !== weightsFile.sha256
          || artifactManifest.checkpoint?.fileId !== weightsFile.id
          || Number(artifactManifest.checkpoint?.bestEpoch) !== Number(model.best_epoch)
          || artifactManifest.reports?.subtype?.sha256 !== subtypeReportFile.sha256
          || artifactManifest.reports?.subtype?.fileId !== subtypeReportFile.id
          || artifactManifest.reports?.visualMiss?.sha256 !== visualMissReportFile.sha256
          || artifactManifest.reports?.visualMiss?.fileId !== visualMissReportFile.id
          || artifactManifest.dataset?.id !== dataset.id
          || artifactManifest.dataset?.fingerprint !== dataset.source_fingerprint
          || artifactManifest.dataset?.taxonomyVersion !== model.taxonomy_version
          || Number(artifactManifest.dataset?.trainingSeed) !== Number(model.seed)
          || Number(artifactManifest.evaluation?.validationThreshold) !== Number(model.validation_threshold)) {
          throw new HttpError(409, 'Modellens registrerte bevis samsvarer ikke med de lagrede artefaktene eller datasettet.')
        }
        const selection = artifactManifest.evaluation?.thresholdSelection
        if (selection?.split !== 'validation' || selection?.frozen !== true || selection?.diagnosticOnly !== true
          || !(Number(selection.diagnosticThreshold) > 0 && Number(selection.diagnosticThreshold) < Number(model.validation_threshold))) {
          throw new HttpError(409, 'Modellens terskelbevis er ikke en gyldig frossen valideringsterskel.')
        }
        const verifiedMissAnalysis = validateVisualMissAnalysis(artifactManifest.evaluation?.visualMissAnalysis, {
          taxonomy,
          subtypeEvaluation,
          validationThreshold: Number(model.validation_threshold),
          diagnosticThreshold: Number(selection.diagnosticThreshold),
        })
        const unresolvedEvaluationProblems = verifiedMissAnalysis.cases.filter(item =>
          item.classification === 'evaluator_error' || item.classification === 'ground_truth_problem')
        if (unresolvedEvaluationProblems.length) {
          throw new HttpError(409, 'Evaluatorfeil eller fasitproblem må korrigeres og evalueres på nytt før aktivering.')
        }
        artifactManifest.evaluation.visualMissAnalysis = verifiedMissAnalysis
        const existingActivation = db.prepare("SELECT id, model_version_id FROM operational_model_activations WHERE status='active'").get()
        if (existingActivation?.model_version_id === model.id) {
          throw new HttpError(409, 'Denne modellen er allerede operasjonelt aktiv.')
        }

        const activationId = randomUUID()
        const activatedAt = nowIso()
        const approvedReview = {
          subtypeReportApproved: true,
          visualMissReportApproved: true,
          validationThresholdApproved: true,
          deploymentApproved: true,
          operatorNotes,
        }
        const contract = buildOperationalModelContract({ activationId, model, dataset, taxonomy, artifactManifest, review: approvedReview, user, activatedAt })
        const contractBytes = Buffer.from(`${JSON.stringify(contract, null, 2)}\n`, 'utf8')
        const contractSha256 = createHash('sha256').update(contractBytes).digest('hex').toUpperCase()
        const sourceWeightsPath = resolve(uploads, weightsFile.stored_name)
        let deployment
        db.exec('BEGIN IMMEDIATE')
        try {
          deployment = await deployOperationalModel({ sourceWeightsPath, weightsSha256: weightsFile.sha256, contractBytes, contractSha256, activationId, activatedAt })
          db.prepare("UPDATE operational_model_activations SET status='retired', retired_at=? WHERE status='active'").run(activatedAt)
          db.prepare(`INSERT INTO operational_model_activations
            (id, model_version_id, activated_by_user_id, weights_sha256, contract_sha256, contract_json,
             review_json, backup_manifest_json, status, activated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)`)
            .run(activationId, model.id, user.id, weightsFile.sha256, contractSha256, contractBytes.toString('utf8'),
              json(approvedReview, {}), json(deployment.backupManifest, {}), activatedAt)
          db.exec('COMMIT')
        } catch (error) {
          try { db.exec('ROLLBACK') } catch { /* transaksjonen kan allerede være avsluttet */ }
          if (deployment) {
            try { deployment.rollback() } catch (rollbackError) {
              console.error('Kunne ikke rulle tilbake operasjonell modell etter databasefeil.', rollbackError)
            }
          }
          throw error
        }
        const active = db.prepare(`SELECT m.*, a.id AS activation_id, a.status AS activation_status,
          a.weights_sha256 AS activation_weights_sha256, a.contract_sha256 AS activation_contract_sha256,
          a.review_json AS activation_review_json, a.backup_manifest_json AS activation_backup_manifest_json,
          a.activated_by_user_id, a.activated_at
          FROM operational_model_activations a JOIN model_versions m ON m.id=a.model_version_id
          WHERE a.id=?`).get(activationId)
        return sendJson(res, 200, {
          model: mapModel(active),
          deployment: { weightsFile: 'best.pt', contractFile: 'model_contract.json', contractSha256, restartRequired: true },
        }, headers)
      }

      return sendJson(res, 404, { error: 'Endepunktet finnes ikke.' }, headers)
    } catch (error) {
      const status = error instanceof HttpError ? error.status : 500
      if (status >= 500) console.error(error)
      return sendJson(res, status, { error: status >= 500 ? 'Intern serverfeil.' : error.message, details: error.details }, headers)
    }
  })

  return {
    server,
    db,
    close: () => new Promise((resolveClose, rejectClose) => server.close(error => {
      try { db.close() } catch { /* databasen kan allerede være lukket */ }
      if (error) rejectClose(error)
      else resolveClose()
    })),
  }
}

export function startFromEnvironment() {
  const port = Number(process.env.APP_API_PORT || 8787)
  const host = process.env.APP_API_HOST || '127.0.0.1'
  const allowedOrigins = (process.env.APP_ALLOWED_ORIGINS || 'http://localhost:5173').split(',').map(value => value.trim()).filter(Boolean)
  const app = createAppServer({
    dbPath: process.env.APP_DB_PATH || resolve('app_data', 'rorinspektor.sqlite'),
    storageDir: process.env.APP_STORAGE_DIR || resolve('app_data', 'uploads'),
    backupDir: process.env.APP_BACKUP_DIR || undefined,
    operationalModelDir: process.env.APP_OPERATIONAL_MODEL_DIR || resolve('server'),
    allowedOrigins,
    secureCookies: process.env.APP_SECURE_COOKIES === 'true',
    maxUploadBytes: Number(process.env.APP_MAX_UPLOAD_BYTES || DEFAULT_UPLOAD_LIMIT),
  })
  app.server.listen(port, host, () => console.log(`[app-api] http://${host}:${port}`))
  return app
}

if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  startFromEnvironment()
}
