import assert from 'node:assert/strict'
import test from 'node:test'
import { analyzeFrames as analyzeClaude } from './anthropic.js'
import { analyzeFrames as analyzeGemini } from './gemini.js'

const frames = Array.from({ length: 6 }, (_, i) => ({
  timeSeconds: i * 3,
  distanceMeters: i * 0.3,
  base64Jpeg: 'synthetic-frame-' + i,
}))
const job = { rortype: 'PVC', dim: 110 }
const finding = {
  frameIndex: 1, kode: 'CRL', type: 'sprekk_lang',
  navn: 'Sprekk (langsgående)', grad: 3, klokke: '6',
  merknad: 'Syntetisk avvik', confidence: 0,
}
function respond(t, provider, texts) {
  let index = 0
  const mock = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/ai/' + provider)
    assert.equal(options.method, 'POST')
    assert.equal(options.credentials, 'include')
    assert.ok(index < texts.length, 'Uventet ekstra nettverkskall')
    return new Response(JSON.stringify({ text: texts[index++] }), {
      status: 200, headers: { 'content-type': 'application/json' },
    })
  })
  return mock
}

for (const [provider, analyze] of [['claude', analyzeClaude], ['gemini', analyzeGemini]]) {
  test(provider + ': eksplisitt tomt array er gyldig', async t => {
    respond(t, provider, ['[]'])
    assert.deepEqual(await analyze(frames.slice(0, 2), job), [])
  })
  test(provider + ': gyldig funn bruker riktig bilde og bevarer confidence=0', async t => {
    respond(t, provider, ['```json\n' + JSON.stringify([finding]) + '\n```'])
    const [result] = await analyze(frames.slice(0, 2), job)
    assert.equal(result.frameBase64, frames[1].base64Jpeg)
    assert.equal(result.frameTime, frames[1].timeSeconds)
    assert.equal(result.avstand, frames[1].distanceMeters)
    assert.equal(result.confidence, 0)
    assert.equal(result.status, 'pending')
    assert.equal(result.kode, 'CRL')
  })
  test(provider + ': informasjonskode har ikke skadegrad og klokke kan være heltall', async t => {
    respond(t, provider, [JSON.stringify([{ ...finding, kode: 'LCA', type: 'stikkledning', grad: 3, klokke: 9, navn: 'Modellens navn' }])])
    const [result] = await analyze(frames.slice(0, 2), job)
    assert.equal(result.grad, 0)
    assert.equal(result.klokke, '9')
    assert.equal(result.navn, 'Stikkledning (tilkobling)')
  })
  test(provider + ': bevarer merknad med kodegjerde inne i JSON', async t => {
    const merknad = 'syntetisk tekst med ```json'
    respond(t, provider, [JSON.stringify([{ ...finding, merknad }])])
    const [result] = await analyze(frames.slice(0, 2), job)
    assert.equal(result.merknad, merknad)
  })
  test(provider + ': avviser manglende tids- eller avstandsevidens', async t => {
    respond(t, provider, [JSON.stringify([finding])])
    const incomplete = [frames[0], { ...frames[1], distanceMeters: null }]
    await assert.rejects(analyze(incomplete, job), /batch 1\/1.*bildet mangler sporbar tid, avstand eller bildedata/)
  })
  test(provider + ': rått AI-svar inkluderes ikke i feilmeldingen', async t => {
    const marker = 'SYNTETISK-SVAR-SOM-IKKE-SKAL-VISES'
    respond(t, provider, [marker])
    await assert.rejects(analyze(frames.slice(0, 2), job), error => {
      assert.match(error.message, /batch 1\/1/)
      assert.ok(!error.message.includes(marker))
      return true
    })
  })
  const rejected = [
    ['ugyldig JSON', '['],
    ['tom tekst', ''],
    ['ikke-array', '{"observations":[]}'],
    ['null rad', '[null]'],
    ['ukjent kode', JSON.stringify([{ ...finding, kode: 'UKJENT' }])],
    ['motstridende kode og type', JSON.stringify([{ ...finding, type: 'rorbrudd' }])],
    ['manglende indeks', JSON.stringify([{ ...finding, frameIndex: undefined }])],
    ['indeks utenfor batch', JSON.stringify([{ ...finding, frameIndex: 9 }])],
    ['indeks av feil type', JSON.stringify([{ ...finding, frameIndex: '1' }])],
    ['desimalindeks', JSON.stringify([{ ...finding, frameIndex: 0.5 }])],
    ['negativ indeks', JSON.stringify([{ ...finding, frameIndex: -1 }])],
    ['manglende skadegrad', JSON.stringify([{ ...finding, grad: undefined }])],
    ['ugyldig klokke', JSON.stringify([{ ...finding, klokke: '13' }])],
    ['manglende confidence', JSON.stringify([{ ...finding, confidence: undefined }])],
    ['confidence utenfor intervall', JSON.stringify([{ ...finding, confidence: 101 }])],
    ['blanding av gyldig og ugyldig rad', JSON.stringify([finding, null])],
  ]
  for (const [description, response] of rejected) {
    test(provider + ': avviser ' + description, async t => {
      const mock = respond(t, provider, [response])
      await assert.rejects(analyze(frames.slice(0, 2), job), /batch 1\/1.*[Aa]nalysen er ikke fullført/)
      assert.equal(mock.mock.callCount(), 1)
    })
  }
  test(provider + ': andre batch feiler uten å returnere første batch som fullført', async t => {
    const mock = respond(t, provider, [JSON.stringify([finding]), 'ugyldig JSON'])
    await assert.rejects(analyze(frames, job), /batch 2\/2.*[Aa]nalysen er ikke fullført/)
    assert.equal(mock.mock.callCount(), 2)
  })
}
