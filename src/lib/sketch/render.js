// Ren SVG-rendering av en skisse. Brukes til PNG-eksport for PDF og kan testes i Node.

import { sketchBounds } from './model.js'

export const SKETCH_STYLE = Object.freeze({
  background: '#FFFFFF',
  ink: '#111827',
  pipe: '#1F2937',
  connection: '#0EA5E9',
  bend: '#0D9488',
  arrow: '#DC2626',
  measure: '#6B7280',
  house: '#374151',
  draft: '#F59E0B',
  fontFamily: 'Helvetica, Arial, sans-serif',
})

const STROKE = { ror: 0.35, stikk: 0.25, pil: 0.2, maal: 0.1, frihand: 0.15 }
const COLOR = { ror: 'pipe', stikk: 'connection', pil: 'arrow', maal: 'measure', frihand: 'ink' }
const KUM_RADIUS = 0.8
const HOUSE_SIZE = 4
const FONT_SIZE = 0.9

function escapeXml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

function n(value) {
  return Number(value.toFixed(3))
}

function pointsAttr(points) {
  return points.map(point => `${n(point.x)},${n(point.y)}`).join(' ')
}

function label(x, y, content, color, anchor = 'start') {
  if (!content) return ''
  return `<text x="${n(x)}" y="${n(y)}" font-size="${FONT_SIZE}" fill="${color}" text-anchor="${anchor}">${escapeXml(content)}</text>`
}

// Punktet halvveis langs polylinjen (etter lengde), ikke midterste toppunkt.
function midpoint(points) {
  const lengths = []
  let total = 0
  for (let i = 1; i < points.length; i += 1) {
    const length = Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y)
    lengths.push(length)
    total += length
  }
  let remaining = total / 2
  for (let i = 1; i < points.length; i += 1) {
    const length = lengths[i - 1]
    if (remaining <= length && length > 0) {
      const t = remaining / length
      const dx = (points[i].x - points[i - 1].x) / length
      const dy = (points[i].y - points[i - 1].y) / length
      return { x: points[i - 1].x + dx * length * t, y: points[i - 1].y + dy * length * t, dx, dy }
    }
    remaining -= length
  }
  return { x: points[0].x, y: points[0].y, dx: 1, dy: 0 }
}

function renderElement(element, style, { showDraft }) {
  const draftDash = showDraft && element.auto === true ? ' stroke-dasharray="0.8 0.5"' : ''
  switch (element.type) {
    case 'ror':
    case 'stikk':
    case 'pil':
    case 'maal':
    case 'frihand': {
      const color = style[COLOR[element.type]]
      const marker = element.type === 'pil' ? ' marker-end="url(#sketch-arrow)"'
        : element.type === 'maal' ? ' marker-start="url(#sketch-tick)" marker-end="url(#sketch-tick)"' : ''
      const line = `<polyline points="${pointsAttr(element.points)}" fill="none" stroke="${color}" stroke-width="${STROKE[element.type]}" stroke-linecap="round" stroke-linejoin="round"${draftDash}${marker}/>`
      if (element.type === 'frihand') return line
      if (element.type === 'stikk') {
        const end = element.points[element.points.length - 1]
        return line + label(end.x + 0.4, end.y - 0.4, element.label, color)
      }
      // Rør- og målelabel sentrert på høyre side av linjen (høyre normal i SVG-koordinater).
      const at = midpoint(element.points)
      return line + label(at.x - at.dy * 1.8, at.y + at.dx * 1.8 + FONT_SIZE / 3, element.label, color, 'middle')
    }
    case 'kum':
      return `<circle cx="${n(element.x)}" cy="${n(element.y)}" r="${KUM_RADIUS}" fill="${style.background}" stroke="${style.ink}" stroke-width="0.2"${draftDash}/>`
        + label(element.x, element.y - KUM_RADIUS - 0.4, element.label, style.ink, 'middle')
    case 'bend':
      return `<rect x="${n(element.x - 0.5)}" y="${n(element.y - 0.5)}" width="1" height="1" transform="rotate(45 ${n(element.x)} ${n(element.y)})" fill="${style.bend}"${draftDash}/>`
        + label(element.x + 0.9, element.y - 0.9, element.label, style.bend)
    case 'hus':
      return `<rect x="${n(element.x - HOUSE_SIZE / 2)}" y="${n(element.y - HOUSE_SIZE / 2)}" width="${HOUSE_SIZE}" height="${HOUSE_SIZE}" fill="none" stroke="${style.house}" stroke-width="0.2"${draftDash}/>`
        + label(element.x, element.y + 0.3, element.label, style.house, 'middle')
    case 'tekst':
      return label(element.x, element.y, element.label, style.ink)
    default:
      return ''
  }
}

/**
 * Bygger et selvstendig SVG-dokument. viewBox følger skissens grenser med marg,
 * width/height i piksler settes av kalleren (standard 1600 px bred).
 */
export function sketchToSvgString(sketch, { widthPx = 1600, marginM = 8, style = SKETCH_STYLE, showDraft = true, title = '' } = {}) {
  const bounds = sketchBounds(sketch) || { minX: 0, minY: 0, width: 20, height: 10 }
  const viewWidth = Math.max(bounds.width, 10) + marginM * 2
  const viewHeight = Math.max(bounds.height, 5) + marginM * 2
  const minX = bounds.minX - marginM - (Math.max(bounds.width, 10) - bounds.width) / 2
  const minY = bounds.minY - marginM - (Math.max(bounds.height, 5) - bounds.height) / 2
  const heightPx = Math.round(widthPx * viewHeight / viewWidth)
  const body = (sketch?.elements || []).map(element => renderElement(element, style, { showDraft })).join('')
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${widthPx}" height="${heightPx}" viewBox="${n(minX)} ${n(minY)} ${n(viewWidth)} ${n(viewHeight)}" font-family="${style.fontFamily}">`,
    title ? `<title>${escapeXml(title)}</title>` : '',
    '<defs>',
    `<marker id="sketch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${style.arrow}"/></marker>`,
    `<marker id="sketch-tick" viewBox="0 0 2 10" refX="1" refY="5" markerWidth="2" markerHeight="8" orient="auto"><path d="M1,0 L1,10" stroke="${style.measure}" stroke-width="1"/></marker>`,
    '</defs>',
    `<rect x="${n(minX)}" y="${n(minY)}" width="${n(viewWidth)}" height="${n(viewHeight)}" fill="${style.background}"/>`,
    body,
    '</svg>',
  ].join('')
}
