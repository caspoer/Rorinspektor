// Faktabasert rapportutkast fra dette segmentets bekreftede observasjoner.
// Manglende felt er ukjente, ikke forslag modellen skal gjette.
const hasText = value => typeof value === 'string' && value.trim() !== ''
const finite = value => typeof value === 'number' && Number.isFinite(value)
const numberText = value => value.toLocaleString('nb-NO', { maximumFractionDigits: 2 })

export function buildSegmentDraft(segment = {}) {
  const patch = {}
  const findings = (Array.isArray(segment.obs) ? segment.obs : [])
    .filter(o => o?.status === 'confirmed')
  const fill = (key, value) => {
    if (!hasText(segment[key]) && hasText(value)) patch[key] = value
  }
  if (hasText(segment.fraKum) && hasText(segment.tilKum)) {
    fill('navn', `${segment.fraKum.trim()} – ${segment.tilKum.trim()}`)
  }
  if (findings.some(o => finite(o.frameTime) && o.frameTime >= 0)) {
    fill('lagringsmedium', 'Digital video')
  }

  if (findings.length && !hasText(segment.generellKommentar)) {
    const context = [
      Number(segment.dim) > 0 ? `oppgitt dimensjon Ø${Number(segment.dim)} mm` : '',
      hasText(segment.material) ? `oppgitt materiale ${segment.material.trim()}` : '',
      finite(segment.lengde) && segment.lengde > 0 ? `oppgitt lengde ${numberText(segment.lengde)} m` : '',
    ].filter(Boolean)
    const intro = context.length ? `Rørstrekket har ${context.join(', ')}.` : 'Rørstrekket er gjennomgått.'
    const descriptions = findings.map(o => {
      const name = [o.navn, o.kode && `(${o.kode})`].filter(Boolean).join(' ') || 'Observasjon'
      const details = [
        finite(o.avstand) ? `registrert posisjon ${numberText(o.avstand)} m` : 'posisjon ikke oppgitt',
        finite(o.grad) && o.grad >= 1 && o.grad <= 5 ? `intern grad ${o.grad}` : '',
        hasText(o.klokke) ? `kl. ${o.klokke.trim()}` : '',
      ].filter(Boolean).join(', ')
      return `• ${name}: ${details}.${hasText(o.merknad) ? ' Merknad: ' + o.merknad.trim() : ''}`
    })
    patch.generellKommentar = [
      intro,
      `Operatøren har bekreftet ${findings.length} ${findings.length === 1 ? 'observasjon' : 'observasjoner'}:`,
      ...descriptions,
      'Kontroller posisjonene mot kameraoverlegget og vurder omfang og eventuelt behov for utbedring. Utkastet sier ikke noe om tilstanden i områder som ikke er vurdert.',
    ].join('\n')
  }

  const combined = { ...segment, ...patch }
  const fields = [
    ['navn', 'Navn'], ['fraKum', 'Fra'], ['tilKum', 'Til'], ['dim', 'Dimensjon'],
    ['material', 'Materiale'], ['avrenning', 'Avrenning'], ['rorBruk', 'Rørbruk'],
    ['forarbeid', 'Forarbeid'], ['retning', 'Retning'], ['ledId', 'Lednings-ID'],
    ['kameratype', 'Kameratype'], ['inspeksjonsmetode', 'Inspeksjonsmetode'],
    ['inspeksjonsformal', 'Inspeksjonsformål'], ['lengdeReferanse', 'Lengdereferanse'],
    ['rorform', 'Rørform'], ['overflateforhold', 'Overflateforhold'],
    ['lagringsmedium', 'Lagringsmedium'], ['lagringsreferanse', 'Filmreferanse'],
    ['generellKommentar', 'Segmentkommentar'],
    ['lengde', 'Strekningslengde'], ['hastighet', 'Kamerahastighet'],
  ]
  const missing = fields.filter(([key]) => {
    if (['dim', 'lengde', 'hastighet'].includes(key)) {
      return !Number.isFinite(Number(combined[key])) || Number(combined[key]) <= 0
    }
    return !hasText(combined[key])
  }).map(([, label]) => label)
  return { patch, missing, confirmedCount: findings.length }
}
