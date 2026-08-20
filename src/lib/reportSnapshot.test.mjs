import assert from 'node:assert/strict'
import test from 'node:test'

import {
  REPORT_REVIEW_CHECKLIST,
  approvalChecklistComplete,
  buildReportSnapshot,
  validateReportSnapshot,
} from './reportSnapshot.js'

function validJob() {
  return {
    id: 'JOB-1', oppdragNr: 'OPP-1', kunde: 'Kunde AS', addr: 'Testveien 1', firma: 'Inspeksjon AS',
    operatør: 'Ola Operatør', dato: '2026-08-20',
    segmenter: [{
      id: 'SEG-1', fraKum: 'K1', tilKum: 'K2', retning: 'Medstrøms', ledId: 'LED-1', dim: 150,
      material: 'PVC', rorBruk: 'Spillvann', forarbeid: 'Høytrykkspylt', kameratype: 'Push-kamera',
      lengde: 12.5, standard: 'Norsk Vann 234/2018', inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
      inspeksjonsformal: 'Tilstandskontroll', lengdeReferanse: 'Senter kumlokk',
      obs: [{
        id: 'OBS-1', type: 'stikkledning', kode: 'TK', navn: 'Tilkobling', status: 'confirmed',
        avstand: 4.2, klokke: '3', grad: 3, sourceFileId: 'FILE-1',
      }],
    }],
  }
}

test('buildReportSnapshot captures the immutable operator report inputs', () => {
  const snapshot = buildReportSnapshot(validJob(), 'Faglig kontrollert sammendrag.', '2026-08-20T12:00:00.000Z')
  assert.equal(snapshot.schemaVersion, 2)
  assert.equal(snapshot.formalConformanceClaimed, false)
  assert.equal(snapshot.segments[0].lengthReference, 'Senter kumlokk')
  assert.equal(snapshot.observations[0].photoFileId, 'FILE-1')
  assert.deepEqual(validateReportSnapshot(snapshot), { valid: true, errors: [] })
})

test('validateReportSnapshot rejects incomplete RIN-adapted report data', () => {
  const job = validJob()
  job.segmenter[0].lengdeReferanse = ''
  job.segmenter[0].obs[0].sourceFileId = ''
  const snapshot = buildReportSnapshot(job, 'Rapport ikke tilgjengelig – sjekk API-nøkkel.')
  const result = validateReportSnapshot(snapshot)
  assert.equal(result.valid, false)
  assert.ok(result.errors.some(error => error.includes('referansepunkt for lengde')))
  assert.ok(result.errors.some(error => error.includes('observasjonsfoto')))
  assert.ok(result.errors.some(error => error.includes('systemfeilmelding')))
})

test('approval checklist requires every explicit operator confirmation', () => {
  const checklist = Object.fromEntries(REPORT_REVIEW_CHECKLIST.map(item => [item.id, true]))
  assert.equal(approvalChecklistComplete(checklist), true)
  checklist.photos = false
  assert.equal(approvalChecklistComplete(checklist), false)
})

