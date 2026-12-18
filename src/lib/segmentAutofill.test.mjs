import test from 'node:test'
import assert from 'node:assert/strict'
import { buildSegmentDraft } from './segmentAutofill.js'

test('bekreftet avvik gir faglig utkast uten å gjette lengde', () => {
  const s = { dim: '150', material: 'Plast', lengde: 0, obs: [
    { status: 'confirmed', navn: 'Avleiring (løs)', kode: 'DEB', grad: 3, avstand: 3.6, klokke: '12', merknad: 'Belegg', frameTime: 36 },
    { status: 'pending', navn: 'Uavklart sprekk' },
    { status: 'rejected', navn: 'Avvist rot' },
  ]}
  const r = buildSegmentDraft(s)
  assert.equal(r.confirmedCount, 1)
  assert.match(r.patch.generellKommentar, /DEB/)
  assert.match(r.patch.generellKommentar, /3,6 m/)
  assert.match(r.patch.generellKommentar, /intern grad 3/)
  assert.doesNotMatch(r.patch.generellKommentar, /Uavklart|Avvist rot/)
  assert.equal(r.patch.lagringsmedium, 'Digital video')
  assert.equal(r.patch.lengde, undefined)
  assert.ok(r.missing.includes('Strekningslengde'))
})
test('beholder manuelle felter, henter navn fra dokumenterte endepunkter', () => {
  const r = buildSegmentDraft({ fraKum: 'A', tilKum: 'B', generellKommentar: 'Egen tekst', lagringsmedium: 'Arkiv' })
  assert.deepEqual(r.patch, { navn: 'A – B' })
})
test('ikke noe funn er ikke bevis på feilfritt rør', () => {
  const r = buildSegmentDraft({ obs: [{ status: 'pending', kode: 'DEB' }] })
  assert.equal(r.patch.generellKommentar, undefined)
  assert.ok(r.missing.includes('Segmentkommentar'))
})
test('bevarer null og signert posisjon uten å lage oppdiktet lengde', () => {
  const r = buildSegmentDraft({ obs: [{ status: 'confirmed', kode: 'DEB', avstand: -8.3 }, { status: 'confirmed', kode: 'RE', avstand: null }] })
  assert.match(r.patch.generellKommentar, /[-−]8,3 m/)
  assert.match(r.patch.generellKommentar, /posisjon ikke oppgitt/)
  assert.equal(r.patch.lengde, undefined)
})
