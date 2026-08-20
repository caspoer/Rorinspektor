import { useRef, useState } from 'react'
import { T } from '../theme.js'

const DEFAULT_COLOR = '#EF4444'

function boxStyle(box) {
  return {
    left: `${(box.cx - box.w / 2) * 100}%`,
    top: `${(box.cy - box.h / 2) * 100}%`,
    width: `${box.w * 100}%`,
    height: `${box.h * 100}%`,
  }
}

// Tegner én eller flere YOLO-bokser. Standardgrensesnittet returnerer fortsatt
// én boks/null, mens multiple=true returnerer en liste med bokser.
export default function BBoxDrawer({
  imageSrc,
  label,
  instructions,
  initialBox,
  initialBoxes,
  multiple = false,
  maxBoxes = 1,
  requiredBoxes = multiple ? maxBoxes : 0,
  boxColor = DEFAULT_COLOR,
  onSave,
  onCancel,
}) {
  const wrapRef = useRef()
  const seedBoxes = multiple
    ? (Array.isArray(initialBoxes) ? initialBoxes : [])
    : (initialBox ? [initialBox] : [])
  const [boxes, setBoxes] = useState(seedBoxes)
  const [drag, setDrag] = useState(null)
  const [feedback, setFeedback] = useState('')

  const rect = () => wrapRef.current?.getBoundingClientRect()

  const pos = (event) => {
    const bounds = rect()
    const point = event.touches ? event.touches[0] : event
    const x = Math.min(Math.max(point.clientX - bounds.left, 0), bounds.width)
    const y = Math.min(Math.max(point.clientY - bounds.top, 0), bounds.height)
    return { x, y }
  }

  const start = (event) => {
    event.preventDefault()
    if (multiple && boxes.length >= maxBoxes) {
      setFeedback(`Maksimalt ${maxBoxes} bokser. Fjern en boks før du tegner på nytt.`)
      return
    }
    const { x, y } = pos(event)
    setFeedback('')
    const bounds = rect()
    setDrag({ x0: x, y0: y, x1: x, y1: y, width: bounds.width, height: bounds.height })
  }

  const move = (event) => {
    if (!drag) return
    event.preventDefault()
    const { x, y } = pos(event)
    setDrag(current => ({ ...current, x1: x, y1: y }))
  }

  const end = () => {
    if (!drag) return
    const bounds = rect()
    const x = Math.min(drag.x0, drag.x1)
    const y = Math.min(drag.y0, drag.y1)
    const width = Math.abs(drag.x1 - drag.x0)
    const height = Math.abs(drag.y1 - drag.y0)
    setDrag(null)
    if (width < 8 || height < 8) {
      setFeedback('Boksen ble for liten. Tegn den på nytt.')
      return
    }
    const next = {
      cx: (x + width / 2) / bounds.width,
      cy: (y + height / 2) / bounds.height,
      w: width / bounds.width,
      h: height / bounds.height,
    }
    setBoxes(current => multiple ? [...current, next] : [next])
  }

  const dragStyle = drag
    ? {
        left: `${(Math.min(drag.x0, drag.x1) / drag.width) * 100}%`,
        top: `${(Math.min(drag.y0, drag.y1) / drag.height) * 100}%`,
        width: `${(Math.abs(drag.x1 - drag.x0) / drag.width) * 100}%`,
        height: `${(Math.abs(drag.y1 - drag.y0) / drag.height) * 100}%`,
      }
    : null

  const removeBox = (index) => {
    setBoxes(current => current.filter((_, boxIndex) => boxIndex !== index))
    setFeedback('')
  }

  const canSave = !multiple || boxes.length === requiredBoxes
  const saveLabel = multiple
    ? `Bruk ${boxes.length}/${requiredBoxes} bokser`
    : boxes.length ? 'Lagre med boks' : 'Lagre uten boks (helt bilde)'

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.78)', zIndex: 1100, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
      <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 20, maxWidth: 760, width: '100%', maxHeight: '94vh', overflowY: 'auto', boxShadow: T.shadowMd }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
          <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Marker området</div>
          <button onClick={onCancel} aria-label="Lukk" style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
        </div>
        <p style={{ fontSize: 12, color: T.textMuted, margin: '0 0 12px 0', lineHeight: 1.5 }}>
          {label ? `${label} — ` : ''}{instructions || 'Dra en firkant rundt selve avviket. Hele resten av bildet regnes som «normalt».'}
        </p>

        <div
          ref={wrapRef}
          onMouseDown={start}
          onMouseMove={move}
          onMouseUp={end}
          onMouseLeave={end}
          onTouchStart={start}
          onTouchMove={move}
          onTouchEnd={end}
          style={{ position: 'relative', width: '100%', userSelect: 'none', touchAction: 'none', cursor: 'crosshair', borderRadius: 10, overflow: 'hidden', border: `1px solid ${T.border}`, background: '#05070A' }}
        >
          <img src={imageSrc} alt="Bilde som skal annoteres" draggable={false} style={{ width: '100%', display: 'block', pointerEvents: 'none' }} />
          {boxes.map((box, index) => (
            <div key={`${index}-${box.cx}-${box.cy}`} style={{ position: 'absolute', ...boxStyle(box), border: `3px solid ${boxColor}`, background: `${boxColor}22`, boxSizing: 'border-box', pointerEvents: 'none' }}>
              <span style={{ position: 'absolute', left: -2, top: -24, minWidth: 22, height: 22, padding: '0 5px', display: 'flex', alignItems: 'center', justifyContent: 'center', borderRadius: 5, background: boxColor, color: '#fff', fontSize: 11, fontWeight: 800 }}>
                {index + 1}
              </span>
            </div>
          ))}
          {dragStyle && <div style={{ position: 'absolute', ...dragStyle, border: `2px dashed ${boxColor}`, background: `${boxColor}18`, boxSizing: 'border-box', pointerEvents: 'none' }} />}
        </div>

        {multiple && (
          <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {boxes.map((box, index) => (
              <button key={index} onClick={() => removeBox(index)} style={{ padding: '7px 10px', border: `1px solid ${T.dangerBorder}`, borderRadius: 8, background: T.dangerLight, color: T.danger, cursor: 'pointer', fontSize: 11, fontWeight: 700 }}>
                Fjern boks {index + 1} · {box.cx.toFixed(3)}, {box.cy.toFixed(3)}
              </button>
            ))}
            {boxes.length === 0 && <span style={{ fontSize: 11, color: T.textMuted }}>Ingen bokser tegnet ennå.</span>}
          </div>
        )}

        {(feedback || (multiple && boxes.length !== requiredBoxes)) && (
          <div style={{ marginTop: 10, padding: '8px 10px', borderRadius: 8, background: feedback ? T.warningLight : T.accentLight, color: feedback ? T.warning : T.accent, fontSize: 11, fontWeight: 650 }}>
            {feedback || `Denne beslutningen krever nøyaktig ${requiredBoxes} ${requiredBoxes === 1 ? 'boks' : 'bokser'}.`}
          </div>
        )}

        <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
          <button onClick={() => { setBoxes([]); setFeedback('') }} disabled={boxes.length === 0}
            style={{ flex: 1, padding: '12px', border: `1.5px solid ${T.border}`, borderRadius: 10, background: T.input, color: boxes.length ? T.textBody : T.textMuted, fontSize: 13, fontWeight: 700, cursor: boxes.length ? 'pointer' : 'not-allowed', fontFamily: T.fontSans }}>
            Fjern alle
          </button>
          <button onClick={() => onSave(multiple ? boxes : (boxes[0] || null))} disabled={!canSave}
            style={{ flex: 2, padding: '12px', border: 'none', borderRadius: 10, background: canSave ? 'linear-gradient(135deg,#1D4ED8,#2563EB)' : T.border, color: canSave ? '#fff' : T.textMuted, fontSize: 14, fontWeight: 700, cursor: canSave ? 'pointer' : 'not-allowed', fontFamily: T.fontSans }}>
            {saveLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
