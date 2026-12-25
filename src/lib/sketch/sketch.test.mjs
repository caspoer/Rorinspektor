import test from 'node:test'
import assert from 'node:assert/strict'

import {
  addElement, confirmElement, createEmptySketch, removeElement, simplifyPath, sketchBounds,
  updateElement, validateSketch,
} from './model.js'
import {
  buildSketchFromJob, clockSide, CONNECTION_STUB_M, mergeAutoDraft, parseClockHour,
} from './autoLayout.js'
import { sketchToSvgString } from './render.js'

const NOW = '2026-12-18T00:00:00.000Z'

function job(segmenter) {
  return { id: 'job-1', segmenter }
}

function obs(fields) {
  return { status: 'confirmed', ...fields }
}

const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-6, `${actual} != ${expected}`)

test('tom skisse er gyldig', () => {
  const sketch = createEmptySketch('job-1', NOW)
  assert.deepEqual(validateSketch(sketch), { ok: true, errors: [] })
  assert.equal(sketchBounds(sketch), null)
})

test('validering avviser ukjent type, for få punkter og duplikat-id', () => {
  const sketch = {
    ...createEmptySketch('j', NOW),
    elements: [
      { id: 'a', type: 'ror', points: [{ x: 0, y: 0 }] },
      { id: 'a', type: 'ukjent', x: 0, y: 0 },
      { id: 'b', type: 'kum', x: Number.NaN, y: 0 },
    ],
  }
  const { ok, errors } = validateSketch(sketch)
  assert.equal(ok, false)
  assert.ok(errors.some(error => error.includes('minst to punkter')))
  assert.ok(errors.some(error => error.includes('ukjent type')))
  assert.ok(errors.some(error => error.includes('duplikat id')))
  assert.ok(errors.some(error => error.includes('ugyldig posisjon')))
})

test('add/update/confirm/remove er immutable og validerer', () => {
  const empty = createEmptySketch('j', NOW)
  const one = addElement(empty, { id: 'k1', type: 'kum', x: 1, y: 2, label: 'K1', auto: true }, NOW)
  assert.equal(empty.elements.length, 0)
  assert.throws(() => addElement(one, { id: 'k1', type: 'kum', x: 0, y: 0 }), /finnes allerede/)
  assert.throws(() => updateElement(one, 'k1', { x: 'feil' }), /ugyldig posisjon/)
  const moved = updateElement(one, 'k1', { x: 5, type: 'hus' }, NOW)
  assert.equal(moved.elements[0].x, 5)
  assert.equal(moved.elements[0].type, 'kum', 'type kan ikke endres')
  assert.equal(confirmElement(moved, 'k1', NOW).elements[0].auto, false)
  assert.equal(removeElement(moved, 'k1', NOW).elements.length, 0)
  assert.equal(removeElement(moved, 'finnes-ikke', NOW), moved)
})

test('simplifyPath beholder endepunkter og fjerner punkter på rett linje', () => {
  const line = Array.from({ length: 50 }, (_, i) => ({ x: i, y: 0 }))
  assert.deepEqual(simplifyPath(line, 0.1), [{ x: 0, y: 0 }, { x: 49, y: 0 }])
  const corner = [{ x: 0, y: 0 }, { x: 5, y: 0.01 }, { x: 10, y: 0 }, { x: 10, y: 10 }]
  assert.deepEqual(simplifyPath(corner, 0.1), [{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 10, y: 10 }])
})

test('klokkeposisjon tolkes til side', () => {
  assert.equal(parseClockHour('3'), 3)
  assert.equal(parseClockHour('kl. 09'), 9)
  assert.equal(parseClockHour('2-4'), 2)
  assert.equal(parseClockHour(''), null)
  assert.equal(parseClockHour('13'), null)
  assert.equal(clockSide(3), 'right')
  assert.equal(clockSide(9), 'left')
  assert.equal(clockSide(12), 'vertical')
  assert.equal(clockSide(null), null)
})

