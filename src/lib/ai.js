import { getSettings, getNormalFrames } from './storage.js'
import { analyzeFrames as analyzeFramesClaude, generateReport as generateReportClaude } from './anthropic.js'
import { analyzeFrames as analyzeFramesGemini, generateReport as generateReportGemini } from './gemini.js'
import { analyzeFrames as analyzeFramesYolo } from './yolo.js'
import { analyzeFrames as analyzeFramesVlm, generateReport as generateReportVlm } from './vlm.js'

function provider() {
  return getSettings().aiProvider || 'claude'
}

export async function analyzeFrames(frames, jobInfo, onProgress) {
  const p = provider()
  const normalFrames = await getNormalFrames(3)
  if (p === 'yolo') return analyzeFramesYolo(frames, jobInfo, onProgress)
  if (p === 'vlm') return analyzeFramesVlm(frames, jobInfo, onProgress)
  if (p === 'gemini') return analyzeFramesGemini(frames, jobInfo, onProgress, normalFrames)
  return analyzeFramesClaude(frames, jobInfo, onProgress, normalFrames)
}

export function generateReport(job, confirmedObs) {
  const p = provider()
  // YOLO has no text generation — fall back to Claude
  if (p === 'vlm') return generateReportVlm(job, confirmedObs)
  if (p === 'gemini') return generateReportGemini(job, confirmedObs)
  return generateReportClaude(job, confirmedObs)
}
