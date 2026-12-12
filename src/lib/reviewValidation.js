// Model confidence and proposed severity are not a professional assessment.
export function resolveObservationType(types, finding) {
  if (!finding) return null
  const byType = finding.type ? types.find(type => type.id === finding.type) : null
  const byCode = finding.kode ? types.find(type => type.kode === finding.kode) : null
  if ((finding.type && !byType) || (finding.kode && !byCode) || (byType && byCode && byType !== byCode)) return null
  return byType || byCode || null
}

export function reviewShortcutAllowed(target) {
  if (!target) return true
  if (target.isContentEditable) return false
  return !target.closest?.('input, textarea, select, button, a, [contenteditable]:not([contenteditable="false"])')
}

// Redigeringsfeltene for ett funn. Bare et funn inspektøren allerede har
// bekreftet beholder grad og klokke; ubehandlede funn starter blanke, slik at
// verdier aldri arves fra forrige funn.
export function reviewEditState(finding) {
  const confirmed = finding?.status === 'confirmed'
  return {
    grad: confirmed ? (finding.grad ?? null) : null,
    klokke: confirmed ? (finding.klokke ?? null) : null,
    merknad: finding?.merknad || '',
    avstand: formatDistanceInput(finding?.avstand),
  }
}

// Avstanden fra analysen er bare et estimat (tid × hastighet). Feltet starter
// med estimatet, og inspektøren retter det til meterverdien i kameraoverlegget.
export function formatDistanceInput(value) {
  const n = typeof value === 'string' ? Number(value.replace(',', '.')) : value
  return Number.isFinite(n) ? String(Math.round(n * 100) / 100).replace('.', ',') : ''
}

export function parseReviewedDistance(text) {
  const cleaned = String(text ?? '').trim().replace(/\s*m$/i, '').replace(',', '.')
  if (cleaned === '') throw new Error('Skriv inn avstand i meter (meterverdien i bildet) før du bekrefter.')
  if (!/^\d+(\.\d+)?$/.test(cleaned)) throw new Error('Avstand må være et tall i meter, for eksempel 2,70.')
  const n = Number(cleaned)
  if (!Number.isFinite(n) || n > 10000) throw new Error('Avstanden er urimelig stor. Kontroller meterverdien.')
  return Math.round(n * 100) / 100
}

// Hvor avstanden kommer fra, slik at rapporten kan skille målt fra estimert.
export function reviewedDistance(finding, text) {
  const avstand = parseReviewedDistance(text)
  const estimat = finding?.avstandEstimert ?? finding?.avstand ?? null
  const estimatRundet = typeof estimat === 'number' && Number.isFinite(estimat) ? Math.round(estimat * 100) / 100 : null
  return {
    avstand,
    avstandEstimert: estimatRundet,
    avstandKilde: estimatRundet !== null && avstand === estimatRundet && finding?.avstandKilde !== 'inspector' ? 'estimat' : 'inspector',
  }
}

export function reviewedGrade(observationType, selectedGrade) {
  if (!observationType) throw new Error('Observasjonskoden er ukjent. Funn kan ikke bekreftes uten gyldig klasse.')
  if (observationType?.noGrad) return null
  if (!Number.isInteger(selectedGrade) || selectedGrade < 1 || selectedGrade > 5) {
    throw new Error('Velg selv en skadegrad før du bekrefter observasjonen.')
  }
  return selectedGrade
}
