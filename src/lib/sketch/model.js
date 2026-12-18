// Datamodell for ledningsskisse (sketch_v1).
//
// Koordinater er i skisse-enheter der 1 enhet = 1 meter langs ledningen.
// Skissen er skjematisk, ikke kartriktig. Y-aksen peker nedover (SVG-konvensjon).

export const SKETCH_FORMAT = 'sketch_v1'
export const SKETCH_SCHEMA_VERSION = 1

// Punktelementer har { x, y }. Linjeelementer har { points: [{ x, y }, ...] } med minst to punkter.
export const POINT_TYPES = Object.freeze(['kum', 'bend', 'hus', 'tekst'])
export const LINE_TYPES = Object.freeze(['ror', 'stikk', 'pil', 'maal', 'frihand'])
export const ELEMENT_TYPES = Object.freeze([...POINT_TYPES, ...LINE_TYPES])

export const ELEMENT_LABELS = Object.freeze({
  kum: 'Kum',
  bend: 'Retningsendring',
  hus: 'Hus',
  tekst: 'Tekst',
  ror: 'Rør',
  stikk: 'Stikkledning',
  pil: 'Strømningspil',
  maal: 'Mål',
  frihand: 'Frihånd',
})

const MAX_ELEMENTS = 5000
const MAX_POINTS_PER_ELEMENT = 10000
const MAX_LABEL_LENGTH = 200
const MAX_ABS_COORDINATE = 1e6

function text(value) {
  return typeof value === 'string' ? value.trim() : ''
}

function isPoint(value) {
  return value !== null && typeof value === 'object'
    && Number.isFinite(value.x) && Number.isFinite(value.y)
    && Math.abs(value.x) <= MAX_ABS_COORDINATE && Math.abs(value.y) <= MAX_ABS_COORDINATE
}

export function createEmptySketch(jobId, now = new Date().toISOString()) {
  return {
    format: SKETCH_FORMAT,
    schemaVersion: SKETCH_SCHEMA_VERSION,
    jobId: text(jobId),
    createdAt: now,
    updatedAt: now,
    elements: [],
  }
}

export function validateElement(element, prefix = 'Element') {
  const errors = []
  if (element === null || typeof element !== 'object') return [`${prefix}: er ikke et objekt.`]
  if (!text(element.id)) errors.push(`${prefix}: id mangler.`)
  if (!ELEMENT_TYPES.includes(element.type)) errors.push(`${prefix}: ukjent type «${element.type}».`)
  if (POINT_TYPES.includes(element.type) && !isPoint(element)) errors.push(`${prefix}: ugyldig posisjon.`)
  if (LINE_TYPES.includes(element.type)) {
    if (!Array.isArray(element.points) || element.points.length < 2) {
      errors.push(`${prefix}: linje må ha minst to punkter.`)
    } else if (element.points.length > MAX_POINTS_PER_ELEMENT) {
      errors.push(`${prefix}: for mange punkter (${element.points.length}).`)
    } else if (!element.points.every(isPoint)) {
      errors.push(`${prefix}: ugyldig punkt i linje.`)
    }
  }
  if (element.label !== undefined && typeof element.label !== 'string') errors.push(`${prefix}: label må være tekst.`)
  if (typeof element.label === 'string' && element.label.length > MAX_LABEL_LENGTH) errors.push(`${prefix}: label er for lang.`)
  if (element.auto !== undefined && typeof element.auto !== 'boolean') errors.push(`${prefix}: auto må være true/false.`)
  for (const field of ['labelDx', 'labelDy']) {
    if (element[field] !== undefined && !(Number.isFinite(element[field]) && Math.abs(element[field]) <= MAX_ABS_COORDINATE)) {
      errors.push(`${prefix}: ${field} må være et tall.`)
    }
  }
  return errors
}

