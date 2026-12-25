import { ApiError } from './api.js'

export async function request(path, options) {
  const response = await fetch(path, { credentials: 'include', ...options })
  const isJson = (response.headers.get('content-type') || '').includes('application/json')
  const payload = isJson ? await response.json() : null
  if (!response.ok) throw new ApiError(payload?.error || `AI-tjenesten svarte med feil ${response.status}.`, response.status)
  if (!payload) throw new ApiError('Får ikke kontakt med appserveren.', response.status)
  return payload
}

export async function generateText(provider, parts) {
  const { text } = await request(`/api/ai/${provider}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ parts }),
  })
  return text
}