test('autoutkast: rett strekk med kummer og TK på riktig side', () => {
  const { sketch, warnings } = buildSketchFromJob(job([{
    id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 20, dim: 160, material: 'PVC',
    obs: [
      obs({ id: 'o1', type: 'stikkledning', kode: 'LCA', avstand: 5, klokke: '3' }),
      obs({ id: 'o2', type: 'stikkledning', kode: 'LCA', avstand: 12, klokke: '9' }),
      { id: 'o3', type: 'stikkledning', kode: 'LCA', avstand: 15, klokke: '3', status: 'pending' },
      obs({ id: 'o4', type: 'sprekk', kode: 'BAB', avstand: 7, klokke: '12' }),
    ],
  }]), { now: NOW })

  assert.deepEqual(warnings, [])
  assert.equal(validateSketch(sketch).ok, true)
  const byId = Object.fromEntries(sketch.elements.map(element => [element.id, element]))
  assert.deepEqual(Object.keys(byId).sort(), ['auto-kum-k1', 'auto-kum-k2', 'auto-obs-o1', 'auto-obs-o2', 'auto-seg-s1'])
  assert.deepEqual(byId['auto-seg-s1'].points, [{ x: 0, y: 0 }, { x: 20, y: 0 }])
  assert.equal(byId['auto-seg-s1'].label, 'K1–K2 · Ø160 · PVC · 20 m')
  assert.equal(byId['auto-kum-k2'].x, 20)
  // Kl. 3 = høyre i kjøreretning øst = positiv y i SVG.
  assert.deepEqual(byId['auto-obs-o1'].points, [{ x: 5, y: 0 }, { x: 5, y: CONNECTION_STUB_M }])
  assert.deepEqual(byId['auto-obs-o2'].points, [{ x: 12, y: 0 }, { x: 12, y: -CONNECTION_STUB_M }])
  assert.ok(sketch.elements.every(element => element.auto === true))
  assert.equal(byId['auto-obs-o1'].linkedObservationId, 'o1')
})

test('autoutkast: retningsendring gir knekk og neste strekk fortsetter fra kummen', () => {
  const { sketch, warnings } = buildSketchFromJob(job([
    { id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 10, obs: [obs({ id: 'r1', type: 'retningsendring', kode: 'BDB', avstand: 4, klokke: '3' })] },
    { id: 's2', fraKum: 'K2', tilKum: 'K3', lengde: 5, obs: [] },
  ]), { now: NOW })
  assert.deepEqual(warnings, [])
  const byId = Object.fromEntries(sketch.elements.map(element => [element.id, element]))
  const pipe = byId['auto-seg-s1'].points
  assert.equal(pipe.length, 3)
  assert.deepEqual(pipe[1], { x: 4, y: 0 })
  close(pipe[2].x, Math.round((4 + 6 * Math.SQRT1_2) * 1000) / 1000)
  close(pipe[2].y, Math.round(6 * Math.SQRT1_2 * 1000) / 1000)
  assert.equal(byId['auto-obs-r1'].type, 'bend')
  const second = byId['auto-seg-s2'].points
  assert.deepEqual(second[0], pipe[2], 's2 starter i K2')
  assert.ok(second[1].y > second[0].y, 's2 fortsetter i samme retning etter knekk')
  assert.equal(sketch.elements.filter(element => element.id === 'auto-kum-k2').length, 1)
})

test('autoutkast: manglende data gir advarsler, ikke gjetting', () => {
  const { sketch, warnings } = buildSketchFromJob(job([
    { id: 's1', fraKum: 'A', tilKum: 'B', obs: [
      obs({ id: 't1', type: 'stikkledning', kode: 'LCA', klokke: '3' }),
      obs({ id: 't2', kode: 'LCB', avstand: '6,5', klokke: '12' }),
    ] },
    { id: 's2', fraKum: 'X', tilKum: 'Y', lengde: 4, obs: [obs({ id: 't3', kode: 'LCA', avstand: 9, klokke: '9' })] },
  ]), { now: NOW })
  assert.equal(validateSketch(sketch).ok, true)
  assert.ok(warnings.some(warning => warning.includes('t1') || warning.includes('mangler avstand')))
  assert.ok(warnings.some(warning => warning.includes('lengde mangler')))
  assert.ok(warnings.some(warning => warning.includes('vertikal')))
  assert.ok(warnings.some(warning => warning.includes('lenger enn strekket')))
  const ids = sketch.elements.map(element => element.id)
  assert.ok(!ids.includes('auto-obs-t1'))
  assert.ok(ids.includes('auto-obs-t2'))
  const s2 = sketch.elements.find(element => element.id === 'auto-seg-s2')
  assert.ok(s2.points[0].y > 0, 'ukoblet strekk legges på ny rad')
  const t3 = sketch.elements.find(element => element.id === 'auto-obs-t3')
  assert.equal(t3.points[0].x, 4, 'TK utenfor strekket plasseres ved enden')
})

