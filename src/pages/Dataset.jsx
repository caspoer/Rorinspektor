import { useState, useEffect } from 'react'
import Header from '../components/Header.jsx'
import { getDataset, deleteFromDataset } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'

export default function Dataset() {
  const [entries, setEntries] = useState([])
  const [filter, setFilter] = useState('all')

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

  const handleDelete = (id) => {
    deleteFromDataset(id)
    setEntries(getDataset())
  }

  const counts = OBSERVATIONS.map(o => ({ ...o, count: entries.filter(e => e.observation_type === o.id).length }))
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || '#94A3B8'
  const obsInfo = (type) => OBSERVATIONS.find(o => o.id === type) || { ikon: '◦', farge: '#6B7280' }

  const S = {
    page: { minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" },
    inner: { maxWidth: 960, margin: '0 auto', padding: '24px 16px' },
  }

  return (
    <div style={S.page}>
      <Header back />
      <div style={S.inner}>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 24 }}>
          <div>
            <div style={{ fontSize: 20, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>Treningsdatasett</div>
            <div style={{ fontSize: 11, color: '#475569' }}>{entries.length} verifiserte observasjoner · For YOLO8-trening</div>
          </div>
          <button
            onClick={exportJSON}
            style={{ padding: '10px 18px', border: '1px solid #064E3B', borderRadius: 8, background: 'transparent', color: '#10B981', fontFamily: 'inherit', fontSize: 11, fontWeight: 700, cursor: 'pointer', letterSpacing: '0.08em' }}
          >
            ↓ Eksporter JSON
          </button>
        </div>

        {/* Stats grid */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 8, marginBottom: 24 }}>
          {counts.map(o => (
            <div key={o.id} style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderLeft: `3px solid ${o.farge}`, borderRadius: 8, padding: '10px 12px' }}>
              <div style={{ fontSize: 9, color: '#475569', letterSpacing: '0.1em', marginBottom: 4 }}>{o.ikon} {o.kode}</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: o.farge }}>{o.count}</div>
              <div style={{ fontSize: 9, color: '#475569', marginTop: 2 }}>{o.navn}</div>
            </div>
          ))}
        </div>

        {/* Filter pills */}
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 20 }}>
          {types.map(t => (
            <button key={t} onClick={() => setFilter(t)} style={{
              padding: '6px 14px', borderRadius: 20, fontFamily: 'inherit', fontSize: 10, fontWeight: 700, cursor: 'pointer',
              background: filter === t ? '#1D4ED8' : 'transparent',
              border: `1px solid ${filter === t ? '#3B82F6' : '#1E2A3A'}`,
              color: filter === t ? '#fff' : '#64748B',
            }}>
              {t === 'all' ? `ALLE (${entries.length})` : `${t.toUpperCase()} (${entries.filter(e => e.observation_type === t).length})`}
            </button>
          ))}
        </div>

        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '64px 0' }}>
            <div style={{ fontSize: 40, marginBottom: 12 }}>🗄️</div>
            <div style={{ fontSize: 12, color: '#475569' }}>Ingen data ennå</div>
            <div style={{ fontSize: 10, color: '#334155', marginTop: 6 }}>Bekreft observasjoner i en inspeksjon for å fylle datasettet</div>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
            {filtered.map((entry, i) => {
              const info = obsInfo(entry.observation_type)
              return (
                <div key={entry.id || i} style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, overflow: 'hidden' }}>
                  {entry.image_url ? (
                    <img src={entry.image_url} alt="" style={{ width: '100%', height: 100, objectFit: 'cover' }} />
                  ) : (
                    <div style={{ height: 100, background: '#111827', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 28 }}>📷</div>
                  )}
                  <div style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <span style={{ fontSize: 14, color: info.farge }}>{info.ikon}</span>
                        <span style={{ fontSize: 10, fontWeight: 700, color: '#F1F5F9' }}>{entry.kode || entry.label}</span>
                      </div>
                      <button onClick={() => handleDelete(entry.id)} style={{ background: 'none', border: 'none', color: '#334155', cursor: 'pointer', fontSize: 12 }}>✕</button>
                    </div>
                    <div style={{ fontSize: 9, color: '#64748B', marginBottom: 6, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {entry.description || '—'}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: 9, color: sevColor(entry.severity), fontWeight: 700 }}>Grad {entry.severity}</span>
                      <span style={{ fontSize: 9, color: '#475569' }}>{entry.confidence}%</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
