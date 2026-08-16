import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import BottomNav from '../components/BottomNav.jsx'
import Icon from '../components/Icon.jsx'
import { getJobs, deleteJob, saveJob } from '../lib/storage.js'
import { T } from '../theme.js'

function formatDate(dateStr) {
  if (!dateStr) return ''
  try {
    const d = new Date(dateStr)
    return d.toLocaleDateString('nb-NO', { weekday: 'short', day: 'numeric', month: 'short' })
  } catch { return dateStr }
}

function StatusBadge({ status }) {
  const cfg = {
    sendt:    { bg: T.accentDark, color: '#fff', label: 'SENDT' },
    fullfort: { bg: T.success, color: '#fff', label: 'FULLFØRT' },
    aktiv:    { bg: T.accentLight, color: T.accent, label: 'PÅBEGYNT' },
  }[status] || { bg: T.borderLight, color: T.textMuted, label: status?.toUpperCase() || 'AKTIV' }
  return (
    <span style={{
      background: cfg.bg, color: cfg.color,
      fontSize: 10.5, fontWeight: 700, letterSpacing: '0.06em',
      padding: '5px 11px', borderRadius: 4,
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
        style={{ background: 'none', border: 'none', cursor: 'pointer', color: T.textMuted, padding: '4px 6px', display: 'flex' }}
      ><Icon name="more" size={18} /></button>
      {open && (
        <div style={{
          position: 'absolute', right: 0, top: '100%', zIndex: 200,
          background: T.card, border: `1px solid ${T.border}`, borderRadius: 8, boxShadow: T.shadowMd,
          minWidth: 190, overflow: 'hidden',
        }}>
          {[
            job.status !== 'sendt' && { label: 'Merk som sendt', icon: 'check', action: () => { onMarkSent(); setOpen(false) } },
            { label: 'Slett oppdrag', icon: 'trash', action: () => { onDelete(); setOpen(false) }, danger: true },
          ].filter(Boolean).map(item => (
            <button key={item.label} onClick={item.action}
              style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', padding: '12px 15px', textAlign: 'left', background: 'none', border: 'none', cursor: 'pointer', fontSize: 13.5, color: item.danger ? T.danger : T.textBody, fontFamily: T.fontSans }}>
              <Icon name={item.icon} size={15} />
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
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>

      {/* Header — dark brand chrome, consistent with rest of app */}
      <div style={{ background: T.dark, color: T.darkText, paddingTop: 'env(safe-area-inset-top, 0px)', borderBottom: `1px solid ${T.darkBorder}` }}>
        <div style={{ display: 'flex', alignItems: 'center', padding: '16px 20px 0', gap: 12 }}>
          <div style={{
            width: 34, height: 34, borderRadius: 8,
            background: 'linear-gradient(135deg, #4548B8, #2D2F82)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 16, color: '#E4E5F9',
          }}>⬡</div>
          <h1 style={{ fontSize: 19, fontWeight: 700, flex: 1, margin: 0, letterSpacing: '0.02em' }}>Oppdrag</h1>
          <button onClick={reload} style={{ background: 'none', border: 'none', color: T.darkMuted, cursor: 'pointer', padding: 4, display: 'flex' }}>
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 11A8 8 0 1 0 18.6 16M20 5v6h-6" />
            </svg>
          </button>
        </div>
        {/* Tabs */}
        <div style={{ display: 'flex', padding: '0 20px', marginTop: 14, gap: 4 }}>
          {[['aktiv', 'PÅBEGYNT'], ['fullfort', 'FULLFØRT']].map(([key, label]) => (
            <button key={key} onClick={() => setTab(key)}
              style={{
                background: 'none', border: 'none', color: tab === key ? T.darkText : T.darkMuted,
                fontSize: 12.5, fontWeight: 700, letterSpacing: '0.07em', padding: '10px 14px',
                cursor: 'pointer', fontFamily: T.fontSans,
                borderBottom: tab === key ? '2.5px solid #6467CC' : '2.5px solid transparent',
                transition: 'all 0.15s',
              }}>{label}</button>
          ))}
        </div>
      </div>

      {/* Column headers */}
      {filtered.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 100px 90px 90px 36px', gap: 8, padding: '9px 20px', background: T.card, borderBottom: `1px solid ${T.borderLight}` }}>
          {['ADRESSE', 'DATO', 'ID', 'STATUS', ''].map((h, i) => (
            <span key={i} style={{ fontSize: 10, fontWeight: 700, color: T.textMuted, letterSpacing: '0.08em' }}>{h}</span>
          ))}
        </div>
      )}

      {/* Job rows */}
      <div style={{ paddingBottom: 100 }}>
        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '90px 32px' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 18, color: T.textMuted }}>
              <Icon name="document" size={40} strokeWidth={1.4} />
            </div>
            <div style={{ fontSize: 15, fontWeight: 600, color: T.textBody, marginBottom: 6 }}>
              {tab === 'aktiv' ? 'Ingen påbegynte oppdrag' : 'Ingen fullførte oppdrag'}
            </div>
            <div style={{ fontSize: 13, color: T.textMuted }}>
              {tab === 'aktiv' ? 'Trykk + for å starte et nytt oppdrag' : 'Fullfør et oppdrag for å se det her'}
            </div>
          </div>
        ) : (
          filtered.map((job) => {
            const city = job.addr?.split(',').slice(-1)[0]?.trim() || ''
            const street = job.addr?.split(',')[0] || '—'
            return (
              <div
                key={job.id}
                onClick={() => navigate(`/job/${job.id}`)}
                style={{
                  display: 'grid', gridTemplateColumns: '1fr 100px 90px 90px 36px',
                  alignItems: 'center', gap: 8,
                  padding: '14px 20px', cursor: 'pointer',
                  background: T.card, borderBottom: `1px solid ${T.borderLight}`,
                  transition: 'background 0.1s',
                }}
                onMouseEnter={e => e.currentTarget.style.background = T.accentLight}
                onMouseLeave={e => e.currentTarget.style.background = T.card}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ color: T.accent, flexShrink: 0, display: 'flex' }}><Icon name="target" size={17} /></span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 14, fontWeight: 600, color: T.textPrimary, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{street}</div>
                      {city && <div style={{ fontSize: 12, color: T.textMuted }}>{city}</div>}
                    </div>
                  </div>
                </div>
                <div style={{ fontSize: 12, color: T.textBody }}>{formatDate(job.dato)}</div>
                <div style={{ fontSize: 12, color: T.textBody, fontFamily: T.font }}>#{job.oppdragNr || job.id?.slice(-4)}</div>
                <div><StatusBadge status={job.status} /></div>
                <ThreeDotMenu job={job} onDelete={() => handleDelete(job.id)} onMarkSent={() => handleMarkSent(job)} />
              </div>
            )
          })
        )}
      </div>

      {/* FAB */}
      <button
        onClick={() => navigate('/new')}
        style={{
          position: 'fixed', bottom: 80, right: 20,
          width: 54, height: 54, borderRadius: 27,
          background: T.accent, color: '#fff', border: 'none',
          cursor: 'pointer',
          boxShadow: '0 6px 18px rgba(51,54,155,0.38)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          zIndex: 100,
        }}
      ><Icon name="plus" size={24} strokeWidth={2} /></button>

      <BottomNav />
    </div>
  )
}
