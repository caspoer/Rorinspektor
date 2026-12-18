export const requiresPositionReview = finding =>
  finding?.distanceSource === 'dvr_ocr' || finding?.distanceSource === 'manual_required'

export function parseReviewedDistance(input) {
  const text = String(input ?? '').trim()
  if (!/^\+?\d+(?:[.,]\d{1,2})?$/.test(text)) return null
  const value = Number(text.replace(',', '.'))
  return Number.isFinite(value) && value >= 0 ? value : null
}

export function assertPositionReview(findings) {
  for (const finding of findings) {
    if (requiresPositionReview(finding) && (
      finding.positionChecked !== true || typeof finding.avstand !== 'number' ||
      !Number.isFinite(finding.avstand) || finding.avstand < 0
    )) {
      throw new Error('Kontroller og bekreft lengdeposisjonen før observasjonen kan lagres.')
    }
  }
}
