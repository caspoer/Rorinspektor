import { useEffect, useState } from 'react'

import { request } from './aiRequest.js'
import { getSettings } from './storage.js'

// Klienten kjenner aldri AI-nøklene. Appserveren krever innlogging, legger på
// nøkkelen og sender kallet videre til leverandøren.
export { generateText } from './aiRequest.js'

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
