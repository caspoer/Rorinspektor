import { useState, useEffect } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getDataset, deleteFromDataset } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'
import { T } from '../theme.js'

const YOLO_CLASSES = OBSERVATIONS.map((o, i) => ({ id: i, kode: o.kode, navn: o.navn, ikon: o.ikon, farge: o.farge }))

export default function Dataset() {
  const [entries, setEntries] = useState([])
  const [filter, setFilter] = useState('all')
  const [showClassModal, setShowClassModal] = useState(false)

  useEffect(() => { setEntries(getDataset()) }, [])

  const types = ['all', ...new Set(entries.map(e => e.observation_type).filter(Boolean))]
  const filtered = filter === 'all' ? entries : entries.filter(e => e.observation_type === filter)

  const exportJSON = () => {
    const blob = new Blob([JSON.stringify(filtered, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_dataset_${Date.now()}.json`
    a.click()
  }

  const exportYOLO = () => {
    const lines = filtered.map(entry => {
      const cls = YOLO_CLASSES.find(c => c.kode === entry.kode)
      const classId = cls ? cls.id : 0
      return `${classId} 0.5 0.5 1.0 1.0`
    })
    const blob = new Blob([lines.join('\n')], { type: 'text/plain' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_yolo_labels_${Date.now()}.txt`
    a.click()
  }

  const handleDelete = (id) => {
    deleteFromDataset(id)
    setEntries(getDataset())
  }

  const counts = OBSERVATIONS.map(o => ({ ...o, count: entries.filter(e => e.observation_type === o.id).length }))
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type) => OBSERVATIONS.find(o => o.id === type) || { ikon: '◦', farge: T.textMuted }

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 960, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Treningsdatasett</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>{entries.length} verifiserte observasjoner · For YOLO8-trening</p>
        </div>

        {/* YOLO8 Export section */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px 18px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>YOLO8 EKSPORT</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 12 }}>
            <button onClick={exportJSON}
              style={{ padding: '12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 10, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ Eksporter JSON
            </button>
            <button onClick={exportYOLO}
              style={{ padding: '12px', border: '1.5px solid #DDD6FE', borderRadius: 10, background: '#F5F3FF', color: '#7C3AED', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ YOLO .txt labels
            </button>
          </div>
          <button onClick={() => setShowClassModal(true)}
            style={{ width: '100%', padding: '10px', border: `1px solid ${T.border}`, borderRadius: 8, background: T.bg, color: T.textMuted, fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            📋 Vis klasse-mapping (class_id → WRc kode)
          </button>
        </div>

        {/* Training progress per class */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10 }}>TRENINGSDATASETT PER KLASSE</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 8, marginBottom: 24 }}>
          {counts.map(o => {
            const pct = Math.min(100, Math.round((o.count / 100) * 100))
            return (
              <div key={o.id} style={{ background: T.card, border: `1px solid ${T.border}`, borderLeft: `3px solid ${o.farge}`, borderRadius: 10, padding: '12px 14px', boxShadow: T.shadow }}>
                <div style={{ fontSize: 10, color: T.textMuted, letterSpacing: '0.08em', marginBottom: 4, fontFamily: T.font }}>{o.ikon} {o.kode}</div>
                <div style={{ fontSize: 22, fontWeight: 700, color: o.farge }}>{o.count}</div>
                <div style={{ fontSize: 9, color: T.textMuted, marginBottom: 6 }}>{o.navn}</div>
                <div style={{ background: T.bg, borderRadius: 3, height: 4, overflow: 'hidden' }}>
                  <div style={{ height: '100%', borderRadius: 3, background: o.farge, width: `${pct}%`, transition: 'width 0.3s' }} />
                </div>
                <div style={{ fontSize: 9, color: T.textMuted, marginTop: 3 }}>{o.count}/100 anbefalt</div>
              </div>
            )
          })}
        </div>

        {/* Filter pills */}
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 16 }}>
          {types.map(t => (
            <button key={t} onClick={() => setFilter(t)} style={{
              padding: '6px 14px', borderRadius: 20, fontFamily: T.fontSans, fontSize: 11, fontWeight: 700, cursor: 'pointer',
              background: filter === t ? T.accent : T.card,
              border: `1.5px solid ${filter === t ? T.accent : T.border}`,
              color: filter === t ? '#fff' : T.textMuted,
            }}>
              {t === 'all' ? `Alle (${entries.length})` : `${t.toUpperCase()} (${entries.filter(e => e.observation_type === t).length})`}
            </button>
          ))}
        </div>

        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '64px 0' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>🗄️</div>
            <div style={{ fontSize: 14, color: T.textBody, fontWeight: 600, marginBottom: 6 }}>Ingen data ennå</div>
            <div style={{ fontSize: 12, color: T.textMuted }}>Bekreft observasjoner i en inspeksjon for å fylle datasettet</div>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
            {filtered.map((entry, i) => {
              const info = obsInfo(entry.observation_type)
              return (
                <div key={entry.id || i} style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, overflow: 'hidden', boxShadow: T.shadow }}>
                  {entry.image_url ? (
                    <img src={entry.image_url} alt="" style={{ width: '100%', height: 110, objectFit: 'cover' }} />
                  ) : (
                    <div style={{ height: 110, background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 32, color: T.textMuted }}>📷</div>
                  )}
                  <div style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <span style={{ fontSize: 14 }}>{info.ikon}</span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: T.textPrimary, fontFamily: T.font }}>{entry.kode || entry.label}</span>
                      </div>
                      <button onClick={() => handleDelete(entry.id)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 14, padding: 2 }}>✕</button>
                    </div>
                    <div style={{ fontSize: 11, color: T.textMuted, marginBottom: 6, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {entry.description || '—'}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: 11, color: sevColor(entry.severity), fontWeight: 700 }}>Grad {entry.severity}</span>
                      <span style={{ fontSize: 11, color: T.textMuted, fontFamily: T.font }}>{entry.confidence}%</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Class mapping modal */}
      {showClassModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 24, maxWidth: 420, width: '100%', maxHeight: '80vh', overflowY: 'auto', boxShadow: T.shadowMd }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Klasse-mapping</div>
              <button onClick={() => setShowClassModal(false)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>
            <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 16 }}>class_id brukes i YOLO .txt label-filer</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: `1px solid ${T.border}` }}>
                  {['class_id', 'Kode', 'Navn', 'Antall'].map(h => (
                    <th key={h} style={{ padding: '8px 10px', textAlign: 'left', fontSize: 10, color: T.textLabel, letterSpacing: '0.08em', fontWeight: 700 }}>{h.toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {YOLO_CLASSES.map(c => {
                  const count = entries.filter(e => e.kode === c.kode).length
                  return (
                    <tr key={c.id} style={{ borderBottom: `1px solid ${T.borderLight}` }}>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: T.accent, fontFamily: T.font }}>{c.id}</td>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: c.farge, fontFamily: T.font }}>{c.kode}</td>
                      <td style={{ padding: '8px 10px', color: T.textBody }}><span style={{ marginRight: 4 }}>{c.ikon}</span>{c.navn}</td>
                      <td style={{ padding: '8px 10px', color: count > 0 ? T.success : T.textMuted, fontWeight: count > 0 ? 700 : 400 }}>{count}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <BottomNav />
    </div>
  )
}
