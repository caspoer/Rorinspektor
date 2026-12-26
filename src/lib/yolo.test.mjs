import test from 'node:test'
import assert from 'node:assert/strict'

function installLocalStorage(settingsObject) {
  const store = new Map()
  store.set('ri_settings', JSON.stringify(settingsObject))
  global.localStorage = {
    getItem(key) { return store.has(key) ? store.get(key) : null },
    setItem(key, value) { store.set(key, String(value)) },
    removeItem(key) { store.delete(key) },
  }
}

async function loadYoloModule() {
  return import(`./yolo.js?test=${Date.now()}-${Math.random()}`)
}

test('analyzeFrames posts expected payload to YOLO server', async () => {
  installLocalStorage({ yoloServerUrl: 'https://yolo.example.test/' })
  const calls = []
  global.fetch = async (url, options) => {
    calls.push({ url, options })
    return {
      ok: true,
      status: 200,
      async json() { return { findings: [{ id: 'F1' }], materialPerFrame: [] } },
    }
  }

  const { analyzeFrames } = await loadYoloModule()
  const findings = await analyzeFrames(
    [{ base64Jpeg: 'abc', timeSeconds: 1, distanceMeters: 2 }],
    { dim: 150, material: 'Betong' },
    null,
  )

  assert.equal(findings.length, 1)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, 'https://yolo.example.test/analyze')
  const body = JSON.parse(calls[0].options.body)
  assert.equal(body.dim, 150)
  assert.equal(body.material, 'Betong')
})

test('analyzeFrames throws when YOLO URL is missing', async () => {
  installLocalStorage({})
  global.fetch = async () => {
    throw new Error('fetch should not be called')
  }

  const { analyzeFrames } = await loadYoloModule()
  await assert.rejects(
    () => analyzeFrames([], { dim: '150' }, null),
    /YOLO server-URL mangler/,
  )
})

test('analyzeFrames surfaces HTTP status from server', async () => {
  installLocalStorage({ yoloServerUrl: 'https://yolo.example.test' })
  global.fetch = async () => ({ ok: false, status: 422, async json() { return {} } })

  const { analyzeFrames } = await loadYoloModule()
  await assert.rejects(
    () => analyzeFrames([{ base64Jpeg: 'abc', timeSeconds: 0, distanceMeters: 0 }], { dim: '150' }, null),
    /YOLO-server svarte 422/,
  )
})
