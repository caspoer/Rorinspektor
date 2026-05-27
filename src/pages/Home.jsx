import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { getJobs, deleteJob } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'

const S = {
  page: { minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" },
  inner: { maxWidth: 680, margin: '0 auto', padding: '24px 16px 100px' },
  card: {
    background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 12,
    padding: '16px 18px', marginBottom: 10, cursor: 'pointer',
    transition: 'border-color 0.2s',
  },
  badge: { fontSize: 9, fontWeight: 700, letterSpacing: '0.1em', padding: '3px 8px', borderRadius: 4 },
  fab: {
    position: 'fixed', bottom: 24, left: '50%', transform: 'translateX(-50%)',
    width: 'calc(100% - 32px)', maxWidth: 648,
    background: 'linear-gradient(135deg, #1D4ED8, #3B82F6)',
    color: '#fff', border: 'none', borderRadius: 14, padding: '18px 24px',
    fontSize: 15, fontWeight: 700, letterSpacing: '0.1em', cursor: 'pointer',
    fontFamily: 'inherit', boxShadow: '0 4px 24px #1D4ED840',
  },
}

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
    <div style={S.page}>
      <Header />
      <div style={S.inner}>
        <div style={{ marginBottom: 24 }}>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>Inspeksjoner</div>
          <div style={{ fontSize: 11, color: '#475569' }}>{jobs.length} jobber lagret lokalt</div>
        </div>

        {jobs.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '64px 0' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>🎥</div>
            <div style={{ fontSize: 14, color: '#475569', marginBottom: 8 }}>Ingen inspeksjoner ennå</div>
            <div style={{ fontSize: 11, color: '#334155' }}>Trykk på knappen nedenfor for å starte</div>
          </div>
        ) : (
          jobs.map(job => {
            const confirmed = (job.obs || []).filter(o => o.status === 'confirmed')
            const maxGrad = confirmed.length > 0 ? Math.max(...confirmed.map(o => o.grad)) : 0
            const ferdig = job.status === 'ferdig'
            return (
              <div
                key={job.id}
                style={{ ...S.card, borderColor: ferdig ? '#064E3B' : '#1E2A3A' }}
                onClick={() => goToJob(job)}
                onMouseEnter={e => e.currentTarget.style.borderColor = '#3B82F6'}
                onMouseLeave={e => e.currentTarget.style.borderColor = ferdig ? '#064E3B' : '#1E2A3A'}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 700, color: '#F1F5F9', marginBottom: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {job.addr || '—'}
                    </div>
                    <div style={{ fontSize: 10, color: '#475569' }}>
                      {job.ledId} · {job.rortype} Ø{job.dim}mm · {job.lengde}m
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginLeft: 12 }}>
                    <span style={{
                      ...S.badge,
                      background: ferdig ? '#064E3B' : '#1E3A5F',
                      color: ferdig ? '#10B981' : '#60A5FA',
                    }}>
                      {ferdig ? 'FULLFØRT' : 'AKTIV'}
                    </span>
                    <button
                      onClick={e => handleDelete(e, job.id)}
                      style={{ background: 'none', border: 'none', color: '#475569', cursor: 'pointer', fontSize: 14, padding: '2px 6px' }}
                    >✕</button>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
                  <div style={{ fontSize: 10, color: '#475569' }}>
                    📅 {job.dato}
                  </div>
                  <div style={{ fontSize: 10, color: '#475569' }}>
                    👤 {job.operatør}
                  </div>
                  {confirmed.length > 0 && (
                    <div style={{ fontSize: 10, fontWeight: 700, color: sevColor(maxGrad) }}>
                      ⚠ {confirmed.length} avvik · maks grad {maxGrad}
                    </div>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      <button style={S.fab} onClick={() => navigate('/new')}>
        + Ny inspeksjon
      </button>
    </div>
  )
}
