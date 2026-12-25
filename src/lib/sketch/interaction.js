// Geometri for redigering: treffsjekk, flytting, festing til rutenett og id-er.
// Rene funksjoner uten DOM, slik at de kan testes i Node.

import { labelBox, HOUSE_SIZE, KUM_RADIUS } from './render.js'

export function distanceToSegment(point, start, end) {
  const dx = end.x - start.x
  const dy = end.y - start.y
  const lengthSq = dx * dx + dy * dy
  if (lengthSq === 0) return Math.hypot(point.x - start.x, point.y - start.y)
  const t = Math.max(0, Math.min(1, ((point.x - start.x) * dx + (point.y - start.y) * dy) / lengthSq))
  return Math.hypot(point.x - (start.x + t * dx), point.y - (start.y + t * dy))
}

export function distanceToPolyline(point, points) {
  let best = Infinity
  for (let i = 1; i < points.length; i += 1) best = Math.min(best, distanceToSegment(point, points[i - 1], points[i]))
  return best
}

function distanceToShape(element, point) {
  if (Array.isArray(element.points)) return distanceToPolyline(point, element.points)
  const centre = Math.hypot(point.x - element.x, point.y - element.y)
  if (element.type === 'kum') return Math.max(0, centre - KUM_RADIUS)
  if (element.type === 'hus') {
    const half = HOUSE_SIZE / 2
    const outside = Math.hypot(Math.max(0, Math.abs(point.x - element.x) - half), Math.max(0, Math.abs(point.y - element.y) - half))
    return outside
  }
  return Math.max(0, centre - 0.7)
}

function insideBox(point, box, padding) {
  return box && point.x >= box.x - padding && point.x <= box.x + box.width + padding
    && point.y >= box.y - padding && point.y <= box.y + box.height + padding
}

/**
 * Finner øverste element under et punkt. Labels sjekkes først fordi de tegnes øverst.
 * tolerance er i skisse-meter; editoren regner den om fra en fast fingerstørrelse i piksler.
 * Returnerer { id, part: 'label' | 'shape' } eller null.
 */
export function hitTest(sketch, point, tolerance) {
  const elements = sketch?.elements || []
  for (let i = elements.length - 1; i >= 0; i -= 1) {
    const element = elements[i]
    if (element.type !== 'tekst' && insideBox(point, labelBox(element), tolerance / 2)) return { id: element.id, part: 'label' }
  }
  let best = null
  for (let i = elements.length - 1; i >= 0; i -= 1) {
    const element = elements[i]
    const distance = element.type === 'tekst'
      ? (insideBox(point, labelBox(element), tolerance / 2) ? 0 : Infinity)
      : distanceToShape(element, point)
    if (distance <= tolerance && (!best || distance < best.distance)) best = { id: element.id, part: 'shape', distance }
  }
  return best ? { id: best.id, part: best.part } : null
}

export function translateElement(element, dx, dy) {
  if (Array.isArray(element.points)) {
    return { ...element, points: element.points.map(point => ({ x: point.x + dx, y: point.y + dy })) }
  }
  return { ...element, x: element.x + dx, y: element.y + dy }
}

export function snapValue(value, step) {
  if (!(step > 0)) return value
  return Math.round(value / step) * step
}

export function snapPoint(point, step) {
  return { x: snapValue(point.x, step), y: snapValue(point.y, step) }
}

let counter = 0
export function newElementId(type) {
  const random = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID().slice(0, 8)
    : Math.random().toString(36).slice(2, 10)
  counter = (counter + 1) % 1e6
  return `${type}-${Date.now().toString(36)}-${counter.toString(36)}-${random}`
}
