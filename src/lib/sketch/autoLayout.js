// Autoutkast av ledningsskisse fra registrerte strekk og bekreftede observasjoner.
//
// Forutsetninger (dokumentert, ikke verifisert mot hver operatørs praksis):
// - observasjonens avstand (obs.avstand) måles fra strekkets fraKum langs ledningen;
// - klokkeposisjon er sett i inspeksjonsretningen: kl. 1–5 = høyre, kl. 7–11 = venstre,
//   kl. 12 og 6 er vertikale og kan ikke vises korrekt i planskisse;
// - faktisk vinkel for retningsendring er ukjent, derfor tegnes alle knekk med DEFAULT_TURN_DEG.
// Alt som plasseres her får auto: true og må bekreftes av operatøren.

import { createEmptySketch } from './model.js'

export const DEFAULT_TURN_DEG = 45
export const DEFAULT_SEGMENT_LENGTH_M = 10
export const CONNECTION_STUB_M = 3
const ROW_SPACING_M = 15

const CONNECTION_TYPES = new Set(['stikkledning', 'stikkl_forsk', 'stikkl_skadet'])
const CONNECTION_CODES = new Set(['LCA', 'LCB', 'LCD'])
const DIRECTION_CHANGE_TYPES = new Set(['retningsendring'])
const DIRECTION_CHANGE_CODES = new Set(['BDB'])

function text(value) {
  return value === null || value === undefined ? '' : String(value).trim()
}

function positiveNumber(value) {
  const number = typeof value === 'string' ? Number(value.replace(',', '.')) : Number(value)
  return Number.isFinite(number) && number >= 0 ? number : null
}

function round(value) {
  return Math.round(value * 1000) / 1000
}

function idPart(value) {
  return text(value).toLowerCase().replace(/[^a-z0-9æøå_-]+/g, '-').replace(/^-+|-+$/g, '') || 'x'
}

function formatMeters(value) {
  return `${String(round(value)).replace('.', ',')} m`
}

// Godtar «3», «03», «kl. 3», «3-5» (første time brukes). Returnerer 1–12 eller null.
export function parseClockHour(value) {
  const match = text(value).match(/(\d{1,2})/)
  if (!match) return null
  const hour = Number(match[1])
  if (hour === 0) return 12
  return hour >= 1 && hour <= 12 ? hour : null
}

export function clockSide(hour) {
  if (hour === null) return null
  if (hour >= 1 && hour <= 5) return 'right'
  if (hour >= 7 && hour <= 11) return 'left'
  return 'vertical'
}

export function isConnection(observation) {
  return CONNECTION_TYPES.has(text(observation?.type)) || CONNECTION_CODES.has(text(observation?.kode).toUpperCase())
}

export function isDirectionChange(observation) {
  return DIRECTION_CHANGE_TYPES.has(text(observation?.type)) || DIRECTION_CHANGE_CODES.has(text(observation?.kode).toUpperCase())
}

function observationName(observation) {
  return text(observation.kode) || text(observation.type) || 'Observasjon'
}

// Polylinje med kumulativ lengde, slik at punkt og retning kan slås opp for en avstand.
function buildPath(start, heading, lengthM, turns) {
  const vertices = [{ x: start.x, y: start.y, distance: 0, heading }]
  let current = { ...start }
  let currentHeading = heading
  let travelled = 0
  for (const turn of turns) {
    const step = turn.distance - travelled
    if (step > 0) {
      current = { x: current.x + Math.cos(currentHeading) * step, y: current.y + Math.sin(currentHeading) * step }
      travelled = turn.distance
    }
    currentHeading += turn.angle
    vertices.push({ x: current.x, y: current.y, distance: travelled, heading: currentHeading })
  }
  const remaining = lengthM - travelled
  if (remaining > 0 || vertices.length === 1) {
    const step = Math.max(remaining, 0)
    current = { x: current.x + Math.cos(currentHeading) * step, y: current.y + Math.sin(currentHeading) * step }
    vertices.push({ x: current.x, y: current.y, distance: lengthM, heading: currentHeading })
  }
  return vertices
}

