export class ApiError extends Error {
  constructor(message, status, details) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.details = details
  }
}

async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const options = { method, credentials: 'include', headers: { ...headers } }
  if (body !== undefined) {
    options.headers['content-type'] = 'application/json'
    options.body = JSON.stringify(body)
  }
  const response = await fetch(path, options)
  const contentType = response.headers.get('content-type') || ''
  const payload = contentType.includes('application/json') ? await response.json() : null
  if (!response.ok) {
    throw new ApiError(payload?.error || `API-feil (${response.status})`, response.status, payload?.details)
  }
  return payload
}

async function upload(path, blob, contentType) {
  const response = await fetch(path, {
    method: 'POST', credentials: 'include', body: blob,
    headers: { 'content-type': contentType || blob.type || 'application/octet-stream' },
  })
  const payload = await response.json()
  if (!response.ok) throw new ApiError(payload?.error || `Opplastingsfeil (${response.status})`, response.status, payload?.details)
  return payload
}

export const appApi = {
  health: () => request('/api/health'),
  me: () => request('/api/auth/me'),
  bootstrap: (values) => request('/api/auth/bootstrap', { method: 'POST', body: values }),
  login: (values) => request('/api/auth/login', { method: 'POST', body: values }),
  logout: () => request('/api/auth/logout', { method: 'POST', body: {} }),
  listJobs: () => request('/api/jobs'),
  getJob: (jobId) => request(`/api/jobs/${encodeURIComponent(jobId)}`),
  syncJob: (job) => request(`/api/jobs/${encodeURIComponent(job.id)}/sync`, { method: 'POST', body: { job, replaceChildren: true } }),
  saveReviewObservations: (jobId, segmentId, observations) => request(
    `/api/jobs/${encodeURIComponent(jobId)}/segments/${encodeURIComponent(segmentId)}/review-observations`,
    { method: 'POST', body: { observations } },
  ),
  deleteJob: (jobId) => request(`/api/jobs/${encodeURIComponent(jobId)}`, { method: 'DELETE' }),
  getSketch: (jobId) => request(`/api/jobs/${encodeURIComponent(jobId)}/sketch`),
  saveSketch: (jobId, sketch) => request(`/api/jobs/${encodeURIComponent(jobId)}/sketch`, { method: 'PUT', body: { sketch } }),
  createReport: (jobId, values) => request(`/api/jobs/${encodeURIComponent(jobId)}/reports`, { method: 'POST', body: values }),
  attachReportArtifact: (reportId, fileId, kind) => request(`/api/reports/${encodeURIComponent(reportId)}/artifacts`, { method: 'POST', body: { fileId, kind } }),
  approveReport: (reportId, checklist, checklistVersion) => request(`/api/reports/${encodeURIComponent(reportId)}/approve`, {
    method: 'POST', body: { confirmed: true, checklist, checklistVersion },
  }),
  listDatasets: () => request('/api/datasets'),
  createDataset: (values) => request('/api/datasets', { method: 'POST', body: values }),
  listDatasetItems: (datasetId) => request(`/api/datasets/${encodeURIComponent(datasetId)}/items`),
  saveDatasetItem: (datasetId, values) => request(`/api/datasets/${encodeURIComponent(datasetId)}/items`, { method: 'POST', body: values }),
  freezeDataset: (datasetId) => request(`/api/datasets/${encodeURIComponent(datasetId)}/freeze`, { method: 'POST', body: { confirmed: true } }),
  deleteDatasetItem: (itemId) => request(`/api/dataset-items/${encodeURIComponent(itemId)}`, { method: 'DELETE' }),
  listModels: (datasetId) => request(`/api/datasets/${encodeURIComponent(datasetId)}/models`),
  registerModel: (datasetId, values) => request(`/api/datasets/${encodeURIComponent(datasetId)}/models`, { method: 'POST', body: values }),
  getActiveModel: () => request('/api/models/active'),
  activateModel: (modelId, review) => request(`/api/models/${encodeURIComponent(modelId)}/activate`, { method: 'POST', body: { review } }),
  listReviewQueues: () => request('/api/review-queues'),
  createReviewQueue: (values) => request('/api/review-queues', { method: 'POST', body: values }),
  listReviewQueueItems: (queueId, decision = '') => request(`/api/review-queues/${encodeURIComponent(queueId)}/items${decision ? `?decision=${encodeURIComponent(decision)}` : ''}`),
  importReviewQueueItem: (queueId, values) => request(`/api/review-queues/${encodeURIComponent(queueId)}/items`, { method: 'POST', body: values }),
  cutoverReviewQueue: (queueId, values) => request(`/api/review-queues/${encodeURIComponent(queueId)}/cutover`, { method: 'POST', body: { ...values, confirmed: true } }),
  updateReviewQueueItem: (itemId, values) => request(`/api/review-queue-items/${encodeURIComponent(itemId)}`, { method: 'PATCH', body: values }),
  promoteReviewQueueItem: (itemId, datasetVersionId) => request(`/api/review-queue-items/${encodeURIComponent(itemId)}/promote`, { method: 'POST', body: { datasetVersionId } }),
  exportReviewQueue: (queueId) => request(`/api/review-queues/${encodeURIComponent(queueId)}/export`),
  uploadFile: ({ blob, filename, kind, jobId, segmentId, observationId }) => {
    const params = new URLSearchParams({ filename, kind })
    if (jobId) params.set('jobId', jobId)
    if (segmentId) params.set('segmentId', segmentId)
    if (observationId) params.set('observationId', observationId)
    return upload(`/api/uploads?${params}`, blob, blob.type)
  },
}
