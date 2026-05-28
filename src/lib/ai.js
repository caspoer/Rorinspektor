// Routes analyzeFrames / generateReport to Claude or Gemini based on settings
import { getSettings } from './storage.js'
import { analyzeFrames as analyzeFramesClaude, generateReport as generateReportClaude } from './anthropic.js'
import { analyzeFrames as analyzeFramesGemini, generateReport as generateReportGemini } from './gemini.js'

function provider() {
  return getSettings().aiProvider || 'claude'
}

export function analyzeFrames(frames, jobInfo, onProgress) {
  return provider() === 'gemini'
    ? analyzeFramesGemini(frames, jobInfo, onProgress)
    : analyzeFramesClaude(frames, jobInfo, onProgress)
}

export function generateReport(job, confirmedObs) {
  return provider() === 'gemini'
    ? generateReportGemini(job, confirmedObs)
    : generateReportClaude(job, confirmedObs)
}
