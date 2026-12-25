import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { T } from '../../theme.js'
import { addElement, ELEMENT_LABELS, removeElement, simplifyPath, updateElement } from '../../lib/sketch/model.js'
import { renderDefs, renderSketchBody, sketchViewBox, labelBox, KUM_RADIUS, HOUSE_SIZE } from '../../lib/sketch/render.js'
import { hitTest, newElementId, snapPoint, translateElement } from '../../lib/sketch/interaction.js'
import { canRedo, canUndo, createHistory, pushHistory, redo, replacePresent, undo } from '../../lib/sketch/history.js'
import { sketchToPngDataUrl } from '../../lib/sketch/exportPng.js'

// Fingerstørrelse for treff og minste strek, i skjermpiksler.
const HIT_PX = 24
const MIN_LINE_PX = 12
const FREEHAND_TOLERANCE_PX = 1.5
const GRID_STEP_M = 0.5
const MIN_VIEW_M = 4
const MAX_VIEW_M = 2000

const TOOLS = [
  { id: 'velg', label: 'Velg', icon: '☝' },
  { id: 'panorer', label: 'Flytt visning', icon: '✋' },
  { id: 'kum', label: ELEMENT_LABELS.kum, icon: '◯' },
  { id: 'ror', label: ELEMENT_LABELS.ror, icon: '━' },
  { id: 'stikk', label: ELEMENT_LABELS.stikk, icon: '┳' },
  { id: 'bend', label: 'Retn.endring', icon: '◆' },
  { id: 'hus', label: ELEMENT_LABELS.hus, icon: '⌂' },
  { id: 'pil', label: 'Strømning', icon: '➜' },
  { id: 'maal', label: ELEMENT_LABELS.maal, icon: '↔' },
  { id: 'tekst', label: ELEMENT_LABELS.tekst, icon: 'T' },
  { id: 'frihand', label: ELEMENT_LABELS.frihand, icon: '✎' },
  { id: 'viskelaer', label: 'Viskelær', icon: '⌫' },
]

const NARROW_QUERY = '(max-width: 700px)'

function subscribeNarrow(callback) {
  if (typeof window === 'undefined' || !window.matchMedia) return () => {}
  const query = window.matchMedia(NARROW_QUERY)
  query.addEventListener('change', callback)
  return () => query.removeEventListener('change', callback)
}

// Telefon: verktøyrader blir én vannrett rullbar rad hver, så lerretet beholder høyden.
function useNarrow() {
  return useSyncExternalStore(
    subscribeNarrow,
    () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(NARROW_QUERY).matches : false),
    () => false,
  )
}

const POINT_TOOLS = new Set(['kum', 'bend', 'hus', 'tekst'])
const LINE_TOOLS = new Set(['ror', 'stikk', 'pil', 'maal'])

