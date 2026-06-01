import { getSettings, getApiKey } from './storage.js'
import { analyzeFrames as analyzeFramesClaude, generateReport as generateReportClaude } from './anthropic.js'
import { analyzeFrames as analyzeFramesGemini, generateReport as generateReportGemini } from './gemini.js'
import { analyzeFrames as analyzeFramesYolo } from './yolo.js'

function provider() {
  return getSettings().aiProvider || 'claude'
}

export function analyzeFrames(frames, jobInfo, onProgress) {
  const p = provider()
  if (p === 'yolo') return analyzeFramesYolo(frames, jobInfo, onProgress)
  if (p === 'gemini') return analyzeFramesGemini(frames, jobInfo, onProgress)
  return analyzeFramesClaude(frames, jobInfo, onProgress)
}

export function generateReport(job, confirmedObs) {
  const p = provider()
  if (p === 'gemini') return generateReportGemini(job, confirmedObs)
  if (p === 'yolo') {
    // YOLO has no text generation — use Claude if key available, else local summary
    if (getApiKey()) return generateReportClaude(job, confirmedObs)
    return Promise.resolve(_localSummary(job, confirmedObs))
  }
  return generateReportClaude(job, confirmedObs)
}

function _localSummary(job, confirmedObs) {
  if (confirmedObs.length === 0) return 'Ingen avvik registrert.'
  const critical = confirmedObs.filter(o => o.grad >= 4)
  const lines = [`Inspeksjon av ${job.addr || 'ukjent adresse'} utført ${job.dato || ''}.`]
  lines.push(`Totalt ${confirmedObs.length} avvik registrert${critical.length ? `, hvorav ${critical.length} kritiske (grad ≥ 4)` : ''}.`)
  if (critical.length) {
    lines.push(`Kritiske avvik: ${critical.map(o => `${o.kode} ved ${o.avstand}m`).join(', ')}.`)
    lines.push('Anbefalt tiltak: Utbedring av kritiske avvik prioriteres.')
  } else {
    lines.push('Anbefalt tiltak: Rutinemessig oppfølging.')
  }
  return lines.join(' ')
}
