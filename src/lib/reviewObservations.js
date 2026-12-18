import { assertPositionReview } from './livePosition.js'

function draftToken() {
  // randomUUID requires a secure context, but getRandomValues also works on local HTTP.
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}

export function identifyReviewFindings(findings, token = draftToken()) {
  return findings.map((finding, index) => ({ ...finding, id: `OBS-REVIEW-${token}-${index}` }))
}

export function readReviewFindings(findings, scope) {
  return findings.map((finding, index) => ({
    ...finding,
    id: typeof finding.id === 'string' && finding.id.startsWith('OBS-REVIEW-')
      ? finding.id
      : `OBS-REVIEW-LEGACY:${encodeURIComponent(scope)}:${index}:${encodeURIComponent(finding.id ?? '')}`,
  }))
}

export function reviewTarget(job, segmentId) {
  if (!job) return null
  if (!Array.isArray(job.segmenter)) return segmentId ? null : job
  if (!segmentId) return job.segmenter.length === 1 ? job.segmenter[0] : null
  return job.segmenter.find(segment => segment.id === segmentId) || null
}

export function saveConfirmedReview({ getJob, saveJob, jobId, segmentId, confirmed }) {
  if (confirmed.length === 0) return
  assertPositionReview(confirmed)

  // Read again at save time; the page's snapshot may predate a local edit.
  const latestJob = getJob(jobId)
  const target = reviewTarget(latestJob, segmentId)
  if (!target) throw new Error('Fant ikke riktig rørstrekk. Ingen observasjoner ble endret.')

  const obs = [...(target.obs || [])]
  const indexById = new Map(obs.map((observation, index) => [observation.id, index]))
  for (const finding of confirmed) {
    if (indexById.has(finding.id)) {
      const index = indexById.get(finding.id)
      obs[index] = { ...obs[index], ...finding }
    } else {
      indexById.set(finding.id, obs.length)
      obs.push(finding)
    }
  }

  if (target === latestJob) {
    return saveJob({ ...latestJob, obs }, { segmentId: null, confirmed })
  } else {
    return saveJob({
      ...latestJob,
      segmenter: latestJob.segmenter.map(segment => segment.id === target.id ? { ...segment, obs } : segment),
    }, { segmentId: target.id, confirmed })
  }
}
