import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { analyzeFrames } from '../src/lib/yolo.js'

if (!globalThis.crypto) globalThis.crypto = webcrypto
globalThis.localStorage = { getItem: () => JSON.stringify({ yoloServerUrl: 'http://synthetic.invalid' }) }
const requests = []
globalThis.fetch = async (_url, options) => {
  requests.push(JSON.parse(options.body))
  return { ok: true, json: async () => ({ findings: [] }) }
}
const frames = Array.from({ length: 11 }, (_, i) => ({ base64Jpeg: 'synthetic', timeSeconds: i, distanceMeters: i }))
await analyzeFrames(frames, {})
assert.equal(requests.length, 2)
assert.equal(requests[0].analysisId, requests[1].analysisId)
const frameIds = requests.flatMap(request => request.frames.map(frame => frame.frameId))
assert.equal(new Set(frameIds).size, 11)
assert.ok(frameIds.every(id => id.startsWith(`${requests[0].analysisId}:`)))
const first = requests[0].analysisId
requests.length = 0
await analyzeFrames(frames.slice(0, 1), {})
assert.notEqual(requests[0].analysisId, first)
console.log('YOLO analysis identity: unique analysis and frame IDs across batches passed')
