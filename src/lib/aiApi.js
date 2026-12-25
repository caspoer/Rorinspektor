import { useEffect, useState } from 'react'

import { ApiError } from './api.js'
import { getSettings } from './storage.js'

// Klienten kjenner aldri AI-nøklene. Appserveren krever innlogging, legger på
// nøkkelen og sender kallet videre til leverandøren.
async function request(path, options) {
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

export function useAiStatus() {
  const [state, setState] = useState({ status: null, error: '' })
  useEffect(() => {
    let active = true
    request('/api/ai/status')
      .then(status => { if (active) setState({ status, error: '' }) })
      .catch(error => { if (active) setState({ status: null, error: error.message }) })
    return () => { active = false }
  }, [])
  return state
}

// Tom tekst når valgt AI-motor er klar, eller mens statusen hentes.
export function useAiSetupProblem() {
  const { status, error } = useAiStatus()
  const { aiProvider = 'claude', yoloServerUrl, vlmServerUrl } = getSettings()
  if (aiProvider === 'yolo') return yoloServerUrl ? '' : 'YOLO server-URL mangler. Legg den inn under Innstillinger.'
  if (aiProvider === 'vlm') return vlmServerUrl ? '' : 'VLM server-URL mangler. Legg den inn under Innstillinger.'
  if (error) return `Kan ikke sjekke AI-oppsettet: ${error}`
  if (!status || status[aiProvider]) return ''
  return `${aiProvider === 'gemini' ? 'Gemini' : 'Claude'} er ikke satt opp på appserveren. Nøkkelen legges inn på serveren, ikke i appen.`
}
