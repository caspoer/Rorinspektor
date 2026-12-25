import { OBSERVATIONS, KLOKKE_POSISJONER } from '../constants/observations.js'

const observationsByCode = new Map(OBSERVATIONS.map(obs => [obs.kode, obs]))

// An invalid response is never equivalent to zero observations. Validate the
// whole batch before returning anything; callers must let errors propagate.
export function parseAnalysisBatch(text, batch, { provider, batchNumber, totalBatches }) {
  function fail(reason) {
    // Do not include raw model responses or images in errors shown/logged by the app.
    throw new Error(provider + ' batch ' + batchNumber + '/' + totalBatches + ': ' + reason +
      '. Analysen er ikke fullført. Prøv på nytt eller registrer manuelt.')
  }

  if (typeof text !== 'string' || !text.trim()) fail('AI-svaret mangler tekst')
  const trimmed = text.trim()
  // Accept a single complete Markdown JSON fence, without changing text inside JSON strings.
  const fence = trimmed.match(/^```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```$/i)
  let parsed
  try {
    parsed = JSON.parse(fence ? fence[1] : trimmed)
  } catch {
    fail('AI-svaret er ikke gyldig JSON')
  }
  if (!Array.isArray(parsed)) fail('AI-svaret må være en liste med funn')

  return parsed.map((obs, index) => {
    const invalid = reason => fail('Funn ' + (index + 1) + ': ' + reason)
    if (!obs || typeof obs !== 'object' || Array.isArray(obs)) invalid('ugyldig funn')
    const definition = observationsByCode.get(obs.kode)
    if (!definition) invalid('ukjent observasjonskode')
    if (obs.type !== undefined && obs.type !== definition.id) invalid('observasjonskode og type stemmer ikke overens')
    if (!Number.isInteger(obs.frameIndex) || obs.frameIndex < 0 || obs.frameIndex >= batch.length) {
      invalid('manglende eller ugyldig bildeindeks')
    }
    const frame = batch[obs.frameIndex]
    if (!frame || typeof frame.base64Jpeg !== 'string' || !frame.base64Jpeg ||
        !Number.isFinite(frame.timeSeconds) || !Number.isFinite(frame.distanceMeters)) {
      invalid('bildet mangler sporbar tid, avstand eller bildedata')
    }
    if (!definition.info && (!Number.isInteger(obs.grad) || obs.grad < 1 || obs.grad > 5)) {
      invalid('manglende eller ugyldig skadegrad')
    }
    // Informasjonskoder har ingen skadegrad, i tråd med eksisterende review-logikk.
    const clock = typeof obs.klokke === 'number' && Number.isInteger(obs.klokke) ? String(obs.klokke) : obs.klokke
    if (!KLOKKE_POSISJONER.includes(clock)) invalid('manglende eller ugyldig klokkestilling')
    if (!Number.isFinite(obs.confidence) || obs.confidence < 0 || obs.confidence > 100) {
      invalid('manglende eller ugyldig konfidens')
    }
    if (obs.merknad !== undefined && typeof obs.merknad !== 'string') invalid('ugyldig merknad')

    return {
      id: 'OBS-' + Date.now() + '-' + Math.random().toString(36).slice(2),
      kode: definition.kode,
      type: definition.id,
      navn: definition.navn,
      grad: definition.info ? 0 : obs.grad,
      klokke: clock,
      merknad: obs.merknad ?? '',
      avstand: frame.distanceMeters,
      frameTime: frame.timeSeconds,
      frameBase64: frame.base64Jpeg,
      confidence: obs.confidence,
      status: 'pending',
    }
  })
}
