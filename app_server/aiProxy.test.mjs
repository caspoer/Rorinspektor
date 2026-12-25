import assert from 'node:assert/strict'
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

import { DEFAULT_ANTHROPIC_MODEL, DEFAULT_GEMINI_MODEL } from './aiProxy.mjs'
import { createFirstAdmin } from './create-admin.mjs'
import { createAppServer } from './server.mjs'

const ORIGIN = 'http://localhost:5173'
const ANTHROPIC_KEY = 'test-anthropic-nokkel'
const GEMINI_KEY = 'test-gemini-nokkel'
const IMAGE = '/9j/4AAQSkZJRg=='
const PARTS = [{ type: 'image', data: IMAGE }, { type: 'text', text: 'Finn avvik' }]

const upstream = (payload, status = 200) => new Response(JSON.stringify(payload), { status })

async function startServer(t, ai = {}) {
  const root = await mkdtemp(join(tmpdir(), 'rorinspektor-ai-'))
  const calls = []
  let reply = () => upstream({ stop_reason: 'end_turn', content: [{ type: 'text', text: '[]' }] })
  const app = createAppServer({
    dbPath: join(root, 'test.sqlite'),
    storageDir: join(root, 'uploads'),
    allowedOrigins: [ORIGIN],
    ai: {
      anthropicApiKey: ANTHROPIC_KEY,
      geminiApiKey: GEMINI_KEY,
      fetchImpl: async (url, options) => {
        calls.push({ url, headers: options.headers, body: JSON.parse(options.body) })
        return reply()
      },
      ...ai,
    },
  })
  await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve))
  t.after(async () => {
    await app.close()
    await rm(root, { recursive: true, force: true })
  })
  const baseUrl = `http://127.0.0.1:${app.server.address().port}`
  const credentials = { email: 'admin@example.no', password: 'SikkerTest123!' }
  await createFirstAdmin({ dbPath: join(root, 'test.sqlite'), fullName: 'Test', ...credentials })
  const login = await fetch(`${baseUrl}/api/auth/login`, {
    method: 'POST', headers: { origin: ORIGIN, 'content-type': 'application/json' }, body: JSON.stringify(credentials),
  })
  const cookie = login.headers.get('set-cookie').split(';', 1)[0]
  const call = async (path, { body, headers = { cookie, origin: ORIGIN } } = {}) => {
    const response = await fetch(`${baseUrl}${path}`, body === undefined
      ? { headers }
      : { method: 'POST', headers: { ...headers, 'content-type': 'application/json' }, body: JSON.stringify(body) })
    const text = await response.text()
    return { status: response.status, text, payload: JSON.parse(text) }
  }
  return { call, calls, cookie, setReply: next => { reply = next } }
}

test('AI-ruten krever innlogging og godkjent origin', async t => {
  const { call, calls, cookie } = await startServer(t)
  assert.equal((await call('/api/ai/status', { headers: {} })).status, 401)
  assert.equal((await call('/api/ai/claude', { headers: { origin: ORIGIN }, body: { parts: PARTS } })).status, 401)
  assert.equal((await call('/api/ai/claude', { headers: { cookie, origin: 'https://ond.example' }, body: { parts: PARTS } })).status, 403)
  assert.equal(calls.length, 0)
})

test('Claude-kall får nøkkel og modell på serveren', async t => {
  const { call, calls } = await startServer(t)
  const result = await call('/api/ai/claude', { body: { parts: PARTS, model: 'noe-annet' } })
  assert.equal(result.status, 200)
  assert.deepEqual(result.payload, { text: '[]' })
  assert.equal(calls[0].url, 'https://api.anthropic.com/v1/messages')
  assert.equal(calls[0].headers['x-api-key'], ANTHROPIC_KEY)
  assert.equal(calls[0].body.model, DEFAULT_ANTHROPIC_MODEL)
  assert.deepEqual(calls[0].body.messages[0].content, [
    { type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data: IMAGE } },
    { type: 'text', text: 'Finn avvik' },
  ])
})

