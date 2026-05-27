import { useState, useEffect, useCallback } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { getJob, saveJob, saveToDataset } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER } from '../constants/observations.js'

export default function Review() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [job] = useState(() => getJob(id))
  const [findings, setFindings] = useState([])
  const [idx, setIdx] = useState(0)
  const [editGrad, setEditGrad] = useState(null)
  const [editKlokke, setEditKlokke] = useState(null)
  const [editMerknad, setEditMerknad] = useState('')
  const [done, setDone] = useState(false)

  useEffect(() => {
    const raw = sessionStorage.getItem(`findings_${id}`)
    if (raw) {
      const parsed = JSON.parse(raw)
      setFindings(parsed.map(f => ({ ...f, status: 'pending' })))
    }
  }, [id])

  useEffect(() => {
    if (findings[idx]) {
      setEditGrad(findings[idx].grad)
      setEditKlokke(findings[idx].klokke || '12')
      setEditMerknad(findings[idx].merknad || '')
    }
  }, [idx, findings])

  const current = findings[idx]
  const obs = current ? OBSERVATIONS.find(o => o.id === current.type || o.kode === current.kode) : null

  const confirm = useCallback(() => {
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], status: 'confirmed', grad: editGrad, klokke: editKlokke, merknad: editMerknad }
      return next
    })
    if (idx < findings.length - 1) setIdx(i => i + 1)
    else finishReview()
  }, [idx, findings, editGrad, editKlokke, editMerknad])

  const reject = useCallback(() => {
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], status: 'rejected' }
      return next
    })
    if (idx < findings.length - 1) setIdx(i => i + 1)
    else finishReview()
  }, [idx, findings])

  const finishReview = () => {
    setDone(true)
  }

  useEffect(() => {
    if (!done) return
    const confirmed = findings.filter(f => f.status === 'confirmed')
    const updatedJob = { ...job, obs: confirmed }
    saveJob(updatedJob)
    confirmed.forEach(f => {
      saveToDataset({
        image_url: f.frameBase64 ? `data:image/jpeg;base64,${f.frameBase64}` : '',
        observation_type: f.type,
        kode: f.kode,
        label: f.navn,
        description: f.merknad,
        severity: f.grad,
        position: `kl. ${f.klokke}`,
        confidence: f.confidence,
        rortype: job.rortype,
        dimensjon: job.dim,
        source_file: job.ledId,
        verified: true,
      })
    })
    sessionStorage.removeItem(`findings_${id}`)
    navigate(`/report/${id}`)
  }, [done])

  useEffect(() => {
    const handler = (e) => {
      if (findings.length === 0) return
      if (e.key === 'Enter') confirm()
      else if (e.key === 'Backspace' || e.key === 'Delete') reject()
      else if (e.key === 'ArrowLeft' && idx > 0) setIdx(i => i - 1)
      else if (e.key === 'ArrowRight' && idx < findings.length - 1) setIdx(i => i + 1)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [confirm, reject, idx, findings.length])

  if (!job) return <div style={{ padding: 40, color: '#EF4444' }}>Jobb ikke funnet</div>

  if (findings.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" }}>
        <Header back />
        <div style={{ maxWidth: 560, margin: '0 auto', padding: '60px 16px', textAlign: 'center' }}>
          <div style={{ fontSize: 48, marginBottom: 16 }}>✅</div>
          <div style={{ fontSize: 15, color: '#10B981', marginBottom: 8 }}>Ingen avvik funnet</div>
          <div style={{ fontSize: 11, color: '#475569', marginBottom: 32 }}>Claude fant ingen registrerbare avvik i videoen</div>
          <button
            onClick={() => { saveJob({ ...job, obs: [] }); navigate(`/report/${id}`) }}
            style={{ padding: '16px 32px', background: 'linear-gradient(135deg,#1D4ED8,#3B82F6)', color: '#fff', border: 'none', borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}
          >
            Se rapport →
          </button>
        </div>
      </div>
    )
  }

  const confirmed = findings.filter(f => f.status === 'confirmed').length
  const rejected = findings.filter(f => f.status === 'rejected').length
  const remaining = findings.length - confirmed - rejected
  const sevColor = SEVERITY.find(s => s.grad === editGrad)?.farge || '#94A3B8'

  return (
    <div style={{ minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '20px 16px 120px' }}>

        {/* Progress bar */}
        <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '12px 16px', marginBottom: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <span style={{ fontSize: 11, color: '#94A3B8' }}>
              Funn {idx + 1} av {findings.length}
            </span>
            <span style={{ fontSize: 10, color: '#475569' }}>
              ✓ {confirmed} · ✕ {rejected} · ⬜ {remaining} igjen
            </span>
          </div>
          <div style={{ background: '#111827', borderRadius: 4, height: 6, overflow: 'hidden' }}>
            <div style={{ height: '100%', borderRadius: 4, background: '#10B981', width: `${((confirmed + rejected) / findings.length) * 100}%`, transition: 'width 0.3s' }} />
          </div>
        </div>

        {/* Finding card */}
        {current && (
          <div style={{ background: '#0D1220', border: `1px solid ${obs?.farge || '#1E2A3A'}40`, borderLeft: `4px solid ${obs?.farge || '#3B82F6'}`, borderRadius: 12, overflow: 'hidden', marginBottom: 20 }}>

            {/* Frame image */}
            {current.frameBase64 && (
              <img
                src={`data:image/jpeg;base64,${current.frameBase64}`}
                alt="Frame"
                style={{ width: '100%', maxHeight: 200, objectFit: 'cover' }}
              />
            )}

            <div style={{ padding: '16px 18px' }}>
              {/* Type + code */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                <span style={{ fontSize: 22 }}>{obs?.ikon || '◦'}</span>
                <div>
                  <div style={{ fontSize: 14, fontWeight: 700, color: '#F1F5F9' }}>{current.navn}</div>
                  <div style={{ fontSize: 10, color: obs?.farge || '#94A3B8', fontWeight: 700 }}>
                    {current.kode} · {current.avstand}m · AI: {current.confidence}%
                  </div>
                </div>
              </div>

              {/* Edit: Grad */}
              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: 10, color: '#64748B', letterSpacing: '0.1em', marginBottom: 6 }}>ALVORLIGHETSGRAD</div>
                <div style={{ display: 'flex', gap: 6 }}>
                  {SEVERITY.map(s => (
                    <button
                      key={s.grad}
                      onClick={() => setEditGrad(s.grad)}
                      style={{
                        flex: 1, padding: '10px 4px', border: `2px solid ${editGrad === s.grad ? s.farge : '#1E2A3A'}`,
                        borderRadius: 8, background: editGrad === s.grad ? s.farge + '20' : 'transparent',
                        color: editGrad === s.grad ? s.farge : '#475569',
                        fontFamily: 'inherit', fontSize: 11, fontWeight: 700, cursor: 'pointer',
                      }}
                    >
                      {s.grad}
                    </button>
                  ))}
                </div>
                <div style={{ fontSize: 10, color: sevColor, marginTop: 4 }}>{SEVERITY.find(s => s.grad === editGrad)?.label}</div>
              </div>

              {/* Edit: Klokke */}
              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: 10, color: '#64748B', letterSpacing: '0.1em', marginBottom: 6 }}>KLOKKESTILLING</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                  {KLOKKE_POSISJONER.map(k => (
                    <button
                      key={k}
                      onClick={() => setEditKlokke(k)}
                      style={{
                        width: 36, height: 36, border: `1px solid ${editKlokke === k ? '#3B82F6' : '#1E2A3A'}`,
                        borderRadius: 6, background: editKlokke === k ? '#1D4ED820' : 'transparent',
                        color: editKlokke === k ? '#60A5FA' : '#475569',
                        fontFamily: 'inherit', fontSize: 11, fontWeight: 700, cursor: 'pointer',
                      }}
                    >
                      {k}
                    </button>
                  ))}
                </div>
              </div>

              {/* Edit: Merknad */}
              <div style={{ marginBottom: 8 }}>
                <div style={{ fontSize: 10, color: '#64748B', letterSpacing: '0.1em', marginBottom: 6 }}>MERKNAD</div>
                <textarea
                  value={editMerknad}
                  onChange={e => setEditMerknad(e.target.value)}
                  rows={2}
                  style={{
                    width: '100%', background: '#111827', border: '1px solid #1E2A3A',
                    borderRadius: 8, color: '#E2E8F0', fontSize: 12, padding: '10px 12px',
                    fontFamily: 'inherit', resize: 'none', outline: 'none', boxSizing: 'border-box',
                  }}
                  placeholder="Valgfri merknad..."
                />
              </div>
            </div>
          </div>
        )}

        {/* Keyboard hint */}
        <div style={{ fontSize: 10, color: '#334155', textAlign: 'center', marginBottom: 16 }}>
          Snarvei: Enter = bekreft · Backspace = avvis · ← → = naviger
        </div>
      </div>

      {/* Fixed action buttons */}
      <div style={{
        position: 'fixed', bottom: 0, left: 0, right: 0,
        background: '#0D1220', borderTop: '1px solid #1E2A3A',
        padding: '16px', display: 'flex', gap: 12,
        maxWidth: 560, margin: '0 auto',
      }}>
        <button
          onClick={reject}
          style={{
            flex: 1, padding: '18px', border: '2px solid #EF4444',
            borderRadius: 12, background: 'transparent', color: '#EF4444',
            fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit',
          }}
        >
          ✕ Avvis
        </button>
        <button
          onClick={confirm}
          style={{
            flex: 2, padding: '18px', border: 'none',
            borderRadius: 12, background: 'linear-gradient(135deg, #065F46, #10B981)',
            color: '#fff', fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit',
          }}
        >
          ✓ Bekreft
        </button>
      </div>
    </div>
  )
}