const S = {
  wrap: { display: 'flex', flexDirection: 'column', gap: 8, height: '100%', minHeight: 0 },
  bar: narrow => (narrow
    ? { display: 'flex', flexWrap: 'nowrap', gap: 6, alignItems: 'stretch', overflowX: 'auto', WebkitOverflowScrolling: 'touch', paddingBottom: 2, scrollbarWidth: 'thin', flexShrink: 0 }
    : { display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'stretch' }),
  toolBtn: active => ({
    minWidth: 64, minHeight: 56, flexShrink: 0, padding: '6px 8px', borderRadius: 10,
    border: `2px solid ${active ? T.accent : T.border}`,
    background: active ? T.accentLight : T.card, color: active ? T.accentDark : T.textBody,
    fontFamily: T.fontSans, fontSize: 12, fontWeight: 600, cursor: 'pointer',
    display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 2,
    touchAction: 'manipulation',
  }),
  actionBtn: (disabled, tone = 'neutral') => ({
    minHeight: 48, padding: '8px 14px', borderRadius: 10, flexShrink: 0, whiteSpace: 'nowrap',
    border: `1px solid ${tone === 'danger' ? T.dangerBorder : tone === 'primary' ? T.accent : T.border}`,
    background: disabled ? T.input : tone === 'danger' ? T.dangerLight : tone === 'primary' ? T.accent : T.card,
    color: disabled ? T.textMuted : tone === 'danger' ? T.danger : tone === 'primary' ? '#FFFFFF' : T.textBody,
    fontFamily: T.fontSans, fontSize: 14, fontWeight: 600, cursor: disabled ? 'default' : 'pointer',
    opacity: disabled ? 0.6 : 1, touchAction: 'manipulation',
  }),
  canvasWrap: { flex: 1, minHeight: 240, position: 'relative', border: `1px solid ${T.border}`, borderRadius: 10, overflow: 'hidden', background: '#FFFFFF' },
  svg: { width: '100%', height: '100%', display: 'block', touchAction: 'none', userSelect: 'none', WebkitUserSelect: 'none' },
  panel: { display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', padding: 10, minHeight: 50, boxSizing: 'content-box', borderRadius: 10, background: T.card, border: `1px solid ${T.border}` },
  input: { minHeight: 48, flex: '1 1 220px', padding: '0 12px', fontSize: 16, borderRadius: 8, border: `1px solid ${T.inputBorder}`, background: T.input, fontFamily: T.fontSans },
  status: { fontFamily: T.fontSans, fontSize: 13, color: T.textMuted },
}

function lengthLabel(points) {
  let total = 0
  for (let i = 1; i < points.length; i += 1) total += Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y)
  return `${String(Math.round(total * 100) / 100).replace('.', ',')} m`
}

function nextKumLabel(sketch) {
  const used = new Set(sketch.elements.filter(element => element.type === 'kum').map(element => element.label))
  let index = 1
  while (used.has(`K${index}`)) index += 1
  return `K${index}`
}

function fitView(sketch, aspect) {
  const box = sketchViewBox(sketch, 4)
  if (!(aspect > 0)) return box
  const boxAspect = box.width / box.height
  if (boxAspect > aspect) {
    const height = box.width / aspect
    return { x: box.x, y: box.y - (height - box.height) / 2, width: box.width, height }
  }
  const width = box.height * aspect
  return { x: box.x - (width - box.width) / 2, y: box.y, width, height: box.height }
}

function SelectionOverlay({ element, strokeWidth }) {
  if (!element) return null
  const common = { fill: 'none', stroke: T.accent, strokeOpacity: 0.45, pointerEvents: 'none' }
  const box = labelBox(element)
  return (
    <g>
      {Array.isArray(element.points)
        ? <polyline points={element.points.map(point => `${point.x},${point.y}`).join(' ')} {...common} strokeWidth={strokeWidth * 10} strokeLinecap="round" strokeLinejoin="round" />
        : element.type === 'hus'
          ? <rect x={element.x - HOUSE_SIZE / 2 - strokeWidth * 4} y={element.y - HOUSE_SIZE / 2 - strokeWidth * 4} width={HOUSE_SIZE + strokeWidth * 8} height={HOUSE_SIZE + strokeWidth * 8} {...common} strokeWidth={strokeWidth * 3} />
          : element.type !== 'tekst' && <circle cx={element.x} cy={element.y} r={KUM_RADIUS + strokeWidth * 5} {...common} strokeWidth={strokeWidth * 3} />}
      {box && <rect x={box.x} y={box.y} width={box.width} height={box.height} {...common} strokeWidth={strokeWidth * 1.5} strokeDasharray={`${strokeWidth * 4} ${strokeWidth * 3}`} />}
    </g>
  )
}

/**
 * Tegneverktøy for ledningsskisse. Laget for berøring og penn først (store knapper,
 * fingerstor treffsone, to fingre panorerer/zoomer, penn hindrer at håndflaten tegner).
 *
 * Props:
 * - initialSketch: gyldig sketch_v1 (leses bare ved første rendering)
 * - onChange(sketch): kalles etter hver endring
 * - onBuildDraft(currentSketch): returnerer ny skisse med oppdatert autoutkast, eller null
 * - exportTitle: tittel/filnavn ved PNG-eksport
 */
