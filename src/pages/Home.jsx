import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import BottomNav from '../components/BottomNav.jsx'
import { getJobs, deleteJob, saveJob } from '../lib/storage.js'
import { T } from '../theme.js'

const BLUE = '#1565C0'
const BLUE_DARK = '#0D47A1'

function formatDate(dateStr) {
  if (!dateStr) return ''
  try {
    const d = new Date(dateStr)
    return d.toLocaleDateString('nb-NO', { weekday: 'short', day: 'numeric', month: 'short' })
  } catch { return dateStr }
}

function StatusBadge({ status }) {
  const cfg = {
    sendt:    { bg: '#1B5E20', color: '#fff', label: 'SENDT' },
    fullfort: { bg: '#2E7D32', color: '#fff', label: 'FULLFØRT' },
    aktiv:    { bg: '#E3F2FD', color: '#1565C0', label: 'PÅBEGYNT' },
  }[status] || { bg: '#E0E0E0', color: '#555', label: status?.toUpperCase() || 'AKTIV' }
  return (
    <span style={{
      background: cfg.bg, color: cfg.color,
      fontSize: 11, fontWeight: 700, letterSpacing: '0.06em',
      padding: '5px 12px', borderRadius: 4,
      display: 'inline-block', minWidth: 70, textAlign: 'center',
    }}>{cfg.label}</span>
  )
}

