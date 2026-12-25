// Ren SVG-rendering av en skisse. Brukes både av editoren (samme tegning på skjerm)
// og til PNG-eksport for PDF, og kan testes i Node.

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
  fontFamily: 'Helvetica, Arial, sans-serif',
})

export const FONT_SIZE = 0.9
export const KUM_RADIUS = 0.8
export const HOUSE_SIZE = 4

const STROKE = { ror: 0.35, stikk: 0.25, pil: 0.2, maal: 0.1, frihand: 0.15 }
const COLOR = { ror: 'pipe', stikk: 'connection', pil: 'arrow', maal: 'measure', frihand: 'ink' }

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

// Punktet halvveis langs polylinjen (etter lengde), med retning, ikke midterste toppunkt.
export function midpoint(points) {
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

function colorKey(element) {
  switch (element.type) {
    case 'kum':
    case 'tekst':
      return 'ink'
    case 'bend':
      return 'bend'
    case 'hus':
      return 'house'
    default:
      return COLOR[element.type]
  }
}

/**
 * Standardplassering av et elements label pluss operatørens forskyvning (labelDx/labelDy).
 * Returnerer null når elementet ikke har label.
 */
export function labelPlacement(element, style = SKETCH_STYLE) {
  if (!element?.label) return null
  const color = style[colorKey(element)]
  let base
  switch (element.type) {
    case 'stikk': {
      const end = element.points[element.points.length - 1]
      base = { x: end.x + 0.4, y: end.y - 0.4, anchor: 'start' }
      break
    }
    case 'ror':
    case 'pil':
    case 'maal': {
      // Sentrert på høyre side av linjen (høyre normal i SVG-koordinater).
      const at = midpoint(element.points)
      base = { x: at.x - at.dy * 1.8, y: at.y + at.dx * 1.8 + FONT_SIZE / 3, anchor: 'middle' }
      break
    }
    case 'kum':
      base = { x: element.x, y: element.y - KUM_RADIUS - 0.4, anchor: 'middle' }
      break
    case 'bend':
      base = { x: element.x + 0.9, y: element.y - 0.9, anchor: 'start' }
      break
    case 'hus':
      base = { x: element.x, y: element.y + 0.3, anchor: 'middle' }
      break
    case 'tekst':
      base = { x: element.x, y: element.y, anchor: 'start' }
      break
    default:
      return null
  }
  const dx = Number.isFinite(element.labelDx) ? element.labelDx : 0
  const dy = Number.isFinite(element.labelDy) ? element.labelDy : 0
  return { x: base.x + dx, y: base.y + dy, anchor: base.anchor, color, text: element.label }
}

// Omtrentlig ramme for label, brukt til treff ved berøring. Helvetica-snitt ≈ 0,55 em per tegn.
export function labelBox(element, style = SKETCH_STYLE) {
  const placement = labelPlacement(element, style)
  if (!placement) return null
  const width = Math.max(1, placement.text.length * FONT_SIZE * 0.55)
  const left = placement.anchor === 'middle' ? placement.x - width / 2 : placement.anchor === 'end' ? placement.x - width : placement.x
  return { x: left, y: placement.y - FONT_SIZE, width, height: FONT_SIZE * 1.3 }
}

function renderLabel(element, style) {
  const placement = labelPlacement(element, style)
  if (!placement) return ''
  return `<text x="${n(placement.x)}" y="${n(placement.y)}" font-size="${FONT_SIZE}" fill="${placement.color}" text-anchor="${placement.anchor}">${escapeXml(placement.text)}</text>`
}

function renderShape(element, style, { showDraft }) {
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
      return `<polyline points="${pointsAttr(element.points)}" fill="none" stroke="${color}" stroke-width="${STROKE[element.type]}" stroke-linecap="round" stroke-linejoin="round"${draftDash}${marker}/>`
    }
    case 'kum':
      return `<circle cx="${n(element.x)}" cy="${n(element.y)}" r="${KUM_RADIUS}" fill="${style.background}" stroke="${style.ink}" stroke-width="0.2"${draftDash}/>`
    case 'bend':
      return `<rect x="${n(element.x - 0.5)}" y="${n(element.y - 0.5)}" width="1" height="1" transform="rotate(45 ${n(element.x)} ${n(element.y)})" fill="${style.bend}"${draftDash}/>`
    case 'hus':
      return `<rect x="${n(element.x - HOUSE_SIZE / 2)}" y="${n(element.y - HOUSE_SIZE / 2)}" width="${HOUSE_SIZE}" height="${HOUSE_SIZE}" fill="none" stroke="${style.house}" stroke-width="0.2"${draftDash}/>`
    default:
      return ''
  }
}

export function renderDefs(style = SKETCH_STYLE) {
  return [
    '<defs>',
    `<marker id="sketch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${style.arrow}"/></marker>`,
    `<marker id="sketch-tick" viewBox="0 0 2 10" refX="1" refY="5" markerWidth="2" markerHeight="8" orient="auto"><path d="M1,0 L1,10" stroke="${style.measure}" stroke-width="1"/></marker>`,
    '</defs>',
  ].join('')
}

/** SVG-innhold for alle elementer (former først, labels øverst). All tekst er escapet. */
export function renderSketchBody(sketch, { style = SKETCH_STYLE, showDraft = true } = {}) {
  const elements = sketch?.elements || []
  return elements.map(element => renderShape(element, style, { showDraft })).join('')
    + elements.map(element => renderLabel(element, style)).join('')
}

export function sketchViewBox(sketch, marginM = 8) {
  const bounds = sketchBounds(sketch) || { minX: 0, minY: 0, width: 20, height: 10 }
  const width = Math.max(bounds.width, 10)
  const height = Math.max(bounds.height, 5)
  return {
    x: bounds.minX - marginM - (width - bounds.width) / 2,
    y: bounds.minY - marginM - (height - bounds.height) / 2,
    width: width + marginM * 2,
    height: height + marginM * 2,
  }
}

/**
 * Bygger et selvstendig SVG-dokument. viewBox følger skissens grenser med marg,
 * width/height i piksler settes av kalleren (standard 1600 px bred).
 */
export function sketchToSvgString(sketch, { widthPx = 1600, marginM = 8, style = SKETCH_STYLE, showDraft = true, title = '' } = {}) {
  const view = sketchViewBox(sketch, marginM)
  const heightPx = Math.round(widthPx * view.height / view.width)
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${widthPx}" height="${heightPx}" viewBox="${n(view.x)} ${n(view.y)} ${n(view.width)} ${n(view.height)}" font-family="${style.fontFamily}">`,
    title ? `<title>${escapeXml(title)}</title>` : '',
    renderDefs(style),
    `<rect x="${n(view.x)}" y="${n(view.y)}" width="${n(view.width)}" height="${n(view.height)}" fill="${style.background}"/>`,
    renderSketchBody(sketch, { style, showDraft }),
    '</svg>',
  ].join('')
}
