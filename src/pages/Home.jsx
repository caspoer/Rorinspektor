import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJobs, deleteJob } from '../lib/storage.js'
import { SEVERITY } from '../constants/observations.js'
import { T } from '../theme.js'

export default function Home() {
  const navigate = useNavigate()
  const [jobs, setJobs] = useState([])

  useEffect(() => { setJobs(getJobs()) }, [])

  const handleDelete = (e, id) => {
    e.stopPropagation()
    if (confirm('Slett denne inspeksjonen?')) {
      deleteJob(id)
      setJobs(getJobs())
    }
  }

  const goToJob = (job) => {
    if (job.status === 'ferdig' || (job.obs && job.obs.length > 0)) {
      navigate(`/report/${job.id}`)
    } else {
      navigate(`/analyze/${job.id}`)
    }
  }

  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || '#94A3B8'

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header />
      <div style={{ maxWidth: 680, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Inspeksjoner</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>{jobs.length} jobber lagret lokalt</p>
        </div>

        {jobs.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '64px 0' }}>
            <div style={{ fontSize: 56, marginBottom: 16 }}>🎥</div>
            <div style={{ fontSize: 16, color: T.textBody, marginBottom: 6, fontWeight: 600 }}>Ingen inspeksjoner ennå</div>
            <div style={{ fontSize: 13, color: T.textMuted }}>Trykk på knappen nedenfor for å starte</div>
          </div>
        ) : (
          jobs.map(job => {
            const confirmed = (job.obs || []).filter(o => o.status === 'confirmed')
            const maxGrad = confirmed.length > 0 ? Math.max(...confirmed.map(o => o.grad)) : 0
            const ferdig = job.status === 'ferdig'
            return (
              <div
                key={job.id}
                onClick={() => goToJob(job)}
                style={{
                  background: T.card, border: `1px solid ${ferdig ? T.successBorder : T.border}`,
                  borderLeft: `4px solid ${ferdig ? T.success : T.accent}`,
                  borderRadius: 12, padding: '16px 18px', marginBottom: 10, cursor: 'pointer',
                  boxShadow: T.shadow, transition: 'box-shadow 0.2s, transform 0.1s',
                }}
                onMouseEnter={e => { e.currentTarget.style.boxShadow = T.shadowMd; e.currentTarget.style.transform = 'translateY(-1px)' }}
                onMouseLeave={e => { e.currentTarget.style.boxShadow = T.shadow; e.currentTarget.style.transform = 'none' }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary, marginBottom: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {job.addr || '—'}
                    </div>
                    <div style={{ fontSize: 12, color: T.textMuted, fontFamily: T.font }}>
                      {job.ledId} · {job.rortype} Ø{job.dim}mm · {job.lengde}m
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginLeft: 12 }}>
                    <span style={{
                      fontSize: 10, fontWeight: 700, letterSpacing: '0.08em', padding: '4px 10px', borderRadius: 20,
                      background: ferdig ? T.successLight : T.accentLight,
                      color: ferdig ? T.success : T.accent,
                      border: `1px solid ${ferdig ? T.successBorder : T.accentBorder}`,
                    }}>
                      {ferdig ? 'FULLFØRT' : 'AKTIV'}
                    </span>
                    <button
                      onClick={e => handleDelete(e, job.id)}
                      style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 16, padding: '2px 6px', borderRadius: 4 }}
                    >✕</button>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 12, color: T.textMuted }}>📅 {job.dato}</span>
                  <span style={{ fontSize: 12, color: T.textMuted }}>👤 {job.operatør}</span>
                  {confirmed.length > 0 && (
                    <span style={{ fontSize: 12, fontWeight: 700, color: sevColor(maxGrad) }}>
                      ⚠ {confirmed.length} avvik · maks grad {maxGrad}
                    </span>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      <button
        onClick={() => navigate('/new')}
        style={{
          position: 'fixed', bottom: 80, left: '50%', transform: 'translateX(-50%)',
          width: 'calc(100% - 32px)', maxWidth: 648,
          background: 'linear-gradient(135deg, #1D4ED8, #2563EB)',
          color: '#fff', border: 'none', borderRadius: 14, padding: '18px 24px',
          fontSize: 16, fontWeight: 700, cursor: 'pointer',
          fontFamily: T.fontSans, boxShadow: '0 4px 20px rgba(37,99,235,0.35)',
        }}
      >
        + Ny inspeksjon
      </button>
      <BottomNav />
    </div>
  )
}
