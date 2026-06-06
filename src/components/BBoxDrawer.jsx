import { useRef, useState } from 'react'
import { T } from '../theme.js'

// Modal for å tegne ÉN avgrensningsboks (bounding box) rundt et avvik.
// Returnerer normaliserte koordinater { cx, cy, w, h } (0–1, YOLO-format).
export default function BBoxDrawer({ imageSrc, label, initialBox, onSave, onCancel }) {
  const wrapRef = useRef()
  const [box, setBox] = useState(initialBox || null) // { cx, cy, w, h } normalisert
  const [drag, setDrag] = useState(null)             // { x0, y0, x1, y1 } i piksler

  const rect = () => wrapRef.current?.getBoundingClientRect()

  const pos = (e) => {
    const r = rect()
    const p = e.touches ? e.touches[0] : e
    const x = Math.min(Math.max(p.clientX - r.left, 0), r.width)
    const y = Math.min(Math.max(p.clientY - r.top, 0), r.height)
    return { x, y }
  }

  const start = (e) => {
    e.preventDefault()
    const { x, y } = pos(e)
    setDrag({ x0: x, y0: y, x1: x, y1: y })
  }

  const move = (e) => {
    if (!drag) return
    e.preventDefault()
    const { x, y } = pos(e)
    setDrag(d => ({ ...d, x1: x, y1: y }))
  }

  const end = () => {
    if (!drag) return
    const r = rect()
    const x = Math.min(drag.x0, drag.x1)
    const y = Math.min(drag.y0, drag.y1)
    const w = Math.abs(drag.x1 - drag.x0)
    const h = Math.abs(drag.y1 - drag.y0)
    setDrag(null)
    if (w < 8 || h < 8) return // for liten — ignorer
    setBox({
      cx: (x + w / 2) / r.width,
      cy: (y + h / 2) / r.height,
      w: w / r.width,
      h: h / r.height,
    })
  }

  // Vis enten det aktive draget eller den lagrede boksen, i prosent
  const display = drag
    ? (() => {
        const r = rect() || { width: 1, height: 1 }
        const x = Math.min(drag.x0, drag.x1)
        const y = Math.min(drag.y0, drag.y1)
        return {
          left: `${(x / r.width) * 100}%`, top: `${(y / r.height) * 100}%`,
          width: `${(Math.abs(drag.x1 - drag.x0) / r.width) * 100}%`,
          height: `${(Math.abs(drag.y1 - drag.y0) / r.height) * 100}%`,
        }
      })()
    : box
      ? {
          left: `${(box.cx - box.w / 2) * 100}%`, top: `${(box.cy - box.h / 2) * 100}%`,
          width: `${box.w * 100}%`, height: `${box.h * 100}%`,
        }
      : null

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.7)', zIndex: 1100, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
      <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 20, maxWidth: 560, width: '100%', boxShadow: T.shadowMd }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
          <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Marker området</div>
          <button onClick={onCancel} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
        </div>
        <p style={{ fontSize: 12, color: T.textMuted, margin: '0 0 12px 0' }}>
          {label ? `${label} — ` : ''}Dra en firkant rundt selve avviket. Hele resten av bildet regnes som «normalt».
        </p>

        <div
          ref={wrapRef}
          onMouseDown={start} onMouseMove={move} onMouseUp={end} onMouseLeave={end}
          onTouchStart={start} onTouchMove={move} onTouchEnd={end}
          style={{ position: 'relative', width: '100%', userSelect: 'none', touchAction: 'none', cursor: 'crosshair', borderRadius: 10, overflow: 'hidden', border: `1px solid ${T.border}` }}>
          <img src={imageSrc} alt="" draggable={false} style={{ width: '100%', display: 'block', pointerEvents: 'none' }} />
          {display && (
            <div style={{ position: 'absolute', ...display, border: '2px solid #EF4444', background: 'rgba(239,68,68,0.15)', boxSizing: 'border-box', pointerEvents: 'none' }} />
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
          <button onClick={() => setBox(null)} disabled={!box}
            style={{ flex: 1, padding: '12px', border: `1.5px solid ${T.border}`, borderRadius: 10, background: T.input, color: box ? T.textBody : T.textMuted, fontSize: 13, fontWeight: 700, cursor: box ? 'pointer' : 'not-allowed', fontFamily: T.fontSans }}>
            Fjern boks
          </button>
          <button onClick={() => onSave(box)}
            style={{ flex: 2, padding: '12px', border: 'none', borderRadius: 10, background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            {box ? 'Lagre med boks' : 'Lagre uten boks (helt bilde)'}
          </button>
        </div>
      </div>
    </div>
  )
}