function pointOnPath(vertices, distance) {
  for (let i = 1; i < vertices.length; i += 1) {
    const from = vertices[i - 1]
    const to = vertices[i]
    if (distance <= to.distance || i === vertices.length - 1) {
      const span = to.distance - from.distance
      const t = span > 0 ? Math.max(0, Math.min(1, (distance - from.distance) / span)) : 0
      return { x: from.x + (to.x - from.x) * t, y: from.y + (to.y - from.y) * t, heading: from.heading }
    }
  }
  return { x: vertices[0].x, y: vertices[0].y, heading: vertices[0].heading }
}

function dedupePoints(vertices) {
  const points = []
  for (const vertex of vertices) {
    const point = { x: round(vertex.x), y: round(vertex.y) }
    const previous = points[points.length - 1]
    if (!previous || previous.x !== point.x || previous.y !== point.y) points.push(point)
  }
  if (points.length === 1) points.push({ ...points[0] })
  return points
}

function segmentLabel(segment, lengthM) {
  const name = text(segment.navn) || [text(segment.fraKum), text(segment.tilKum)].filter(Boolean).join('–')
  const parts = [name]
  const dimension = positiveNumber(segment.dim)
  if (dimension) parts.push(`Ø${dimension}`)
  if (text(segment.material)) parts.push(text(segment.material))
  parts.push(formatMeters(lengthM))
  return parts.filter(Boolean).join(' · ')
}

/**
 * Lager et skisseutkast fra et oppdrag i appens lokale format (job.segmenter[].obs[]).
 * Returnerer { sketch, warnings }. Kun observasjoner med status 'confirmed' tas med,
 * samme regel som rapportsnapshot.
 */
