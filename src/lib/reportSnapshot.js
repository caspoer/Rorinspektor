import { validateSketch } from './sketch/model.js'

export const REPORT_SCHEMA_VERSION = 2

export const REPORT_REVIEW_CHECKLIST_VERSION = 1

export const REPORT_REVIEW_CHECKLIST = [
  { id: 'administrative_data', label: 'Oppdragsdata, sted og referanser er kontrollert' },
  { id: 'segment_data', label: 'Ledningsidentifikasjon og inspeksjonsdata er kontrollert' },
  { id: 'observations', label: 'Observasjoner, koder, plassering og gradering er kontrollert' },
  { id: 'photos', label: 'Påkrevde observasjonsbilder og bildehenvisninger er kontrollert' },
  { id: 'summary', label: 'Sammendrag og eventuelle anbefalinger er faglig kontrollert' },
]

const text = value => String(value ?? '').trim()

const finiteOrNull = value => {
  if (value === '' || value === null || value === undefined) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function snapshotObservation(observation, segment) {
  return {
    id: text(observation.id),
    segmentId: text(segment.id),
    segmentName: text(segment.navn || `${segment.fraKum || ''}–${segment.tilKum || ''}`),
    type: text(observation.type || observation.observation_type),
    code: text(observation.kode),
    name: text(observation.navn || observation.type),
    severity: finiteOrNull(observation.grad),
    clockPosition: text(observation.klokke) || null,
    distanceM: finiteOrNull(observation.avstand),
    frameTimeS: finiteOrNull(observation.frameTime),
    note: text(observation.merknad),
    confidence: finiteOrNull(observation.confidence),
    bbox: observation.bbox && ['cx', 'cy', 'w', 'h'].every(field => Number.isFinite(Number(observation.bbox[field])))
      ? Object.fromEntries(['cx', 'cy', 'w', 'h'].map(field => [field, Number(observation.bbox[field])]))
      : null,
    photoFileId: text(observation.sourceFileId) || null,
    photoIncluded: Boolean(observation.sourceFileId || observation.frameBase64),
    reviewStatus: text(observation.status) || 'confirmed',
  }
}

function snapshotSegment(segment) {
  return {
    id: text(segment.id),
    name: text(segment.navn),
    fromNode: text(segment.fraKum),
    toNode: text(segment.tilKum),
    direction: text(segment.retning),
    assetId: text(segment.ledId),
    dimensionMm: finiteOrNull(segment.dim),
    pipeType: text(segment.rortype),
    material: text(segment.material),
    drainage: text(segment.avrenning),
    pipeUse: text(segment.rorBruk),
    prework: text(segment.forarbeid),
    cameraType: text(segment.kameratype),
    lengthM: finiteOrNull(segment.lengde),
    cameraSpeedMps: finiteOrNull(segment.hastighet),
    codingSystem: text(segment.standard),
    inspectionMethod: text(segment.inspeksjonsmetode),
    inspectionPurpose: text(segment.inspeksjonsformal),
    lengthReference: text(segment.lengdeReferanse),
    surfaceCondition: text(segment.overflateforhold),
    pipeShape: text(segment.rorform),
    storageMedium: text(segment.lagringsmedium),
    storageReference: text(segment.lagringsreferanse),
    generalComment: text(segment.generellKommentar),
  }
}

// Skissen fryses inn i snapshotet, så godkjenningens SHA-256 også dekker den.
function snapshotSketch(sketch) {
  if (!sketch) return null
  const elements = Array.isArray(sketch.elements) ? sketch.elements : []
  return {
    format: sketch.format,
    schemaVersion: sketch.schemaVersion,
    updatedAt: text(sketch.updatedAt),
    elementCount: elements.length,
    draftCount: elements.filter(element => element?.auto === true).length,
    data: sketch,
  }
}

export function buildReportSnapshot(job, summary = '', generatedAt = new Date().toISOString(), { sketch = null } = {}) {
  const segments = Array.isArray(job?.segmenter) ? job.segmenter : []
  const observations = segments.flatMap(segment => (Array.isArray(segment.obs) ? segment.obs : [])
    .filter(observation => observation.status === 'confirmed')
    .map(observation => snapshotObservation(observation, segment)))

  return {
    schemaVersion: REPORT_SCHEMA_VERSION,
    reportingBasis: 'RIN-tilpasset operatørkontrollert arbeidsrapport',
    formalConformanceClaimed: false,
    gradingBasis: 'Intern skala 1–5; må migreres og operatørvalideres før formell Norsk Vann 234/2018-konformitet kan hevdes',
    generatedAt,
    summary: text(summary),
    standards: [...new Set(segments.map(segment => text(segment.standard)).filter(Boolean))],
    job: {
      id: text(job?.id),
      orderNumber: text(job?.oppdragNr),
      customerReference: text(job?.vaarRef),
      customer: text(job?.kunde),
      contact: text(job?.kontakt),
      address: text(job?.addr),
      company: text(job?.firma),
      operator: text(job?.operatør),
      email: text(job?.epost),
      phone: text(job?.telefon),
      marking: text(job?.merking),
      presentPerson: text(job?.tilStede),
      description: text(job?.beskrivelse),
      inspectionDate: text(job?.dato),
    },
    segments: segments.map(snapshotSegment),
    observations,
    ...(sketch ? { sketch: snapshotSketch(sketch) } : {}),
    review: {
      required: true,
      status: 'draft',
      checklistVersion: REPORT_REVIEW_CHECKLIST_VERSION,
      checklist: Object.fromEntries(REPORT_REVIEW_CHECKLIST.map(item => [item.id, false])),
      approvedBy: null,
      approvedAt: null,
    },
  }
}

export function validateReportSnapshot(snapshot) {
  const errors = []
  if (!snapshot || snapshot.schemaVersion !== REPORT_SCHEMA_VERSION) errors.push('Rapportsnapshot har feil eller manglende skjemaversjon.')
  const job = snapshot?.job || {}
  for (const [field, label] of [
    ['id', 'Oppdrags-ID'], ['customer', 'Oppdragsgiver'], ['address', 'Adresse'], ['company', 'Inspeksjonsfirma'],
    ['operator', 'Operatør'], ['inspectionDate', 'Inspeksjonsdato'],
  ]) {
    if (!text(job[field])) errors.push(`${label} mangler.`)
  }
  if (!text(job.orderNumber) && !text(job.customerReference)) errors.push('Minst én jobb-/kundereferanse mangler.')

  const segments = Array.isArray(snapshot?.segments) ? snapshot.segments : []
  if (!segments.length) errors.push('Rapporten mangler ledningsstrekning.')
  for (const [index, segment] of segments.entries()) {
    const prefix = `Strekning ${index + 1}`
    if (!text(segment.id)) errors.push(`${prefix}: segment-ID mangler.`)
    if (!text(segment.assetId) && !(text(segment.fromNode) && text(segment.toNode))) errors.push(`${prefix}: ledningsidentifikasjon mangler.`)
    for (const [field, label] of [
      ['direction', 'inspeksjonsretning'], ['codingSystem', 'kodesystem/rapporteringsgrunnlag'],
      ['lengthReference', 'referansepunkt for lengde'], ['inspectionMethod', 'inspeksjonsmetode'],
      ['inspectionPurpose', 'inspeksjonsformål'], ['prework', 'rengjøring/forarbeid'],
      ['material', 'rørmateriale'], ['pipeUse', 'ledningstype/bruk'],
    ]) {
      if (!text(segment[field])) errors.push(`${prefix}: ${label} mangler.`)
    }
    if (!(Number(segment.dimensionMm) > 0)) errors.push(`${prefix}: gyldig dimensjon mangler.`)
    if (!(Number(segment.lengthM) > 0)) errors.push(`${prefix}: gyldig strekningslengde mangler.`)
  }

  const segmentIds = new Set(segments.map(segment => segment.id))
  const observations = Array.isArray(snapshot?.observations) ? snapshot.observations : []
  for (const [index, observation] of observations.entries()) {
    const prefix = `Observasjon ${index + 1}`
    if (!segmentIds.has(observation.segmentId)) errors.push(`${prefix}: ukjent segment-ID.`)
    if (!text(observation.code) || !text(observation.name)) errors.push(`${prefix}: kode eller navn mangler.`)
    if (!(Number.isFinite(Number(observation.distanceM)) && Number(observation.distanceM) >= 0)) errors.push(`${prefix}: gyldig lengdeposisjon mangler.`)
    if (!text(observation.clockPosition)) errors.push(`${prefix}: klokke-/tverrsnittsposisjon mangler.`)
    if (Number(observation.severity) >= 3 && !observation.photoFileId) errors.push(`${prefix}: grad 3 eller høyere mangler lagret observasjonsfoto.`)
    if (observation.reviewStatus !== 'confirmed') errors.push(`${prefix}: observasjonen er ikke operatørbekreftet.`)
  }

  if (!text(snapshot?.summary) || /ikke tilgjengelig|api-nøkkel/i.test(snapshot.summary)) errors.push('Faglig sammendrag mangler eller inneholder en systemfeilmelding.')
  // Skisse er valgfri (ikke krav for godkjenning), men en vedlagt skisse må være gyldig og høre til oppdraget.
  if (snapshot?.sketch) {
    const sketchCheck = validateSketch(snapshot.sketch.data)
    if (!sketchCheck.ok) errors.push(`Ledningsskissen er ugyldig: ${sketchCheck.errors.slice(0, 3).join(' ')}`)
    else if (text(snapshot.sketch.data.jobId) !== text(job.id)) errors.push('Ledningsskissen tilhører et annet oppdrag.')
  }
  return { valid: errors.length === 0, errors }
}

export function approvalChecklistComplete(checklist) {
  return REPORT_REVIEW_CHECKLIST.every(item => checklist?.[item.id] === true)
}

