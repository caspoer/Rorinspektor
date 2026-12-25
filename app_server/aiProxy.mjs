// AI-kall til Anthropic og Google. Nøklene finnes bare her på serveren og sendes
// aldri til klienten. server.mjs krever innlogging før handle() kalles.

const BODY_LIMIT = 20 * 1024 * 1024
const MAX_PARTS = 60
const MAX_TEXT_LENGTH = 100_000
const MAX_OUTPUT_TOKENS = 16_000
const UPSTREAM_TIMEOUT_MS = 180_000

export const DEFAULT_ANTHROPIC_MODEL = 'claude-sonnet-5-6'
export const DEFAULT_GEMINI_MODEL = 'gemini-3.6-flash'

class AiProxyError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

function sendJson(res, status, payload, headers) {
  const body = Buffer.from(JSON.stringify(payload))
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'content-length': body.length, 'cache-control': 'no-store', ...headers })
  res.end(body)
}

async function readBody(req) {
  let total = 0
  const chunks = []
  for await (const chunk of req) {
    total += chunk.length
    // Resten leses, men lagres ikke, slik at klienten rekker å få feilmeldingen.
    if (total <= BODY_LIMIT) chunks.push(chunk)
  }
  if (total > BODY_LIMIT) throw new AiProxyError(413, 'Bildene er for store for AI-analyse.')
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')) } catch { throw new AiProxyError(400, 'Ugyldig JSON.') }
}

function imageMediaType(data) {
  if (data.startsWith('/9j/')) return 'image/jpeg'
  if (data.startsWith('iVBORw0KGgo')) return 'image/png'
  if (data.startsWith('UklGR')) return 'image/webp'
  return null
}

function validateParts(parts) {
  if (!Array.isArray(parts) || !parts.length) throw new AiProxyError(400, 'AI-forespørselen mangler innhold.')
  if (parts.length > MAX_PARTS) throw new AiProxyError(400, 'AI-forespørselen har for mange deler.')
  return parts.map(part => {
    if (part?.type === 'text' && typeof part.text === 'string' && part.text.trim() && part.text.length <= MAX_TEXT_LENGTH) {
      return { type: 'text', text: part.text }
    }
    if (part?.type === 'image' && typeof part.data === 'string' && /^[A-Za-z0-9+/]+={0,2}$/.test(part.data)) {
      const mediaType = imageMediaType(part.data)
      if (mediaType) return { type: 'image', mediaType, data: part.data }
    }
    throw new AiProxyError(400, 'AI-forespørselen inneholder en ugyldig tekst- eller bildedel.')
  })
}

function upstreamError(label, keyName, status) {
  if (status === 401 || status === 403) return new AiProxyError(502, `${label} avviste nøkkelen. Kontroller ${keyName} på serveren.`)
  if (status === 404) return new AiProxyError(502, `${label} kjenner ikke modellen som er satt opp på serveren.`)
  if (status === 429) return new AiProxyError(429, `Kvoten eller hastighetsgrensen hos ${label} er nådd. Vent litt, eller bytt AI-motor.`)
  if (status === 529 || status === 503) return new AiProxyError(503, `${label} er overbelastet. Prøv igjen om litt.`)
  return new AiProxyError(502, `${label} svarte med feil ${status}.`)
}

function anthropicProvider({ apiKey, model }) {
  return {
    label: 'Anthropic',
    keyName: 'APP_ANTHROPIC_API_KEY',
    apiKey,
    request: parts => ({
      url: 'https://api.anthropic.com/v1/messages',
      headers: { 'x-api-key': apiKey, 'anthropic-version': '2023-06-01' },
      body: {
        model,
        max_tokens: MAX_OUTPUT_TOKENS,
        messages: [{
          role: 'user',
          content: parts.map(part => part.type === 'text'
            ? { type: 'text', text: part.text }
            : { type: 'image', source: { type: 'base64', media_type: part.mediaType, data: part.data } }),
        }],
      },
    }),
    read: data => ({
      complete: data?.stop_reason === 'end_turn',
      reason: data?.stop_reason,
      text: (data?.content || []).filter(block => block.type === 'text').map(block => block.text).join(''),
    }),
  }
}

