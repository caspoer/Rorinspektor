import assert from 'node:assert/strict'
import { encode } from 'fast-png'
import { buildReportPdf } from '../src/lib/exportPdf.js'

// Synthetic 1×1 PNG, with no inspection data.
const png = encode({ width: 1, height: 1, channels: 3, data: Uint8Array.from([255, 0, 0]) })
const image = `data:image/png;base64,${Buffer.from(png).toString('base64')}`
const job = {
  id: 'JOB-1', kunde: 'TESTKUNDE', dato: '2026-12-09',
  segmenter: [
    { navn: 'SegmentAlpha', ledId: 'PIPE-A', retning: 'MOT', dim: 0, lengde: 0,
      obs: [{ status: 'confirmed', kode: 'OBS-A', navn: 'Test A', avstand: 3, grad: 0, frameBase64: image },
            { status: 'pending', kode: 'PENDING-A', avstand: 3, frameBase64: image }] },
    { navn: 'SegmentBeta', ledId: 'PIPE-B', retning: null, lengde: 12.5,
      obs: [{ status: 'confirmed', kode: 'OBS-B', navn: 'Test B', avstand: 3, avstandKilde: 'estimat', frameBase64: image },
            { status: 'confirmed', kode: 'OBS-C', avstand: 0, frameBase64: 'bad-image' },
            { status: 'confirmed', kode: 'OBS-D', avstand: null }] },
  ],
}

const { doc, warnings } = buildReportPdf(job, 'Dette er et syntetisk forslag.')
const pdf = Buffer.from(doc.output('arraybuffer')).toString('latin1')
for (const text of ['SegmentAlpha', 'SegmentBeta', 'PIPE-A', 'PIPE-B', 'OBS-A', 'OBS-B',
                    'OBS-C', 'OBS-D', 'MOT', 'Ikke oppgitt', '0 mm', '0 m',
                    'Bilde er ikke lagret', 'bildet kunne ikke leses', 'AI-generert vurdering']) {
  assert.ok(pdf.includes(text), `PDF mangler ${text}`)
}
assert.ok(!pdf.includes('PENDING-A'))
assert.ok(!pdf.includes('undefined'))
assert.ok(!pdf.includes('Gemini-TV kompatibel'))
assert.ok(!pdf.includes('RIN T25:2012'))
assert.ok(pdf.includes('/Subtype /Image'), 'Tilgjengelig bilde ble ikke lagt inn i PDF')
assert.ok(pdf.indexOf('SegmentAlpha') < pdf.indexOf('OBS-A'))
assert.ok(pdf.indexOf('OBS-A') < pdf.indexOf('SegmentBeta'))
assert.ok(pdf.indexOf('SegmentBeta') < pdf.indexOf('OBS-B'))
// Observasjoner sorteres på avstand som i skjermrapporten: OBS-C (0 m) før OBS-B (3 m).
assert.ok(pdf.indexOf('OBS-C') < pdf.indexOf('OBS-B'))
// Uendret estimat merkes, så målt og estimert avstand kan skilles.
assert.ok(pdf.includes('3 m \\(est.\\)'), 'Estimert avstand er ikke merket')
assert.ok(pdf.includes('12,5 m') && !pdf.includes('12.5 m'), 'Avstand/lengde skal ha desimalkomma')
assert.equal(warnings.length, 1)
assert.match(warnings[0], /Segment 2, observasjon 1/)
console.log('PDF-test bestått: segmenter, bekreftede observasjoner, nullverdier, bilder og bildefeil.')
