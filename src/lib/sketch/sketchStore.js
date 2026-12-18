// Midlertidig lokal lagring av skisser per oppdrag, til lagring på server er på plass (fase 3).
// Bevisst egen modul: src/lib/storage.js er låst etter CLAUDE.md.

import { SKETCH_FORMAT, validateSketch } from './model.js'

const KEY_PREFIX = `rorinspektor.${SKETCH_FORMAT}.`

export function sketchStorageKey(jobId) {
  return `${KEY_PREFIX}${String(jobId ?? '').trim()}`
}

function storage(store) {
  if (store) return store
  if (typeof localStorage !== 'undefined') return localStorage
  throw new Error('Lokal lagring er ikke tilgjengelig.')
}

/** Returnerer { sketch: objekt | null, error: tekst | null }. Ødelagte data overskrives aldri automatisk. */
export function loadSketch(jobId, store) {
  let raw
  try {
    raw = storage(store).getItem(sketchStorageKey(jobId))
  } catch (error) {
    return { sketch: null, error: `Kunne ikke lese skissen: ${error.message}` }
  }
  if (raw === null || raw === undefined) return { sketch: null, error: null }
  let parsed
  try {
    parsed = JSON.parse(raw)
  } catch {
    return { sketch: null, error: 'Lagret skisse er ødelagt (ugyldig JSON).' }
  }
  const { ok, errors } = validateSketch(parsed)
  if (!ok) return { sketch: null, error: `Lagret skisse er ugyldig: ${errors.slice(0, 3).join(' ')}` }
  return { sketch: parsed, error: null }
}

export function saveSketch(sketch, store) {
  const { ok, errors } = validateSketch(sketch)
  if (!ok) throw new Error(`Skissen ble ikke lagret: ${errors.slice(0, 3).join(' ')}`)
  if (!sketch.jobId) throw new Error('Skissen ble ikke lagret: jobId mangler.')
  try {
    storage(store).setItem(sketchStorageKey(sketch.jobId), JSON.stringify(sketch))
  } catch (error) {
    if (error?.name === 'QuotaExceededError') throw new Error('Skissen ble ikke lagret: lagringsplassen på enheten er full.', { cause: error })
    throw new Error(`Skissen ble ikke lagret: ${error.message}`, { cause: error })
  }
}

export function deleteSketch(jobId, store) {
  storage(store).removeItem(sketchStorageKey(jobId))
}