test('Gemini-kall sender nøkkelen i header og ikke i URL-en', async t => {
  const { call, calls, setReply } = await startServer(t)
  setReply(() => upstream({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: 'tanke', thought: true }, { text: 'svar' }] } }] }))
  const result = await call('/api/ai/gemini', { body: { parts: PARTS } })
  assert.deepEqual(result.payload, { text: 'svar' })
  assert.ok(calls[0].url.endsWith(`/models/${DEFAULT_GEMINI_MODEL}:generateContent`))
  assert.ok(!calls[0].url.includes(GEMINI_KEY))
  assert.equal(calls[0].headers['x-goog-api-key'], GEMINI_KEY)
  assert.deepEqual(calls[0].body.contents[0].parts[0], { inlineData: { mimeType: 'image/jpeg', data: IMAGE } })
})

test('status viser bare om nøklene er satt, og manglende nøkkel gir tydelig feil', async t => {
  const { call, calls } = await startServer(t, { geminiApiKey: '' })
  const status = await call('/api/ai/status')
  assert.deepEqual(status.payload, { claude: true, gemini: false })
  const result = await call('/api/ai/gemini', { body: { parts: PARTS } })
  assert.equal(result.status, 503)
  assert.match(result.payload.error, /APP_GEMINI_API_KEY/)
  assert.equal(calls.length, 0)
})

test('feil fra leverandøren oversettes uten å lekke nøkkelen', async t => {
  const { call, setReply } = await startServer(t)
  const logged = t.mock.method(console, 'error', () => {})
  for (const [upstreamStatus, expected] of [[401, 502], [404, 502], [429, 429], [529, 503], [500, 502]]) {
    setReply(() => upstream({ error: { message: `feil med ${ANTHROPIC_KEY}` } }, upstreamStatus))
    const result = await call('/api/ai/claude', { body: { parts: PARTS } })
    assert.equal(result.status, expected)
    assert.ok(!result.text.includes(ANTHROPIC_KEY))
  }
  assert.ok(!JSON.stringify(logged.mock.calls.map(entry => entry.arguments)).includes(ANTHROPIC_KEY))
})

test('avkuttet eller avvist svar blir en feil, ikke «ingen avvik»', async t => {
  const { call, setReply } = await startServer(t)
  for (const stopReason of ['max_tokens', 'refusal']) {
    setReply(() => upstream({ stop_reason: stopReason, content: [{ type: 'text', text: '[' }] }))
    assert.equal((await call('/api/ai/claude', { body: { parts: PARTS } })).status, 502)
  }
  setReply(() => upstream({ promptFeedback: { blockReason: 'SAFETY' } }))
  assert.equal((await call('/api/ai/gemini', { body: { parts: PARTS } })).status, 502)
})

test('ugyldig innhold, for stort innhold og ukjent leverandør avvises før noe sendes videre', async t => {
  const { call, calls } = await startServer(t)
  for (const parts of [undefined, [], [{ type: 'text', text: '' }], [{ type: 'image', data: 'R0lGODlh' }], [{ type: 'fil' }]]) {
    assert.equal((await call('/api/ai/claude', { body: { parts } })).status, 400)
  }
  assert.equal((await call('/api/ai/claude', { body: { parts: [{ type: 'image', data: 'A'.repeat(21 * 1024 * 1024) }] } })).status, 413)
  assert.equal((await call('/api/ai/constructor', { body: { parts: PARTS } })).status, 404)
  assert.equal(calls.length, 0)
})

test('klientkoden inneholder ingen AI-nøkkel eller direkte AI-kall', async () => {
  const src = new URL('../src/', import.meta.url)
  const files = (await readdir(src, { recursive: true })).filter(name => /\.jsx?$/.test(name))
  assert.ok(files.length > 20)
  for (const name of files) {
    const code = await readFile(new URL(name.replaceAll('\\', '/'), src), 'utf8')
    assert.doesNotMatch(code, /VITE_\w*KEY|api\.anthropic\.com|generativelanguage\.googleapis\.com|x-api-key/i, name)
  }
})