function ThreeDotMenu({ job, onDelete, onMarkSent }) {
  const [open, setOpen] = useState(false)
  const ref = useRef()
  useEffect(() => {
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <button
        onClick={e => { e.stopPropagation(); setOpen(v => !v) }}
        style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 20, color: '#757575', padding: '4px 8px', lineHeight: 1 }}
      >⋮</button>
      {open && (
        <div style={{
          position: 'absolute', right: 0, top: '100%', zIndex: 200,
          background: '#fff', borderRadius: 8, boxShadow: '0 4px 16px rgba(0,0,0,0.15)',
          minWidth: 180, overflow: 'hidden',
        }}>
          {[
            job.status !== 'sendt' && { label: '✓ Merk som sendt', action: () => { onMarkSent(); setOpen(false) } },
            { label: '🗑 Slett oppdrag', action: () => { onDelete(); setOpen(false) }, danger: true },
          ].filter(Boolean).map(item => (
            <button key={item.label} onClick={item.action}
              style={{ display: 'block', width: '100%', padding: '13px 16px', textAlign: 'left', background: 'none', border: 'none', cursor: 'pointer', fontSize: 14, color: item.danger ? '#C62828' : '#212121', fontFamily: T.fontSans }}>
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function Home() {
  const navigate = useNavigate()
  const [jobs, setJobs] = useState([])
  const [tab, setTab] = useState('aktiv')

  const reload = () => setJobs(getJobs())
  useEffect(() => { reload() }, [])

  const handleDelete = (id) => {
    if (confirm('Slett dette oppdraget?')) { deleteJob(id); reload() }
  }
  const handleMarkSent = (job) => {
    saveJob({ ...job, status: 'sendt' }); reload()
  }

  const filtered = jobs.filter(j =>
    tab === 'aktiv' ? (j.status === 'aktiv') : (j.status === 'fullfort' || j.status === 'sendt')
  )

  return (
    <div style={{ minHeight: '100vh', background: '#F5F5F5', fontFamily: T.fontSans }}>

      {/* Blue header */}
      <div style={{ background: `linear-gradient(135deg, ${BLUE}, ${BLUE_DARK})`, color: '#fff', paddingTop: 'env(safe-area-inset-top, 0px)' }}>
        <div style={{ display: 'flex', alignItems: 'center', padding: '14px 16px 0', gap: 12 }}>
          <div style={{ width: 40, height: 40, borderRadius: 20, background: 'rgba(255,255,255,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 20 }}>👤</div>
          <h1 style={{ fontSize: 24, fontWeight: 700, flex: 1, margin: 0 }}>Oppdrag</h1>
          <button onClick={reload} style={{ background: 'none', border: 'none', color: 'rgba(255,255,255,0.85)', fontSize: 20, cursor: 'pointer', padding: 4 }}>↻</button>
        </div>
        {/* Tabs */}
        <div style={{ display: 'flex', padding: '0 16px', marginTop: 10, gap: 4 }}>
          {[['aktiv', 'PÅBEGYNT'], ['fullfort', 'FULLFØRT']].map(([key, label]) => (
            <button key={key} onClick={() => setTab(key)}
              style={{
                background: 'none', border: 'none', color: tab === key ? '#fff' : 'rgba(255,255,255,0.6)',
                fontSize: 13, fontWeight: 700, letterSpacing: '0.06em', padding: '10px 16px',
                cursor: 'pointer', fontFamily: T.fontSans,
                borderBottom: tab === key ? '3px solid #FFCA28' : '3px solid transparent',
                transition: 'all 0.15s',
              }}>{label}</button>
          ))}
        </div>
      </div>

      {/* Column headers */}
      {filtered.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 100px 90px 90px 36px', gap: 8, padding: '8px 16px', background: '#FAFAFA', borderBottom: '1px solid #E0E0E0' }}>
          {['ADRESSE', 'DATO', 'ID', 'STATUS', ''].map((h, i) => (
            <span key={i} style={{ fontSize: 10, fontWeight: 700, color: '#9E9E9E', letterSpacing: '0.08em' }}>{h}</span>
          ))}
        </div>
      )}

      {/* Job rows */}
      <div style={{ paddingBottom: 100 }}>
        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '80px 32px' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>📋</div>
            <div style={{ fontSize: 16, fontWeight: 600, color: '#424242', marginBottom: 8 }}>
              {tab === 'aktiv' ? 'Ingen påbegynte oppdrag' : 'Ingen fullførte oppdrag'}
            </div>
            <div style={{ fontSize: 13, color: '#757575' }}>
              {tab === 'aktiv' ? 'Trykk + for å starte et nytt oppdrag' : 'Fullfør et oppdrag for å se det her'}
            </div>
          </div>
        ) : (
          filtered.map((job, i) => {
            const city = job.addr?.split(',').slice(-1)[0]?.trim() || ''
            const street = job.addr?.split(',')[0] || '—'
            return (
              <div
                key={job.id}
                onClick={() => navigate(`/job/${job.id}`)}
                style={{
                  display: 'grid', gridTemplateColumns: '1fr 100px 90px 90px 36px',
                  alignItems: 'center', gap: 8,
                  padding: '13px 16px', cursor: 'pointer',
                  background: '#fff', borderBottom: '1px solid #F0F0F0',
                  transition: 'background 0.1s',
                }}
                onMouseEnter={e => e.currentTarget.style.background = '#F3F8FF'}
                onMouseLeave={e => e.currentTarget.style.background = '#fff'}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ fontSize: 18, flexShrink: 0 }}>🎯</span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 14, fontWeight: 600, color: '#212121', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{street}</div>
                      {city && <div style={{ fontSize: 12, color: '#757575' }}>{city}</div>}
                    </div>
                  </div>
                </div>
                <div style={{ fontSize: 12, color: '#424242' }}>{formatDate(job.dato)}</div>
                <div style={{ fontSize: 12, color: '#424242', fontFamily: T.font }}>#{job.oppdragNr || job.id?.slice(-4)}</div>
                <div><StatusBadge status={job.status} /></div>
                <ThreeDotMenu job={job} onDelete={() => handleDelete(job.id)} onMarkSent={() => handleMarkSent(job)} />
              </div>
            )
          })
        )}
      </div>

      {/* Orange FAB */}
      <button
        onClick={() => navigate('/new')}
        style={{
          position: 'fixed', bottom: 80, right: 20,
          width: 56, height: 56, borderRadius: 28,
          background: '#F57C00', color: '#fff', border: 'none',
          fontSize: 28, fontWeight: 300, cursor: 'pointer',
          boxShadow: '0 4px 12px rgba(245,124,0,0.5)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          zIndex: 100,
        }}
      >+</button>

      <BottomNav />
    </div>
  )
}