function geminiProvider({ apiKey, model }) {
  return {
    label: 'Google Gemini',
    keyName: 'APP_GEMINI_API_KEY',
    apiKey,
    request: parts => ({
      url: `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`,
      // Nøkkelen går i header, ikke i URL-en, så den ikke havner i adresselogger.
      headers: { 'x-goog-api-key': apiKey },
      body: {
        contents: [{
          role: 'user',
          parts: parts.map(part => part.type === 'text'
            ? { text: part.text }
            : { inlineData: { mimeType: part.mediaType, data: part.data } }),
        }],
      },
    }),
    read: data => {
      const candidate = data?.candidates?.[0]
      return {
        complete: candidate?.finishReason === 'STOP',
        reason: candidate?.finishReason || data?.promptFeedback?.blockReason,
        text: (candidate?.content?.parts || []).filter(part => !part.thought).map(part => part.text || '').join(''),
      }
    },
  }
}

export function createAiProxy({
  anthropicApiKey = '',
  geminiApiKey = '',
  anthropicModel = '',
  geminiModel = '',
  fetchImpl = fetch,
} = {}) {
  const providers = {
    claude: anthropicProvider({ apiKey: anthropicApiKey.trim(), model: anthropicModel.trim() || DEFAULT_ANTHROPIC_MODEL }),
    gemini: geminiProvider({ apiKey: geminiApiKey.trim(), model: geminiModel.trim() || DEFAULT_GEMINI_MODEL }),
  }

  async function generate(provider, parts, signal) {
    const { url, headers, body } = provider.request(parts)
    let response
    let data
    try {
      response = await fetchImpl(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json', ...headers },
        body: JSON.stringify(body),
        signal: AbortSignal.any([signal, AbortSignal.timeout(UPSTREAM_TIMEOUT_MS)]),
      })
      data = await response.json().catch(error => {
        if (response.ok) throw error
        return null
      })
    } catch (error) {
      if (error.name === 'TimeoutError') throw new AiProxyError(504, `${provider.label} brukte for lang tid på å svare.`)
      throw new AiProxyError(502, `Fikk ikke gyldig svar fra ${provider.label}.`)
    }
    if (!response.ok) {
      const detail = data?.error?.message
      console.error(`[ai] ${provider.label} svarte ${response.status}: ${String(detail || 'uten detaljer').replaceAll(provider.apiKey, '***').slice(0, 300)}`)
      throw upstreamError(provider.label, provider.keyName, response.status)
    }
    const result = provider.read(data)
    // Et avkuttet eller avvist svar skal aldri se ut som «ingen avvik».
    if (!result.complete || !result.text.trim()) {
      throw new AiProxyError(502, `${provider.label} ga ikke et fullstendig svar (${result.reason || 'ukjent årsak'}).`)
    }
    return result.text
  }

  async function handle(req, res, { pathname, headers = {} }) {
    try {
      if (req.method === 'GET' && pathname === '/api/ai/status') {
        return sendJson(res, 200, { claude: Boolean(providers.claude.apiKey), gemini: Boolean(providers.gemini.apiKey) }, headers)
      }
      const name = pathname.slice('/api/ai/'.length)
      if (req.method !== 'POST' || !Object.hasOwn(providers, name)) throw new AiProxyError(404, 'Endepunktet finnes ikke.')
      const provider = providers[name]
      const parts = validateParts((await readBody(req))?.parts)
      if (!provider.apiKey) throw new AiProxyError(503, `${provider.label} er ikke satt opp. Sett ${provider.keyName} på serveren og start den på nytt.`)

      const abort = new AbortController()
      res.once('close', () => abort.abort())
      return sendJson(res, 200, { text: await generate(provider, parts, abort.signal) }, headers)
    } catch (error) {
      if (res.destroyed) return undefined
      if (!(error instanceof AiProxyError)) throw error
      return sendJson(res, error.status, { error: error.message }, headers)
    }
  }

  return { handle }
}
