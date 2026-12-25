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

// ── Synk med server ──────────────────────────────────────────────────────────
// Lokal kopi er alltid førstekilde i felt (fungerer uten nett). Serveren får siste versjon
// når det er nett. Ved innlasting vinner den nyeste av lokal og server (updatedAt), slik at
// en skisse laget på telefon dukker opp på nettbrettet. Samtidig redigering av samme skisse
// på to enheter er ikke støttet: siste lagring vinner.

// Serverlagring krever appApi.getSketch/saveSketch, som legges inn av Codex (se
// .codex_review/FORSLAG_TIL_CODEX_skissemodul_20261218.md). Til da er skissen bare lokal.
export function serverSketchSupported(api) {
  return typeof api?.getSketch === 'function' && typeof api?.saveSketch === 'function'
}

/** Henter serverens skisse. Returnerer sketch_v1-objekt eller null. Kaster ved nett-/tilgangsfeil. */
export async function fetchServerSketch(jobId, api) {
  if (!serverSketchSupported(api)) return null
  const payload = await api.getSketch(jobId)
  const data = payload?.sketch?.data
  if (!data) return null
  const { ok } = validateSketch(data)
  return ok ? data : null
}

/** Sender skissen til serveren. Returnerer null når serverlagring ikke finnes ennå. */
export async function pushServerSketch(sketch, api) {
  if (!serverSketchSupported(api)) return null
  const payload = await api.saveSketch(sketch.jobId, sketch)
  return payload?.sketch || null
}

export function newestSketch(local, remote) {
  if (!local) return remote || null
  if (!remote) return local
  return String(remote.updatedAt || '') > String(local.updatedAt || '') ? remote : local
}
