// Tegner en skisse som vektorgrafikk direkte i et jsPDF-dokument.
// Fungerer både i nettleseren og i Node (serveren lager godkjent PDF uten canvas).

import { HOUSE_SIZE, KUM_RADIUS, FONT_SIZE, SKETCH_STYLE, labelPlacement, sketchViewBox } from './render.js'

const STROKE = { ror: 0.35, stikk: 0.25, pil: 0.2, maal: 0.1, frihand: 0.15 }
const COLOR = { ror: 'pipe', stikk: 'connection', pil: 'arrow', maal: 'measure', frihand: 'ink' }
const MIN_LINE_MM = 0.15
const MIN_FONT_PT = 5
const MAX_FONT_PT = 9
const MM_PER_PT = 25.4 / 72

function rgb(hex) {
  const value = String(hex).replace('#', '')
  return [0, 2, 4].map(offset => parseInt(value.slice(offset, offset + 2), 16))
}

/**
 * Tegner skissen skalert inn i rektangelet (x, y, width, height) i mm, med bevart forhold.
 * Returnerer { scale, width, height } for faktisk tegnet område, eller null for tom skisse.
 */
export function drawSketchOnPdf(doc, sketch, { x, y, width, height, showDraft = true, style = SKETCH_STYLE }) {
  const elements = Array.isArray(sketch?.elements) ? sketch.elements : []
  if (!elements.length) return null
  const view = sketchViewBox(sketch, 3)
  const scale = Math.min(width / view.width, height / view.height)
  const drawnWidth = view.width * scale
  const drawnHeight = view.height * scale
  const offsetX = x + (width - drawnWidth) / 2
  const offsetY = y + (height - drawnHeight) / 2
  const px = value => offsetX + (value - view.x) * scale
  const py = value => offsetY + (value - view.y) * scale
  const lineWidth = metres => Math.max(MIN_LINE_MM, metres * scale)
  const fontPt = Math.min(MAX_FONT_PT, Math.max(MIN_FONT_PT, (FONT_SIZE * scale) / MM_PER_PT))

  const setStroke = color => doc.setDrawColor(...rgb(color))
  const setFill = color => doc.setFillColor(...rgb(color))
  const dash = element => {
    if (showDraft && element.auto === true) doc.setLineDashPattern([Math.max(0.6, 0.8 * scale), Math.max(0.4, 0.5 * scale)], 0)
    else doc.setLineDashPattern([], 0)
  }

  const arrowHead = (from, to, color, size) => {
    const angle = Math.atan2(to.y - from.y, to.x - from.x)
    const tip = { x: px(to.x), y: py(to.y) }
    const left = { x: tip.x - size * Math.cos(angle - Math.PI / 7), y: tip.y - size * Math.sin(angle - Math.PI / 7) }
    const right = { x: tip.x - size * Math.cos(angle + Math.PI / 7), y: tip.y - size * Math.sin(angle + Math.PI / 7) }
    setFill(color)
    doc.triangle(tip.x, tip.y, left.x, left.y, right.x, right.y, 'F')
  }

  const tick = (at, along, color, size) => {
    const angle = Math.atan2(along.y - at.y, along.x - at.x) + Math.PI / 2
    const cx = px(at.x)
    const cy = py(at.y)
    setStroke(color)
    doc.line(cx - Math.cos(angle) * size, cy - Math.sin(angle) * size, cx + Math.cos(angle) * size, cy + Math.sin(angle) * size)
  }

  doc.saveGraphicsState?.()
  for (const element of elements) {
    if (Array.isArray(element.points)) {
      const color = style[COLOR[element.type]] || style.ink
      setStroke(color)
      doc.setLineWidth(lineWidth(STROKE[element.type] || 0.2))
      doc.setLineCap?.('round')
      doc.setLineJoin?.('round')
      dash(element)
      const points = element.points
      const start = points[0]
      const segments = points.slice(1).map((point, index) => [px(point.x) - px(points[index].x), py(point.y) - py(points[index].y)])
      doc.lines(segments, px(start.x), py(start.y), [1, 1], 'S', false)
      doc.setLineDashPattern([], 0)
      const last = points[points.length - 1]
      const beforeLast = points[points.length - 2]
      if (element.type === 'pil') arrowHead(beforeLast, last, color, Math.max(1.2, 0.8 * scale))
      if (element.type === 'maal') {
        tick(start, points[1], color, Math.max(0.8, 0.4 * scale))
        tick(last, beforeLast, color, Math.max(0.8, 0.4 * scale))
      }
      continue
    }
    const cx = px(element.x)
    const cy = py(element.y)
    if (element.type === 'kum') {
      setStroke(style.ink)
      setFill(style.background)
      doc.setLineWidth(lineWidth(0.2))
      dash(element)
      doc.circle(cx, cy, KUM_RADIUS * scale, 'FD')
    } else if (element.type === 'hus') {
      setStroke(style.house)
      doc.setLineWidth(lineWidth(0.2))
      dash(element)
      const half = (HOUSE_SIZE / 2) * scale
      doc.rect(cx - half, cy - half, half * 2, half * 2, 'S')
    } else if (element.type === 'bend') {
      setFill(style.bend)
      const r = Math.max(0.6, 0.7 * scale)
      doc.triangle(cx, cy - r, cx + r, cy, cx - r, cy, 'F')
      doc.triangle(cx, cy + r, cx + r, cy, cx - r, cy, 'F')
    }
    doc.setLineDashPattern([], 0)
  }

  doc.setFont('helvetica', 'normal')
  doc.setFontSize(fontPt)
  for (const element of elements) {
    const placement = labelPlacement(element, style)
    if (!placement) continue
    doc.setTextColor(...rgb(placement.color))
    const align = placement.anchor === 'middle' ? 'center' : placement.anchor === 'end' ? 'right' : 'left'
    doc.text(placement.text, px(placement.x), py(placement.y), { align })
  }
  doc.restoreGraphicsState?.()
  doc.setLineDashPattern([], 0)
  doc.setLineWidth(0.2)
  return { scale, width: drawnWidth, height: drawnHeight }
}