export default function SketchEditor({ initialSketch, onChange, onBuildDraft, exportTitle = 'skisse' }) {
  const svgRef = useRef(null)
  const [history, setHistory] = useState(() => createHistory(initialSketch))
  const historyRef = useRef(history)
  const [tool, setTool] = useState('velg')
  const [snap, setSnap] = useState(true)
  const [selectedId, setSelectedId] = useState(null)
  const [preview, setPreview] = useState(null)
  const [view, setView] = useState(() => sketchViewBox(initialSketch, 4))
  const viewRef = useRef(view)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const gesture = useRef(null)
  const pointers = useRef(new Map())
  const penSeen = useRef(false)

  const narrow = useNarrow()
  const sketch = history.present
  const selected = sketch.elements.find(element => element.id === selectedId) || null

  const applyHistory = useCallback((next) => {
    if (next === historyRef.current) return
    const changed = next.present !== historyRef.current.present
    historyRef.current = next
    setHistory(next)
    if (changed) onChange?.(next.present)
  }, [onChange])

  const commit = useCallback((nextSketch, { replace = false } = {}) => {
    const current = historyRef.current
    applyHistory(replace ? replacePresent(current, nextSketch) : pushHistory(current, nextSketch))
  }, [applyHistory])

  const setViewBoth = useCallback(next => {
    viewRef.current = next
    setView(next)
  }, [])

  const fitToContent = useCallback(() => {
    const rect = svgRef.current?.getBoundingClientRect()
    setViewBoth(fitView(historyRef.current.present, rect && rect.height > 0 ? rect.width / rect.height : 0))
  }, [setViewBoth])

  // Første gang lerretet får størrelse: tilpass til innholdet. Senere størrelsesendringer
  // (rotasjon av nettbrett, vindu) beholder senter og målestokk, så visningen ikke hopper.
  const fitted = useRef(false)
  useEffect(() => {
    const element = svgRef.current
    if (!element || typeof ResizeObserver === 'undefined') return undefined
    let last = null
    const observer = new ResizeObserver(() => {
      const rect = element.getBoundingClientRect()
      if (!(rect.width > 0 && rect.height > 0)) return
      if (!fitted.current) {
        fitted.current = true
        fitToContent()
      } else if (last) {
        const current = viewRef.current
        const width = current.width * (rect.width / last.width)
        const height = width * (rect.height / rect.width)
        setViewBoth({ x: current.x + (current.width - width) / 2, y: current.y + (current.height - height) / 2, width, height })
      }
      last = { width: rect.width, height: rect.height }
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [fitToContent, setViewBoth])

  const metersPerPixel = () => {
    const rect = svgRef.current?.getBoundingClientRect()
    return rect && rect.width > 0 ? viewRef.current.width / rect.width : 0.05
  }

  const toWorld = (clientX, clientY) => {
    const svg = svgRef.current
    const matrix = svg?.getScreenCTM()
    if (!matrix) return { x: 0, y: 0 }
    const point = svg.createSVGPoint()
    point.x = clientX
    point.y = clientY
    const world = point.matrixTransform(matrix.inverse())
    return { x: world.x, y: world.y }
  }

  const zoomAt = useCallback((factor, centre) => {
    const current = viewRef.current
    const width = Math.min(MAX_VIEW_M, Math.max(MIN_VIEW_M, current.width * factor))
    const scale = width / current.width
    const c = centre || { x: current.x + current.width / 2, y: current.y + current.height / 2 }
    setViewBoth({
      x: c.x - (c.x - current.x) * scale,
      y: c.y - (c.y - current.y) * scale,
      width,
      height: current.height * scale,
    })
  }, [setViewBoth])

  const placePoint = world => (snap ? snapPoint(world, GRID_STEP_M) : world)

  const startTwoFingerGesture = () => {
    const [a, b] = [...pointers.current.values()]
    gesture.current = {
      kind: 'pinch',
      startView: viewRef.current,
      startDistance: Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)),
      startMid: toWorld((a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2),
    }
    setPreview(null)
  }

  const handlePointerDown = event => {
    if (event.button !== undefined && event.button > 0 && event.pointerType === 'mouse') return
    if (event.pointerType === 'pen') penSeen.current = true
    svgRef.current?.setPointerCapture?.(event.pointerId)
    pointers.current.set(event.pointerId, { clientX: event.clientX, clientY: event.clientY, type: event.pointerType })

    if (pointers.current.size === 2) {
      // Avbryt en påbegynt strek/flytting og gå over til to-finger panorering/zoom.
      if (gesture.current?.kind === 'move' && gesture.current.started) {
        const h = historyRef.current
        applyHistory({ past: h.past.slice(0, -1), present: gesture.current.before, future: h.future })
      }
      startTwoFingerGesture()
      return
    }
    if (pointers.current.size > 2) return

    const sketch = historyRef.current.present
    const world = toWorld(event.clientX, event.clientY)
    const palmTouch = penSeen.current && event.pointerType === 'touch'
    const activeTool = palmTouch ? 'panorer' : tool

    if (activeTool === 'panorer') {
      gesture.current = { kind: 'pan', startClient: { x: event.clientX, y: event.clientY }, startView: viewRef.current }
      return
    }

    if (activeTool === 'velg') {
      const hit = hitTest(sketch, world, HIT_PX * metersPerPixel())
      if (!hit) {
        setSelectedId(null)
        gesture.current = { kind: 'pan', startClient: { x: event.clientX, y: event.clientY }, startView: viewRef.current }
        return
      }
      setSelectedId(hit.id)
      gesture.current = { kind: 'move', id: hit.id, part: hit.part, startWorld: world, before: sketch, started: false }
      return
    }

    if (activeTool === 'viskelaer') {
      const hit = hitTest(sketch, world, HIT_PX * metersPerPixel())
      if (hit) {
        commit(removeElement(sketch, hit.id))
        if (selectedId === hit.id) setSelectedId(null)
      }
      gesture.current = null
      return
    }

    if (POINT_TOOLS.has(activeTool)) {
      const at = placePoint(world)
      const label = activeTool === 'kum' ? nextKumLabel(sketch) : activeTool === 'tekst' ? 'Tekst' : activeTool === 'hus' ? 'Hus' : ''
      const element = { id: newElementId(activeTool), type: activeTool, x: at.x, y: at.y, label }
      commit(addElement(sketch, element))
      setSelectedId(element.id)
      if (activeTool === 'tekst' || activeTool === 'hus') setMessage('Skriv teksten i feltet under tegningen.')
      gesture.current = null
      return
    }

    if (LINE_TOOLS.has(activeTool)) {
      const start = placePoint(world)
      gesture.current = { kind: 'line', type: activeTool, start }
      setPreview({ type: activeTool, points: [start, start] })
      return
    }

    if (activeTool === 'frihand') {
      gesture.current = { kind: 'freehand', points: [world] }
      setPreview({ type: 'frihand', points: [world, world] })
    }
  }

  const handlePointerMove = event => {
    if (!pointers.current.has(event.pointerId)) return
    pointers.current.set(event.pointerId, { clientX: event.clientX, clientY: event.clientY, type: event.pointerType })
    const current = gesture.current
    if (!current) return

    if (current.kind === 'pinch' && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()]
      const distance = Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY))
      const scale = current.startDistance / distance
      const width = Math.min(MAX_VIEW_M, Math.max(MIN_VIEW_M, current.startView.width * scale))
      const factor = width / current.startView.width
      const rect = svgRef.current.getBoundingClientRect()
      const midX = (a.clientX + b.clientX) / 2 - rect.left
      const midY = (a.clientY + b.clientY) / 2 - rect.top
      const height = current.startView.height * factor
      // Hold verdenspunktet under fingrene i ro mens det zoomes.
      const fx = rect.width > 0 ? midX / rect.width : 0.5
      const fy = rect.height > 0 ? midY / rect.height : 0.5
      setViewBoth({ x: current.startMid.x - fx * width, y: current.startMid.y - fy * height, width, height })
      return
    }

    if (current.kind === 'pan') {
      const rect = svgRef.current.getBoundingClientRect()
      const perPx = rect.width > 0 ? current.startView.width / rect.width : 0
      setViewBoth({
        ...current.startView,
        x: current.startView.x - (event.clientX - current.startClient.x) * perPx,
        y: current.startView.y - (event.clientY - current.startClient.y) * perPx,
      })
      return
    }

    const world = toWorld(event.clientX, event.clientY)

    if (current.kind === 'move') {
      let dx = world.x - current.startWorld.x
      let dy = world.y - current.startWorld.y
      if (!current.started && Math.hypot(dx, dy) < MIN_LINE_PX * metersPerPixel() / 2) return
      const original = current.before.elements.find(element => element.id === current.id)
      if (!original) return
      if (current.part === 'label') {
        const next = updateElement(current.before, current.id, {
          labelDx: (original.labelDx || 0) + dx,
          labelDy: (original.labelDy || 0) + dy,
        })
        commit(next, { replace: current.started })
      } else {
        if (snap) {
          const anchor = Array.isArray(original.points) ? original.points[0] : original
          const target = snapPoint({ x: anchor.x + dx, y: anchor.y + dy }, GRID_STEP_M)
          dx = target.x - anchor.x
          dy = target.y - anchor.y
        }
        const moved = translateElement(original, dx, dy)
        const next = updateElement(current.before, current.id, Array.isArray(moved.points) ? { points: moved.points } : { x: moved.x, y: moved.y })
        commit(next, { replace: current.started })
      }
      current.started = true
      return
    }

    if (current.kind === 'line') {
      setPreview({ type: current.type, points: [current.start, placePoint(world)] })
      return
    }

    if (current.kind === 'freehand') {
      const last = current.points[current.points.length - 1]
      if (Math.hypot(world.x - last.x, world.y - last.y) >= metersPerPixel()) {
        current.points.push(world)
        setPreview({ type: 'frihand', points: current.points.slice() })
      }
    }
  }

  const finishGesture = event => {
    pointers.current.delete(event.pointerId)
    const current = gesture.current
    if (current?.kind === 'pinch') {
      if (pointers.current.size < 2) gesture.current = null
      return
    }
    gesture.current = null
    setPreview(null)
    if (!current || event.type === 'pointercancel') return

    // En flytting ble ett angresteg ved første bevegelse (push), resten var replace.
    if (current.kind === 'move') return

    if (current.kind === 'line') {
      const end = placePoint(toWorld(event.clientX, event.clientY))
      if (Math.hypot(end.x - current.start.x, end.y - current.start.y) < MIN_LINE_PX * metersPerPixel()) {
        setMessage('Dra for å tegne en linje.')
        return
      }
      const points = [current.start, end]
      const element = { id: newElementId(current.type), type: current.type, points, label: current.type === 'maal' ? lengthLabel(points) : '' }
      commit(addElement(historyRef.current.present, element))
      setSelectedId(element.id)
      return
    }

    if (current.kind === 'freehand' && current.points.length >= 2) {
      const points = simplifyPath(current.points, FREEHAND_TOLERANCE_PX * metersPerPixel())
      if (points.length < 2) return
      commit(addElement(historyRef.current.present, { id: newElementId('frihand'), type: 'frihand', points }))
    }
  }

  const handleWheel = event => {
    event.preventDefault()
    zoomAt(event.deltaY > 0 ? 1.15 : 1 / 1.15, toWorld(event.clientX, event.clientY))
  }

  // Hjul-zoom krever passive: false for å kunne hindre siderulling.
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return undefined
    svg.addEventListener('wheel', handleWheel, { passive: false })
    return () => svg.removeEventListener('wheel', handleWheel)
  })

  const doUndo = useCallback(() => applyHistory(undo(historyRef.current)), [applyHistory])
  const doRedo = useCallback(() => applyHistory(redo(historyRef.current)), [applyHistory])
  const deleteSelected = useCallback(() => {
    if (!selectedId) return
    commit(removeElement(historyRef.current.present, selectedId))
    setSelectedId(null)
  }, [commit, selectedId])

  useEffect(() => {
    const onKey = event => {
      const tag = event.target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      const mod = event.ctrlKey || event.metaKey
      if (mod && event.key.toLowerCase() === 'z' && !event.shiftKey) { event.preventDefault(); doUndo() }
      else if (mod && (event.key.toLowerCase() === 'y' || (event.key.toLowerCase() === 'z' && event.shiftKey))) { event.preventDefault(); doRedo() }
      else if (event.key === 'Delete' || event.key === 'Backspace') { if (selectedId) { event.preventDefault(); deleteSelected() } }
      else if (event.key === 'Escape') setSelectedId(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [doUndo, doRedo, deleteSelected, selectedId])

  const draftCount = sketch.elements.filter(element => element.auto === true).length

  const confirmAllDrafts = () => {
    let next = historyRef.current.present
    for (const element of next.elements) if (element.auto === true) next = updateElement(next, element.id, { auto: false })
    commit(next)
    setMessage('Alle utkast er bekreftet.')
  }

  const regenerateDraft = () => {
    const next = onBuildDraft?.(historyRef.current.present)
    if (!next) return
    commit(next)
    setMessage('Autoutkast oppdatert fra registrerte strekk og observasjoner. Manuelle og bekreftede elementer er beholdt.')
    requestAnimationFrame(fitToContent)
  }

  const exportPng = async () => {
    setBusy(true)
    setMessage('')
    try {
      const { dataUrl } = await sketchToPngDataUrl(historyRef.current.present, { widthPx: 2000, showDraft: true, title: exportTitle })
      const link = document.createElement('a')
      link.href = dataUrl
      link.download = `${String(exportTitle).replace(/[^\wæøåÆØÅ.-]+/g, '_') || 'skisse'}.png`
      document.body.appendChild(link)
      link.click()
      link.remove()
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }

  const strokeWidth = view.width / 800
  const gridMinor = 1
  const gridMajor = 5
  const previewColor = { ror: '#1F2937', stikk: '#0EA5E9', pil: '#DC2626', maal: '#6B7280', frihand: '#111827' }

  return (
    <div style={S.wrap}>
      <div style={S.bar(narrow)} role="toolbar" aria-label="Tegneverktøy">
        {TOOLS.map(item => (
          <button key={item.id} type="button" style={S.toolBtn(tool === item.id)} aria-pressed={tool === item.id}
            onClick={() => { setTool(item.id); setMessage('') }}>
            <span style={{ fontSize: 20, lineHeight: 1 }} aria-hidden="true">{item.icon}</span>
            <span>{item.label}</span>
          </button>
        ))}
      </div>

      <div style={S.bar(narrow)}>
        <button type="button" style={S.actionBtn(!canUndo(history))} disabled={!canUndo(history)} onClick={doUndo}>↶ Angre</button>
        <button type="button" style={S.actionBtn(!canRedo(history))} disabled={!canRedo(history)} onClick={doRedo}>↷ Gjør om</button>
        <button type="button" style={S.actionBtn(false)} onClick={() => zoomAt(1 / 1.4)} aria-label="Zoom inn">＋</button>
        <button type="button" style={S.actionBtn(false)} onClick={() => zoomAt(1.4)} aria-label="Zoom ut">－</button>
        <button type="button" style={S.actionBtn(false)} onClick={fitToContent}>Tilpass</button>
        <button type="button" style={S.actionBtn(false)} aria-pressed={snap} onClick={() => setSnap(value => !value)}>
          {snap ? '▦ Rutenett: på' : '▢ Rutenett: av'}
        </button>
        {onBuildDraft && <button type="button" style={S.actionBtn(false)} onClick={regenerateDraft}>⟳ Autoutkast</button>}
        <button type="button" style={S.actionBtn(draftCount === 0)} disabled={draftCount === 0} onClick={confirmAllDrafts}>
          ✓ Bekreft utkast ({draftCount})
        </button>
        <button type="button" style={S.actionBtn(busy, 'primary')} disabled={busy} onClick={exportPng}>
          {busy ? 'Eksporterer…' : '⇩ PNG'}
        </button>
      </div>

      <div style={S.canvasWrap}>
        <svg
          ref={svgRef}
          style={S.svg}
          viewBox={`${view.x} ${view.y} ${view.width} ${view.height}`}
          preserveAspectRatio="xMidYMid meet"
          fontFamily="Helvetica, Arial, sans-serif"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={finishGesture}
          onPointerCancel={finishGesture}
          aria-label="Skisselerret"
          role="img"
        >
          <defs>
            <pattern id="sketch-grid-minor" width={gridMinor} height={gridMinor} patternUnits="userSpaceOnUse">
              <path d={`M ${gridMinor} 0 L 0 0 0 ${gridMinor}`} fill="none" stroke="#EEF0F4" strokeWidth={strokeWidth} />
            </pattern>
            <pattern id="sketch-grid-major" width={gridMajor} height={gridMajor} patternUnits="userSpaceOnUse">
              <rect width={gridMajor} height={gridMajor} fill="url(#sketch-grid-minor)" />
              <path d={`M ${gridMajor} 0 L 0 0 0 ${gridMajor}`} fill="none" stroke="#DADDE4" strokeWidth={strokeWidth * 1.5} />
            </pattern>
          </defs>
          <rect x={view.x} y={view.y} width={view.width} height={view.height} fill="url(#sketch-grid-major)" />
          {/* Innholdet kommer fra vår egen renderer, der all tekst er XML-escapet. */}
          <g dangerouslySetInnerHTML={{ __html: renderDefs() + renderSketchBody(sketch, { showDraft: true }) }} />
          <SelectionOverlay element={selected} strokeWidth={strokeWidth} />
          {preview && (
            <polyline
              points={preview.points.map(point => `${point.x},${point.y}`).join(' ')}
              fill="none" stroke={previewColor[preview.type]} strokeOpacity={0.7}
              strokeWidth={preview.type === 'ror' ? 0.35 : preview.type === 'frihand' ? 0.15 : 0.25}
              strokeLinecap="round" strokeLinejoin="round" pointerEvents="none"
            />
          )}
        </svg>
      </div>

      {/* Panelet har fast høyde, så lerretet ikke endrer størrelse når noe velges. */}
      {selected ? (
        <SelectionPanel
          key={selected.id}
          element={selected}
          onLabel={label => commit(updateElement(historyRef.current.present, selected.id, { label }))}
          onConfirm={() => commit(updateElement(historyRef.current.present, selected.id, { auto: false }))}
          onResetLabel={() => commit(updateElement(historyRef.current.present, selected.id, { labelDx: 0, labelDy: 0 }))}
          onDelete={deleteSelected}
        />
      ) : (
        <div style={{ ...S.panel, color: T.textMuted, fontSize: 14 }}>
          {narrow ? 'Trykk på et element for å endre det.' : 'Velg et element for å endre tekst, bekrefte utkast eller slette. Dra en tekst for å flytte den.'}
        </div>
      )}

      <div style={S.status} aria-live="polite">
        {message || `${sketch.elements.length} elementer · ${draftCount} utkast · to fingre flytter og zoomer`}
      </div>
    </div>
  )
}

function SelectionPanel({ element, onLabel, onConfirm, onResetLabel, onDelete }) {
  const [text, setText] = useState(element.label || '')
  const commitText = () => {
    const trimmed = text.slice(0, 200)
    if (trimmed !== (element.label || '')) onLabel(trimmed)
  }
  const hasLabel = element.type !== 'frihand'
  return (
    <div style={S.panel}>
      <strong style={{ fontFamily: T.fontSans, fontSize: 14, color: T.textPrimary }}>
        {ELEMENT_LABELS[element.type]}{element.auto === true ? ' (utkast)' : ''}
      </strong>
      {hasLabel && (
        <input
          style={S.input}
          value={text}
          maxLength={200}
          placeholder="Tekst på skissen"
          aria-label="Tekst på skissen"
          onChange={event => setText(event.target.value)}
          onBlur={commitText}
          onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur() }}
        />
      )}
      {element.auto === true && <button type="button" style={S.actionBtn(false, 'primary')} onClick={onConfirm}>✓ Bekreft</button>}
      {hasLabel && (element.labelDx || element.labelDy) ? <button type="button" style={S.actionBtn(false)} onClick={onResetLabel}>Tilbakestill tekstplass</button> : null}
      <button type="button" style={S.actionBtn(false, 'danger')} onClick={onDelete}>Slett</button>
    </div>
  )
}
