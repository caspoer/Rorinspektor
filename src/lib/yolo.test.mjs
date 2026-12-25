import assert from 'node:assert/strict'
import test, { after } from 'node:test'
import { analyzeFrames } from './yolo.js'

// Use real storage.js/getSettings, with only the browser storage and network
// boundary mocked. No customer data, real image, server or model is used.
const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: { getItem: key => key === 'ri_settings' ? JSON.stringify({ yoloServerUrl: 'http://synthetic.invalid:8000/' }) : null },
})
after(() => {
  if (original) Object.defineProperty(globalThis, 'localStorage', original)
  else delete globalThis.localStorage
})

const frames = Array.from({ length: 11 }, (_, i) => ({
  base64Jpeg: 'synthetic-' + i,
  timeSeconds: i * 3,
  distanceMeters: i / 10,
}))
const good = () => new Response(JSON.stringify({ findings: [], materialPerFrame: [] }), { status: 200 })
const reject = (detail, status = 422) => new Response(JSON.stringify({ detail }), { status })
function mockFetch(t, responses = []) {
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(url, 'http://synthetic.invalid:8000/analyze')
    assert.equal(opts.method, 'POST')
    assert.equal(opts.headers['Content-Type'], 'application/json')
    requests.push(JSON.parse(opts.body))
    const next = responses[requests.length - 1]
    return next ? next() : good()
  })
  return requests
}

for (const [label, value, expected] of [
  ['lagret numerisk diameter', 150, '150'],
  ['tekstdiameter', '150', '150'],
  ['ukjent diameter', null, null],
  ['manglende diameter', undefined, undefined],
  ['desimaldiameter', 110.5, '110.5'],
]) {
  test(label + ' sendes uten å gjette måling', async t => {
    const calls = mockFetch(t)
    await analyzeFrames(frames.slice(0, 1), { dim: value, material: 'PVC' })
    assert.equal(calls.length, 1)
    assert.equal(calls[0].dim, expected)
    if (value === undefined) assert.equal(Object.hasOwn(calls[0], 'dim'), false)
    assert.equal(calls[0].material, 'PVC')
    assert.deepEqual(calls[0].frames, frames.slice(0, 1))
  })
}

test('alle batches sender samme normaliserte dim og bevarer fremdrift', async t => {
  const calls = mockFetch(t)
  const progress = []
  assert.deepEqual(await analyzeFrames(frames, { dim: 200 }, (...args) => progress.push(args)), [])
  assert.deepEqual(progress, [[1, 2], [2, 2]])
  assert.deepEqual(calls.map(c => c.dim), ['200', '200'])
  assert.equal(calls[0].frames.length, 10)
  assert.deepEqual(calls[1].frames, frames.slice(10))
})

test('422 viser valideringsfelt, batch og feilkategori uten rå input', async t => {
  const marker = 'SYNTETISK-INPUT-SOM-IKKE-SKAL-VISES'
  mockFetch(t, [() => reject([
    { loc: ['body', 'dim'], type: 'string_type', input: marker, msg: marker },
    { loc: ['body', 'frames', 0, 'distanceMeters'], type: 'float_parsing', input: marker },
    { loc: ['body', marker], type: marker, msg: marker, input: marker },
  ])])
  await assert.rejects(analyzeFrames(frames.slice(0, 1), { dim: 150 }), error => {
    assert.match(error.message, /422, batch 1\/1/)
    assert.match(error.message, /dim: må være tekst/)
    assert.match(error.message, /frames\[0\]\.distanceMeters: må være et gyldig tall/)
    assert.match(error.message, /forespørsel: ugyldig verdi/)
    assert.match(error.message, /Analysen er ikke fullført/)
    assert.ok(!error.message.includes(marker))
    return true
  })
})

test('422 uten JSON oppgir tydelig feil og batch', async t => {
  mockFetch(t, [() => new Response('<html>syntetisk feil</html>', { status: 422 })])
  await assert.rejects(analyzeFrames(frames.slice(0, 1), {}), /422, batch 1\/1.*Analysen er ikke fullført/)
})

test('503 henviser til modellport og health i stedet for feil diameter', async t => {
  mockFetch(t, [() => reject('syntetisk modellfeil', 503)])
  await assert.rejects(analyzeFrames(frames.slice(0, 1), {}), /503.*inference\.operationalReady/)
})

test('feil i andre batch avbryter analysen uten å returnere delvise funn', async t => {
  const calls = mockFetch(t, [
    () => new Response(JSON.stringify({ findings: [{ id: 'synthetic-finding' }] }), { status: 200 }),
    () => reject([{ loc: ['body', 'frames', 0, 'base64Jpeg'], type: 'missing' }]),
  ])
  await assert.rejects(analyzeFrames(frames, { dim: 150 }), /422, batch 2\/2.*frames\[0\]\.base64Jpeg: mangler/)
  assert.equal(calls.length, 2)
})

test('annet HTTP-problem oppgir status og batch uten å returnere null funn', async t => {
  mockFetch(t, [() => new Response('syntetisk feil', { status: 500 })])
  await assert.rejects(analyzeFrames(frames.slice(0, 1), {}), /500 \(batch 1\/1\).*Analysen er ikke fullført/)
})
