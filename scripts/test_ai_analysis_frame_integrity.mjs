import assert from 'node:assert/strict'
import { analyzeFrames as anthropic } from '../src/lib/anthropic.js'
import { analyzeFrames as gemini } from '../src/lib/gemini.js'

// Stub every network request. Inputs and API responses below are synthetic.
globalThis.localStorage = { getItem: () => JSON.stringify({ apiKey: 'synthetic', geminiApiKey: 'synthetic' }) }
const frames = [
  { timeSeconds: 1, distanceMeters: 0.1, base64Jpeg: 'synthetic-first' },
  { timeSeconds: 2, distanceMeters: 0.2, base64Jpeg: 'synthetic-second' },
]
const info = { rortype: 'test', dim: 150 }
let replyText
let calls = 0
globalThis.fetch = async url => {
  calls++
  const json = String(url).includes('anthropic')
    ? { content: replyText == null ? [] : [{ type: 'text', text: replyText }] }
    : { candidates: [{ content: { parts: replyText == null ? [] : [{ text: replyText }] } }] }
  return { ok: true, json: async () => json }
}
for (const [name, analyze] of [['Anthropic', anthropic], ['Gemini', gemini]]) {
  replyText = '[]'
  assert.deepEqual(await analyze(frames, info), [], `${name}: empty array is valid`)
  for (const bad of [null, '', 'not JSON', '{}', '[{"frameIndex":-1}]', '[{"frameIndex":2}]',
    '[{"frameIndex":0.5}]', '[{"frameIndex":"0"}]', '[{}]', '[null]', '[{"frameIndex":0}]',
    '[{"frameIndex":0,"kode":"UNKNOWN","type":"sprekk_lang"}]',
    '[{"frameIndex":0,"kode":"CRL","type":"sprekk_tverr"}]',
    '[{"frameIndex":0,"kode":"CRL"}]']) {
    replyText = bad
    await assert.rejects(analyze(frames, info), undefined, `${name}: should reject ${bad}`)
  }
  replyText = JSON.stringify([{ frameIndex: 1, kode: 'CRL', type: 'sprekk_lang', navn: 'synthetic misleading label', grad: 4, confidence: 0 }])
  const [finding] = await analyze(frames, info)
  assert.equal(finding.frameBase64, 'synthetic-second')
  assert.equal(finding.frameTime, 2)
  assert.equal(finding.avstand, 0.2)
  assert.equal(finding.kode, 'CRL')
  assert.equal(finding.type, 'sprekk_lang')
  assert.equal(finding.navn, 'Sprekk (langsgående)')
  assert.equal(finding.confidence, 0)
  assert.equal(finding.grad, null)
  assert.equal(finding.suggestedGrad, 4)
  assert.equal(finding.gradeSource, 'not_assessed')
  assert.equal(finding.status, 'pending')
}
assert.ok(calls > 0)
console.log('AI-response validation: both providers reject bad or missing frame indexes and malformed/missing responses; empty results remain valid')
