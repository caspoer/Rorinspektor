import test from 'node:test'
import assert from 'node:assert/strict'

test('analyzeFrames sends numeric dimensions as strings and preserves strings and null', async () => {
  const originalDescriptors = Object.fromEntries(
    ['localStorage', 'window', 'fetch'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]),
  )
  const requests = []
  const storage = { getItem: () => JSON.stringify({ vlmServerUrl: 'http://vlm.test' }) }

  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: storage })
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { localStorage: storage } })
  globalThis.fetch = async (_url, options) => {
    requests.push(JSON.parse(options.body))
    return { ok: true, json: async () => ({ findings: [] }) }
  }

  try {
    const { analyzeFrames } = await import('./vlm.js')
    const frame = { base64Jpeg: 'synthetic', timeSeconds: 0, distanceMeters: 0 }

    for (const dim of [150, '150', null]) {
      await analyzeFrames([frame], { dim })
    }

    assert.deepEqual(requests.map(request => request.dim), ['150', '150', null])
  } finally {
    for (const [key, descriptor] of Object.entries(originalDescriptors)) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else delete globalThis[key]
    }
  }
})
