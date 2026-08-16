import { useState, useEffect, useCallback } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob, saveSegment, saveToDataset } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER } from '../constants/observations.js'
import { T } from '../theme.js'

export default function Review() {
  const { id, jobId, segId } = useParams()
  const navigate = useNavigate()

  const actualJobId = jobId || id
  const findingsKey = segId ? `findings_${actualJobId}_${segId}` : `findings_${actualJobId}`
  const reportPath = `/report/${actualJobId}`

  const [job] = useState(() => getJob(actualJobId))
  const [findings, setFindings] = useState([])
  const [idx, setIdx] = useState(0)
  const [editGrad, setEditGrad] = useState(null)
  const [editKlokke, setEditKlokke] = useState(null)
  const [editMerknad, setEditMerknad] = useState('')
  const [done, setDone] = useState(false)

  const seg = segId ? (job?.segmenter || []).find(s => s.id === segId) : null

  useEffect(() => {
    const raw = sessionStorage.getItem(findingsKey)
    if (raw) setFindings(JSON.parse(raw).map(f => ({ ...f, status: 'pending' })))
  }, [findingsKey])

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
      const f = next[idx]
      const o = OBSERVATIONS.find(x => x.id === f.type || x.kode === f.kode)
      next[idx] = { ...f, status: 'confirmed', grad: o?.info ? 0 : editGrad, klokke: editKlokke, merknad: editMerknad }
      return next
    })
    if (idx < findings.length - 1) setIdx(i => i + 1)
    else setDone(true)
  }, [idx, findings.length, editGrad, editKlokke, editMerknad])

  const reject = useCallback(() => {
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], status: 'rejected' }
      return next
    })
    if (idx < findings.length - 1) setIdx(i => i + 1)
    else setDone(true)
  }, [idx, findings.length])

  const markNormal = useCallback(() => {
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], status: 'normal' }
      return next
    })
    if (idx < findings.length - 1) setIdx(i => i + 1)
    else setDone(true)
  }, [idx, findings.length])

  useEffect(() => {
    if (!done || findings.length === 0) return
    const run = async () => {
      const confirmed = findings.filter(f => f.status === 'confirmed')
      const normalOnes = findings.filter(f => f.status === 'normal')

      if (seg && segId) {
        saveSegment(actualJobId, { ...seg, obs: confirmed })
      } else {
        saveJob({ ...job, obs: confirmed })
      }

      await Promise.all(confirmed.map(f => saveToDataset({
        image_url: f.frameBase64 ? `data:image/jpeg;base64,${f.frameBase64}` : '',
        observation_type: f.type, kode: f.kode, label: f.navn,
        description: f.merknad, severity: f.grad, position: `kl. ${f.klokke}`,
        confidence: f.confidence,
        rortype: seg ? seg.material : job?.rortype,
        dimensjon: seg ? seg.dim : job?.dim,
        source_file: seg ? seg.navn : job?.ledId,
        verified: true,
      })))

      await Promise.all(normalOnes.filter(f => f.frameBase64).map(f => saveToDataset({
        image_url: `data:image/jpeg;base64,${f.frameBase64}`,
        observation_type: 'normal', kode: 'NORMAL', label: 'Normalt rør',
        description: 'Referansebilde — normalt rør uten avvik',
        severity: 0, position: '', confidence: 100,
        rortype: seg ? seg.material : job?.rortype,
        dimensjon: seg ? seg.dim : job?.dim,
        source_file: seg ? seg.navn : job?.ledId,
        verified: true,
      })))

      sessionStorage.removeItem(findingsKey)
      navigate(reportPath)
    }
    run()
  }, [done])

  useEffect(() => {
    const handler = (e) => {
      if (findings.length === 0) return
      if (e.key === 'Enter') confirm()
      else if (e.key === 'Backspace' || e.key === 'Delete') reject()
      else if (e.key === 'n' || e.key === 'N') markNormal()
      else if (e.key === 'ArrowLeft' && idx > 0) setIdx(i => i - 1)
      else if (e.key === 'ArrowRight' && idx < findings.length - 1) setIdx(i => i + 1)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [confirm, reject, markNormal, idx, findings.length])

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  if (findings.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
        <Header back />
        <div style={{ maxWidth: 560, margin: '0 auto', padding: '60px 16px', textAlign: 'center' }}>
          <div style={{ fontSize: 56, marginBottom: 16 }}>✅</div>
          <div style={{ fontSize: 16, fontWeight: 700, color: T.success, marginBottom: 8 }}>Ingen avvik funnet</div>
          <div style={{ fontSize: 13, color: T.textMuted, marginBottom: 32 }}>AI fant ingen registrerbare avvik i videoen</div>
          <button onClick={() => {
            if (seg && segId) saveSegment(actualJobId, { ...seg, obs: [] })
            else saveJob({ ...job, obs: [] })
            navigate(reportPath)
          }}
            style={{ padding: '16px 32px', background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', border: 'none', borderRadius: 12, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            Se rapport →
          </button>
        </div>
        <BottomNav />
      </div>
    )
  }

  const confirmedCount = findings.filter(f => f.status === 'confirmed').length
  const rejectedCount = findings.filter(f => f.status === 'rejected').length
  const sevInfo = SEVERITY.find(s => s.grad === editGrad)

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '16px 16px 160px' }}>

        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '14px 16px', marginBottom: 16, boxShadow: T.shadow }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
            <span style={{ fontSize: 13, fontWeight: 700, color: T.textPrimary }}>Funn {idx + 1} av {findings.length}</span>
            <span style={{ fontSize: 12, color: T.textMuted }}>✓ {confirmedCount} · ✕ {rejectedCount} · ⬜ {findings.length - confirmedCount - rejectedCount} igjen</span>
          </div>
          <div style={{ background: T.bg, borderRadius: 4, height: 6, overflow: 'hidden' }}>
            <div style={{ height: '100%', borderRadius: 4, background: T.success, transition: 'width 0.3s', width: `${((confirmedCount + rejectedCount) / findings.length) * 100}%` }} />
          </div>
        </div>

        {current && (
          <div style={{ background: T.card, border: `1px solid ${obs?.farge || T.accent}30`, borderLeft: `4px solid ${obs?.farge || T.accent}`, borderRadius: 14, overflow: 'hidden', marginBottom: 16, boxShadow: T.shadowMd }}>
            {current.frameBase64 && (
              <img src={`data:image/jpeg;base64,${current.frameBase64}`} alt="Frame" style={{ width: '100%', maxHeight: 220, objectFit: 'cover' }} />
            )}
            <div style={{ padding: '16px 18px' }}>

              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
                <span style={{ fontSize: 28 }}>{obs?.ikon || '◦'}</span>
                <div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: T.textPrimary }}>{current.navn}</div>
                  <div style={{ fontSize: 12, color: obs?.farge || T.accent, fontWeight: 700, fontFamily: T.font }}>
                    {current.kode} · {current.avstand}m · AI: {current.confidence}%
                  </div>
                </div>
              </div>

              {!obs?.info && (
                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>ALVORLIGHETSGRAD</div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    {SEVERITY.map(s => (
                      <button key={s.grad} onClick={() => setEditGrad(s.grad)} style={{
                        flex: 1, padding: '12px 4px', border: `2px solid ${editGrad === s.grad ? s.farge : T.border}`,
                        borderRadius: 10, background: editGrad === s.grad ? `${s.farge}15` : T.input,
                        color: editGrad === s.grad ? s.farge : T.textMuted,
                        fontFamily: T.fontSans, fontSize: 14, fontWeight: 700, cursor: 'pointer',
                      }}>
                        {s.grad}
                      </button>
                    ))}
                  </div>
                  {sevInfo && <div style={{ fontSize: 12, color: sevInfo.farge, marginTop: 6, fontWeight: 600 }}>{sevInfo.label}</div>}
                </div>
              )}

              <div style={{ marginBottom: 14 }}>
                <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>KLOKKESTILLING</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {KLOKKE_POSISJONER.map(k => (
                    <button key={k} onClick={() => setEditKlokke(k)} style={{
                      width: 44, height: 44, border: `1.5px solid ${editKlokke === k ? T.accent : T.border}`,
                      borderRadius: 8, background: editKlokke === k ? T.accentLight : T.input,
                      color: editKlokke === k ? T.accent : T.textBody,
                      fontFamily: T.font, fontSize: 13, fontWeight: 700, cursor: 'pointer',
                    }}>
                      {k}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 6 }}>MERKNAD</div>
                <textarea value={editMerknad} onChange={e => setEditMerknad(e.target.value)} rows={2}
                  style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, padding: '10px 12px', fontFamily: T.fontSans, resize: 'none', outline: 'none', boxSizing: 'border-box' }}
                  placeholder="Valgfri merknad..."
                />
              </div>
            </div>
          </div>
        )}

        <div style={{ fontSize: 11, color: T.textMuted, textAlign: 'center', marginBottom: 12 }}>
          Enter = bekreft · N = normalt · Backspace = avvis · ← → = naviger
        </div>
      </div>

      <div style={{ position: 'fixed', bottom: 64, left: 0, right: 0, background: T.card, borderTop: `1px solid ${T.border}`, padding: '12px 16px', display: 'flex', gap: 8 }}>
        <button onClick={reject} style={{ flex: 1, padding: '16px 8px', border: `2px solid ${T.danger}`, borderRadius: 12, background: T.dangerLight, color: T.danger, fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          ✕ Avvis
        </button>
        <button onClick={markNormal} style={{ flex: 1, padding: '16px 8px', border: '2px solid #059669', borderRadius: 12, background: '#ECFDF5', color: '#059669', fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          ~ Normalt
        </button>
        <button onClick={confirm} style={{ flex: 2, padding: '16px 8px', border: 'none', borderRadius: 12, background: 'linear-gradient(135deg, #065F46, #059669)', color: '#fff', fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          ✓ Bekreft
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