test('mergeAutoDraft beholder manuelle og bekreftede elementer', () => {
  const first = buildSketchFromJob(job([{ id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 10, obs: [] }]), { now: NOW }).sketch
  let edited = confirmElement(first, 'auto-kum-k1', NOW)
  edited = updateElement(edited, 'auto-kum-k1', { x: -3 }, NOW)
  edited = addElement(edited, { id: 'hus-1', type: 'hus', x: 5, y: -8, label: 'Bolig' }, NOW)
  const second = buildSketchFromJob(job([{ id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 12, obs: [] }]), { now: NOW }).sketch
  const merged = mergeAutoDraft(edited, second, NOW)
  const byId = Object.fromEntries(merged.elements.map(element => [element.id, element]))
  assert.equal(byId['auto-kum-k1'].x, -3)
  assert.equal(byId['hus-1'].label, 'Bolig')
  assert.equal(byId['auto-kum-k2'].x, 12)
  assert.equal(validateSketch(merged).ok, true)
})

test('SVG-rendering escaper tekst og har gyldig viewBox', () => {
  const sketch = addElement(createEmptySketch('j', NOW), { id: 't', type: 'tekst', x: 0, y: 0, label: '<script>&"' }, NOW)
  const svg = sketchToSvgString(sketch, { widthPx: 800 })
  assert.ok(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg" width="800"'))
  assert.ok(svg.includes('&lt;script&gt;&amp;&quot;'))
  assert.ok(!svg.includes('<script>'))
  assert.match(svg, /viewBox="-?[\d.]+ -?[\d.]+ [\d.]+ [\d.]+"/)
  const full = buildSketchFromJob(job([{ id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 10, obs: [obs({ id: 'o1', kode: 'LCA', avstand: 3, klokke: '3' })] }]), { now: NOW }).sketch
  const rendered = sketchToSvgString(full)
  assert.equal((rendered.match(/<circle /g) || []).length, 2)
  assert.equal((rendered.match(/<polyline /g) || []).length, 2)
  assert.ok(rendered.includes('stroke-dasharray'), 'utkast vises stiplet')
  assert.ok(!sketchToSvgString(full, { showDraft: false }).includes('stroke-dasharray'))
})

// ── Fase 2: redigering ────────────────────────────────────────────────────────
import { hitTest, snapPoint, translateElement, distanceToPolyline, newElementId } from './interaction.js'
import { createHistory, pushHistory, replacePresent, undo, redo, canUndo, canRedo, HISTORY_LIMIT } from './history.js'
import { loadSketch, saveSketch, deleteSketch, sketchStorageKey } from './sketchStore.js'
import { labelPlacement } from './render.js'

function memoryStore() {
  const data = new Map()
  return {
    getItem: key => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: key => data.delete(key),
    data,
  }
}

test('hitTest finner linje, kum og label innen toleranse', () => {
  let sketch = createEmptySketch('j', NOW)
  sketch = addElement(sketch, { id: 'r', type: 'ror', points: [{ x: 0, y: 0 }, { x: 10, y: 0 }], label: 'K1–K2' }, NOW)
  sketch = addElement(sketch, { id: 'k', type: 'kum', x: 10, y: 0, label: 'K2' }, NOW)
  assert.deepEqual(hitTest(sketch, { x: 5, y: 0.3 }, 0.5), { id: 'r', part: 'shape' })
  assert.deepEqual(hitTest(sketch, { x: 10.2, y: 0.1 }, 0.5), { id: 'k', part: 'shape' }, 'nærmeste vinner')
  assert.equal(hitTest(sketch, { x: 5, y: 5 }, 0.5), null)
  const label = labelPlacement(sketch.elements[0])
  assert.deepEqual(hitTest(sketch, { x: label.x, y: label.y - 0.3 }, 0.5), { id: 'r', part: 'label' })
})

test('label kan forskyves og valideres', () => {
  let sketch = addElement(createEmptySketch('j', NOW), { id: 'k', type: 'kum', x: 0, y: 0, label: 'K1' }, NOW)
  const before = labelPlacement(sketch.elements[0])
  sketch = updateElement(sketch, 'k', { labelDx: 2, labelDy: -1 }, NOW)
  const after = labelPlacement(sketch.elements[0])
  close(after.x - before.x, 2)
  close(after.y - before.y, -1)
  assert.throws(() => updateElement(sketch, 'k', { labelDx: 'x' }), /labelDx/)
})

test('translate, snap og avstand', () => {
  assert.deepEqual(translateElement({ id: 'a', type: 'kum', x: 1, y: 1 }, 2, 3), { id: 'a', type: 'kum', x: 3, y: 4 })
  assert.deepEqual(translateElement({ id: 'b', type: 'ror', points: [{ x: 0, y: 0 }, { x: 1, y: 0 }] }, 1, 1).points, [{ x: 1, y: 1 }, { x: 2, y: 1 }])
  assert.deepEqual(snapPoint({ x: 1.26, y: -0.74 }, 0.5), { x: 1.5, y: -0.5 })
  close(distanceToPolyline({ x: 5, y: 2 }, [{ x: 0, y: 0 }, { x: 10, y: 0 }]), 2)
  assert.notEqual(newElementId('kum'), newElementId('kum'))
})

test('historikk: angre, gjør om, replace og tak', () => {
  let h = createHistory('a')
  h = pushHistory(h, 'b')
  h = replacePresent(h, 'b2')
  h = pushHistory(h, 'c')
  assert.equal(h.present, 'c')
  h = undo(h)
  assert.equal(h.present, 'b2')
  assert.ok(canRedo(h))
  h = redo(h)
  assert.equal(h.present, 'c')
  h = pushHistory(undo(h), 'd')
  assert.equal(canRedo(h), false, 'ny endring tømmer gjør om')
  let long = createHistory(0)
  for (let i = 1; i <= HISTORY_LIMIT + 20; i += 1) long = pushHistory(long, i)
  assert.equal(long.past.length, HISTORY_LIMIT)
  assert.equal(canUndo(createHistory('x')), false)
})

test('lokal lagring: rundtur, ugyldige data overskrives ikke, full lagring gir tydelig feil', () => {
  const store = memoryStore()
  assert.deepEqual(loadSketch('job-1', store), { sketch: null, error: null })
  const sketch = addElement(createEmptySketch('job-1', NOW), { id: 'k', type: 'kum', x: 0, y: 0, label: 'K1' }, NOW)
  saveSketch(sketch, store)
  assert.deepEqual(loadSketch('job-1', store).sketch, sketch)
  store.setItem(sketchStorageKey('job-2'), '{ødelagt')
  const broken = loadSketch('job-2', store)
  assert.equal(broken.sketch, null)
  assert.match(broken.error, /ødelagt/)
  assert.equal(store.getItem(sketchStorageKey('job-2')), '{ødelagt')
  assert.throws(() => saveSketch({ ...sketch, elements: [{ id: 'x', type: 'ror', points: [] }] }, store), /ikke lagret/)
  const full = { ...memoryStore(), setItem: () => { const error = new Error('full'); error.name = 'QuotaExceededError'; throw error } }
  assert.throws(() => saveSketch(sketch, full), /lagringsplassen på enheten er full/)
  deleteSketch('job-1', store)
  assert.equal(store.getItem(sketchStorageKey('job-1')), null)
})

// ── Fase 3: PDF-tegning og synk-hjelpere ─────────────────────────────────────
import { newestSketch, fetchServerSketch, pushServerSketch, serverSketchSupported } from './sketchStore.js'
import { drawSketchOnPdf } from './pdf.js'
import { jsPDF } from 'jspdf'

const draftJob = () => job([{ id: 's1', fraKum: 'K1', tilKum: 'K2', lengde: 12, obs: [obs({ id: 'o1', kode: 'LCA', avstand: 4, klokke: '3' })] }])

test('newestSketch velger nyeste updatedAt og tåler manglende sider', () => {
  const a = { updatedAt: '2026-12-18T08:00:00.000Z' }
  const b = { updatedAt: '2026-12-18T09:00:00.000Z' }
  assert.equal(newestSketch(a, b), b)
  assert.equal(newestSketch(b, a), b)
  assert.equal(newestSketch(null, a), a)
  assert.equal(newestSketch(a, null), a)
  assert.equal(newestSketch(null, null), null)
})

test('serversynk er av til API-et finnes, og ugyldig serverskisse ignoreres', async () => {
  assert.equal(serverSketchSupported({}), false)
  assert.equal(await fetchServerSketch('j', {}), null)
  assert.equal(await pushServerSketch(createEmptySketch('j', NOW), {}), null)
  const api = data => ({ getSketch: async () => ({ sketch: data ? { data } : null }), saveSketch: async () => ({ sketch: { revision: 1 } }) })
  assert.equal(await fetchServerSketch('j', api(null)), null)
  assert.equal(await fetchServerSketch('j', api({ format: 'feil' })), null)
  const sketch = createEmptySketch('j', NOW)
  assert.deepEqual(await fetchServerSketch('j', api(sketch)), sketch)
  assert.deepEqual(await pushServerSketch(sketch, api(null)), { revision: 1 })
})

test('drawSketchOnPdf tegner skissen som vektor med tekst i jsPDF (fungerer i Node)', () => {
  const { sketch } = buildSketchFromJob({ ...draftJob(), id: 'job-1' }, { now: NOW })
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  assert.equal(drawSketchOnPdf(doc, createEmptySketch('j', NOW), { x: 10, y: 10, width: 100, height: 100 }), null)
  const drawn = drawSketchOnPdf(doc, sketch, { x: 10, y: 10, width: 180, height: 200 })
  assert.ok(drawn.scale > 0 && drawn.width <= 180.0001 && drawn.height <= 200.0001)
  const text = Buffer.from(doc.output('arraybuffer')).toString('latin1')
  assert.ok(text.includes('K1') && text.includes('LCA 4 m'))
})

// ── Integrasjon: rapportsnapshot og PDF ───────────────────────────────────────
import { buildReportSnapshot, validateReportSnapshot } from '../reportSnapshot.js'
import { buildPdfBytes, snapshotToPdfData } from '../exportPdf.js'

test('rapportsnapshot fryser skissen og validerer den', () => {
  const { sketch } = buildSketchFromJob({ ...draftJob(), id: 'job-1' }, { now: NOW })
  const without = buildReportSnapshot({ id: 'job-1', segmenter: [] }, 'x', NOW)
  assert.equal('sketch' in without, false, 'uten skisse er snapshotet uendret')
  const snapshot = buildReportSnapshot({ id: 'job-1', segmenter: [] }, 'x', NOW, { sketch })
  assert.equal(snapshot.sketch.elementCount, sketch.elements.length)
  assert.equal(snapshot.sketch.draftCount, sketch.elements.length)
  assert.deepEqual(snapshot.sketch.data, sketch)
  const sketchErrors = value => validateReportSnapshot(value).errors.filter(error => error.includes('Ledningsskissen'))
  assert.deepEqual(sketchErrors(snapshot), [])
  assert.equal(sketchErrors({ ...snapshot, sketch: { ...snapshot.sketch, data: { ...sketch, jobId: 'annen' } } }).length, 1)
  assert.equal(sketchErrors({ ...snapshot, sketch: { ...snapshot.sketch, data: { ...sketch, elements: [{ id: 'x', type: 'kum' }] } } }).length, 1)
})

test('PDF får egen skisseside som vektor, også fra snapshot (servervei)', () => {
  const { sketch } = buildSketchFromJob({ ...draftJob(), id: 'job-1' }, { now: NOW })
  const pdfText = bytes => Buffer.from(bytes).toString('latin1')
  const baseJob = { id: 'job-1', oppdragNr: 'T-1', segmenter: [] }
  assert.ok(!pdfText(buildPdfBytes(baseJob, [], 'Sammendrag', {})).includes('LEDNINGSSKISSE'))
  const withSketch = pdfText(buildPdfBytes(baseJob, [], 'Sammendrag', { sketch }))
  assert.ok(withSketch.includes('LEDNINGSSKISSE'))
  assert.ok(withSketch.includes('ubekreftet autoutkast'))
  const data = snapshotToPdfData(buildReportSnapshot(baseJob, 'Sammendrag', NOW, { sketch }))
  assert.deepEqual(data.sketch, sketch)
  assert.ok(pdfText(buildPdfBytes(data.job, data.observations, data.reportText, { sketch: data.sketch })).includes('LEDNINGSSKISSE'))
})
