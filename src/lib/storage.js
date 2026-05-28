const JOBS_KEY = 'ri_jobs'
const DATASET_KEY = 'ri_dataset'
const SETTINGS_KEY = 'ri_settings'

export function getSettings() {
  try {
    return JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}')
  } catch {
    return {}
  }
}

export function saveSettings(settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings))
}

export function getApiKey() {
  const key = getSettings().apiKey || import.meta.env.VITE_ANTHROPIC_API_KEY || ''
  return key.trim()
}

export function getGeminiKey() {
  return (getSettings().geminiApiKey || '').trim()
}

export function getFrameInterval() {
  return parseInt(getSettings().frameInterval) || 3
}

export function getJobs() {
  try {
    return JSON.parse(localStorage.getItem(JOBS_KEY) || '[]')
  } catch {
    return []
  }
}

export function getJob(id) {
  return getJobs().find(j => j.id === id) || null
}

export function saveJob(job) {
  const jobs = getJobs()
  const idx = jobs.findIndex(j => j.id === job.id)
  const toSave = { ...job, videoBlob: undefined }
  if (idx >= 0) {
    jobs[idx] = toSave
  } else {
    jobs.unshift(toSave)
  }
  localStorage.setItem(JOBS_KEY, JSON.stringify(jobs))
}

export function deleteJob(id) {
  const jobs = getJobs().filter(j => j.id !== id)
  localStorage.setItem(JOBS_KEY, JSON.stringify(jobs))
}

export function getDataset() {
  try {
    return JSON.parse(localStorage.getItem(DATASET_KEY) || '[]')
  } catch {
    return []
  }
}

export function saveToDataset(obs) {
  const dataset = getDataset()
  dataset.unshift({ ...obs, id: obs.id || `DS-${Date.now()}-${Math.random().toString(36).slice(2)}` })
  localStorage.setItem(DATASET_KEY, JSON.stringify(dataset))
}

export function deleteFromDataset(id) {
  const dataset = getDataset().filter(o => o.id !== id)
  localStorage.setItem(DATASET_KEY, JSON.stringify(dataset))
}
