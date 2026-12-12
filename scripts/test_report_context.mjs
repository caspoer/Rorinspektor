import assert from 'node:assert/strict'
import { confirmedReportObservations, formatReportObservations, observationFrameTime, reportImageUrl } from '../src/lib/reportContext.js'

const job = { segmenter: [
  { id: 'one', navn: 'Rør A', ledId: 'A', obs: [{ id: 'same', status: 'confirmed', kode: 'TK', avstand: 3, frameTime: 12 }] },
  { id: 'two', navn: 'Rør B', ledId: 'B', obs: [{ id: 'same', status: 'confirmed', kode: 'RE', avstand: 3 }, { status: 'pending', kode: 'NO' }] },
] }
const observations = confirmedReportObservations(job)
assert.equal(observations.length, 2)
const text = formatReportObservations(observations)
assert.match(text, /Segment: Rør A \(ID: one, lednings-ID: A\); TK/)
assert.match(text, /Segment: Rør B \(ID: two, lednings-ID: B\); RE/)
assert.doesNotMatch(text, /NO/)
assert.equal(reportImageUrl('data:image/png;base64,abcd'), 'data:image/png;base64,abcd')
assert.equal(reportImageUrl('abcd'), 'data:image/jpeg;base64,abcd')
assert.equal(observationFrameTime(observations[0]), 12)
assert.equal(observationFrameTime(observations[1]), null)
assert.equal(observationFrameTime({ frameTime: 0 }), 0)
assert.equal(observationFrameTime({ frameTime: -1 }), null)
console.log('Rapportkontekst: segment, bildeformat og faktisk videotid bestått')
