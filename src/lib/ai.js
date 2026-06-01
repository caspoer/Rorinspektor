import { getSettings } from './storage.js'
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
  // YOLO has no text generation — fall back to Claude
  if (p === 'gemini') return generateReportGemini(job, confirmedObs)
  return generateReportClaude(job, confirmedObs)
}