export function validateSketch(sketch) {
  const errors = []
  if (sketch === null || typeof sketch !== 'object') return { ok: false, errors: ['Skissen er ikke et objekt.'] }
  if (sketch.format !== SKETCH_FORMAT) errors.push(`Ukjent format «${sketch.format}».`)
  if (sketch.schemaVersion !== SKETCH_SCHEMA_VERSION) errors.push(`Ukjent skjemaversjon «${sketch.schemaVersion}».`)
  if (!Array.isArray(sketch.elements)) {
    errors.push('elements mangler.')
  } else {
    if (sketch.elements.length > MAX_ELEMENTS) errors.push(`For mange elementer (${sketch.elements.length}).`)
    const seen = new Set()
    sketch.elements.forEach((element, index) => {
      errors.push(...validateElement(element, `Element ${index + 1}`))
      const id = text(element?.id)
      if (id && seen.has(id)) errors.push(`Element ${index + 1}: duplikat id «${id}».`)
      seen.add(id)
    })
  }
  return { ok: errors.length === 0, errors }
}

function touch(sketch, now) {
  return { ...sketch, updatedAt: now }
}

export function addElement(sketch, element, now = new Date().toISOString()) {
  const errors = validateElement(element)
  if (errors.length) throw new Error(errors.join(' '))
  if (sketch.elements.some(existing => existing.id === element.id)) throw new Error(`Element med id «${element.id}» finnes allerede.`)
  return touch({ ...sketch, elements: [...sketch.elements, element] }, now)
}

export function updateElement(sketch, id, patch, now = new Date().toISOString()) {
  const index = sketch.elements.findIndex(element => element.id === id)
  if (index < 0) throw new Error(`Fant ikke element «${id}».`)
  const next = { ...sketch.elements[index], ...patch, id, type: sketch.elements[index].type }
  const errors = validateElement(next)
  if (errors.length) throw new Error(errors.join(' '))
  const elements = sketch.elements.slice()
  elements[index] = next
  return touch({ ...sketch, elements }, now)
}

export function removeElement(sketch, id, now = new Date().toISOString()) {
  if (!sketch.elements.some(element => element.id === id)) return sketch
  return touch({ ...sketch, elements: sketch.elements.filter(element => element.id !== id) }, now)
}

// Operatøren bekrefter et autoplassert element. Bekreftede elementer overlever ny generering.
export function confirmElement(sketch, id, now = new Date().toISOString()) {
  return updateElement(sketch, id, { auto: false }, now)
}

function perpendicularDistance(point, start, end) {
  const dx = end.x - start.x
  const dy = end.y - start.y
  const lengthSq = dx * dx + dy * dy
  if (lengthSq === 0) return Math.hypot(point.x - start.x, point.y - start.y)
  const t = Math.max(0, Math.min(1, ((point.x - start.x) * dx + (point.y - start.y) * dy) / lengthSq))
  return Math.hypot(point.x - (start.x + t * dx), point.y - (start.y + t * dy))
}

// Ramer–Douglas–Peucker, iterativ for å unngå dyp rekursjon på lange frihåndsstreker.
export function simplifyPath(points, tolerance) {
  if (!Array.isArray(points) || points.length <= 2 || !(tolerance > 0)) return Array.isArray(points) ? points.slice() : []
  const keep = new Uint8Array(points.length)
  keep[0] = 1
  keep[points.length - 1] = 1
  const stack = [[0, points.length - 1]]
  while (stack.length) {
    const [first, last] = stack.pop()
    let maxDistance = 0
    let maxIndex = -1
    for (let i = first + 1; i < last; i += 1) {
      const distance = perpendicularDistance(points[i], points[first], points[last])
      if (distance > maxDistance) {
        maxDistance = distance
        maxIndex = i
      }
    }
    if (maxIndex >= 0 && maxDistance > tolerance) {
      keep[maxIndex] = 1
      stack.push([first, maxIndex], [maxIndex, last])
    }
  }
  return points.filter((_, index) => keep[index])
}

export function sketchBounds(sketch) {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  const include = point => {
    minX = Math.min(minX, point.x)
    minY = Math.min(minY, point.y)
    maxX = Math.max(maxX, point.x)
    maxY = Math.max(maxY, point.y)
  }
  for (const element of sketch?.elements || []) {
    if (Array.isArray(element.points)) element.points.forEach(include)
    else if (isPoint(element)) include(element)
  }
  if (!Number.isFinite(minX)) return null
  return { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY }
}