export function buildSketchFromJob(job, { now = new Date().toISOString() } = {}) {
  const sketch = createEmptySketch(job?.id, now)
  const warnings = []
  const segments = Array.isArray(job?.segmenter) ? job.segmenter : []
  const kumPositions = new Map()
  const elements = []
  const elementIds = new Set()
  let rowY = 0
  let maxY = 0
  let firstRow = true

  const push = element => {
    if (elementIds.has(element.id)) return
    elementIds.add(element.id)
    elements.push(element)
  }

  const addKum = (name, fallbackId, point) => {
    const key = text(name)
    const id = key ? `auto-kum-${idPart(key)}` : fallbackId
    push({ id, type: 'kum', x: round(point.x), y: round(point.y), label: key, auto: true })
  }

  segments.forEach((segment, segmentIndex) => {
    const segmentId = text(segment.id) || `idx${segmentIndex}`
    const segmentName = text(segment.navn) || [text(segment.fraKum), text(segment.tilKum)].filter(Boolean).join('–') || `Strekk ${segmentIndex + 1}`
    const observations = (Array.isArray(segment.obs) ? segment.obs : []).filter(observation => observation?.status === 'confirmed')

    const placeable = []
    for (const observation of observations) {
      if (!isConnection(observation) && !isDirectionChange(observation)) continue
      const distance = positiveNumber(observation.avstand)
      if (distance === null) {
        warnings.push(`${segmentName}: ${observationName(observation)} mangler avstand og er ikke plassert.`)
        continue
      }
      placeable.push({ observation, distance })
    }
    placeable.sort((a, b) => a.distance - b.distance)

    let lengthM = positiveNumber(segment.lengde)
    const furthest = placeable.length ? placeable[placeable.length - 1].distance : 0
    if (!lengthM) {
      lengthM = placeable.length ? furthest + 2 : DEFAULT_SEGMENT_LENGTH_M
      warnings.push(`${segmentName}: lengde mangler, tegnet som ${formatMeters(lengthM)}.`)
    } else if (furthest > lengthM) {
      warnings.push(`${segmentName}: observasjon ved ${formatMeters(furthest)} er lenger enn strekket (${formatMeters(lengthM)}), plassert ved enden.`)
    }

    const fromKey = text(segment.fraKum)
    let start
    let heading = 0
    if (fromKey && kumPositions.has(fromKey)) {
      ({ point: start, heading } = kumPositions.get(fromKey))
    } else {
      if (!firstRow) rowY = maxY + ROW_SPACING_M
      start = { x: 0, y: rowY }
      firstRow = false
    }

    const turns = []
    for (const { observation, distance } of placeable) {
      if (!isDirectionChange(observation)) continue
      const side = clockSide(parseClockHour(observation.klokke))
      const clamped = Math.min(distance, lengthM)
      if (side === 'right') turns.push({ distance: clamped, angle: DEFAULT_TURN_DEG * Math.PI / 180 })
      else if (side === 'left') turns.push({ distance: clamped, angle: -DEFAULT_TURN_DEG * Math.PI / 180 })
      else warnings.push(`${segmentName}: retningsendring ved ${formatMeters(distance)} har ${side === 'vertical' ? 'vertikal' : 'ukjent'} klokkeposisjon, vist uten knekk.`)
    }

    const vertices = buildPath(start, heading, lengthM, turns)
    const end = vertices[vertices.length - 1]

    addKum(fromKey, `auto-kum-${idPart(segmentId)}-fra`, start)
    push({
      id: `auto-seg-${idPart(segmentId)}`,
      type: 'ror',
      points: dedupePoints(vertices),
      label: segmentLabel(segment, lengthM),
      linkedSegmentId: text(segment.id),
      auto: true,
    })
    addKum(text(segment.tilKum), `auto-kum-${idPart(segmentId)}-til`, end)

    for (const { observation, distance } of placeable) {
      const clamped = Math.min(distance, lengthM)
      const at = pointOnPath(vertices, clamped)
      const observationId = text(observation.id) || `${idPart(segmentId)}-${round(distance)}`
      const label = `${observationName(observation)} ${formatMeters(distance)}`
      if (isDirectionChange(observation)) {
        push({
          id: `auto-obs-${idPart(observationId)}`,
          type: 'bend',
          x: round(at.x),
          y: round(at.y),
          label,
          linkedSegmentId: text(segment.id),
          linkedObservationId: text(observation.id),
          auto: true,
        })
        continue
      }
      const hour = parseClockHour(observation.klokke)
      const side = clockSide(hour)
      let sign
      let stub = CONNECTION_STUB_M
      if (side === 'right') sign = 1
      else if (side === 'left') sign = -1
      else {
        // Vertikal eller ukjent tilkobling: kort stubb på venstre side med tydelig merking.
        sign = -1
        stub = CONNECTION_STUB_M / 2
        warnings.push(`${segmentName}: ${label} har ${side === 'vertical' ? `kl. ${hour} (vertikal)` : 'ukjent klokkeposisjon'}, vist som kort stubb.`)
      }
      // Høyre normal i SVG-koordinater (y ned) for retning (cos h, sin h) er (-sin h, cos h).
      const nx = -Math.sin(at.heading) * sign
      const ny = Math.cos(at.heading) * sign
      push({
        id: `auto-obs-${idPart(observationId)}`,
        type: 'stikk',
        points: [{ x: round(at.x), y: round(at.y) }, { x: round(at.x + nx * stub), y: round(at.y + ny * stub) }],
        label: hour ? `${label} · kl. ${hour}` : label,
        linkedSegmentId: text(segment.id),
        linkedObservationId: text(observation.id),
        auto: true,
      })
    }

    for (const vertex of vertices) maxY = Math.max(maxY, vertex.y)
    if (text(segment.tilKum)) kumPositions.set(text(segment.tilKum), { point: { x: end.x, y: end.y }, heading: end.heading })
    if (fromKey && !kumPositions.has(fromKey)) kumPositions.set(fromKey, { point: start, heading: 0 })
  })

  return { sketch: { ...sketch, elements }, warnings }
}

/**
 * Slår et nytt autoutkast inn i en eksisterende skisse. Manuelle og bekreftede elementer
 * (auto !== true) beholdes uendret; gamle ubekreftede autoelementer erstattes.
 */
export function mergeAutoDraft(existing, draft, now = new Date().toISOString()) {
  const kept = existing.elements.filter(element => element.auto !== true)
  const keptIds = new Set(kept.map(element => element.id))
  const fresh = draft.elements.filter(element => !keptIds.has(element.id))
  return { ...existing, updatedAt: now, elements: [...kept, ...fresh] }
}
