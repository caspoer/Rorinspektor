import test from 'node:test'
import assert from 'node:assert/strict'
import { parseReviewedDistance, assertPositionReview } from './livePosition.js'
import { saveConfirmedReview } from './reviewObservations.js'

test('parse signed DVR separately from nonnegative report positions', () => {
  for (const input of ['', null, '-8,30', '3e2', 'NaN', '2.345']) assert.equal(parseReviewedDistance(input), null)
  assert.equal(parseReviewedDistance('0'), 0)
  assert.equal(parseReviewedDistance('8,30'), 8.3)
})
test('requires confirmation before saving OCR or manual positions', () => {
  for (const f of [
    { distanceSource: 'dvr_ocr', avstand: 8.3 },
    { distanceSource: 'manual_required', avstand: null, positionChecked: true },
    { distanceSource: 'manual_required', avstand: -8.3, positionChecked: true },
  ]) assert.throws(() => assertPositionReview([f]))
  assert.doesNotThrow(() => assertPositionReview([{ distanceSource: 'manual_required', avstand: 0, positionChecked: true }]))
  assert.doesNotThrow(() => assertPositionReview([{ avstand: 3 }]))
})
test('unverified proposal cannot reach storage', () => {
  let saved = false
  assert.throws(() => saveConfirmedReview({
    getJob: () => ({obs: []}), saveJob: () => { saved = true },
    jobId: 'test', confirmed: [{distanceSource: 'manual_required', avstand: null}],
  }))
  assert.equal(saved, false)
})
