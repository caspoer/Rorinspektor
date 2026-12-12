import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { loadFindings, deleteFindings, persistReviewedFindings } from '../lib/findingsStore.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER } from '../constants/observations.js'
import { resolveObservationType, reviewedGrade, reviewShortcutAllowed, reviewEditState, reviewedDistance, formatDistanceInput } from '../lib/reviewValidation.js'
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
  const [editAvstand, setEditAvstand] = useState('')
  const [done, setDone] = useState(false)
  const [loadState, setLoadState] = useState('loading')
  const [loadError, setLoadError] = useState('')
  const [saveError, setSaveError] = useState('')
  const [validationError, setValidationError] = useState('')
  const [retrySave, setRetrySave] = useState(0)
  const saving = useRef(false)

  // Bytt funn og sett redigeringsfeltene i samme oppdatering. Tidligere ble
  // feltene nullstilt i en effekt etter byttet; et raskt klikk i mellomtiden
  // skrev forrige funns klokke/merknad inn i neste funn.
  const showFinding = useCallback((nextIdx, list) => {
    const state = reviewEditState(list[nextIdx])
    setIdx(nextIdx)
    setEditGrad(state.grad)
    setEditKlokke(state.klokke)
    setEditMerknad(state.merknad)
    setEditAvstand(state.avstand)
    setValidationError('')
  }, [])

  useEffect(() => {
    let cancelled = false
    setLoadState('loading')
    ;(async () => {
      try {
        let data
        try { data = await loadFindings(findingsKey) } catch (error) {
          const raw = sessionStorage.getItem(findingsKey)
          if (!raw) throw error
          data = JSON.parse(raw)
        }
        if (data == null) {
          const raw = sessionStorage.getItem(findingsKey)
          data = raw ? JSON.parse(raw) : null
        }
        if (data != null && !Array.isArray(data)) throw new Error('Lagrede funn har ugyldig format')
        if (cancelled) return
        const loaded = (data || []).map(f => ({ ...f, status: 'pending' }))
        setFindings(loaded)
        showFinding(0, loaded)
        setLoadState(data == null ? 'missing' : 'ready')
      } catch (error) {
        if (!cancelled) { setLoadError(error.message || 'Ukjent feil'); setLoadState('error') }
      }
    })()
    return () => { cancelled = true }
  }, [findingsKey, showFinding])

  const current = findings[idx]
  const obs = resolveObservationType(OBSERVATIONS, current)

  const confirm = useCallback(() => {
    let grade, distance
    try {
      grade = reviewedGrade(obs, editGrad)
      distance = reviewedDistance(findings[idx], editAvstand)
    }
    catch (error) { setValidationError(error.message); return }
    setValidationError('')
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], kode: obs.kode, type: obs.id, navn: obs.navn, status: 'confirmed', grad: grade, gradeSource: grade == null ? null : 'inspector', klokke: editKlokke, merknad: editMerknad, ...distance }
      return next
    })
    // Neste funn endres ikke av bekreftelsen, så gjeldende liste er riktig kilde.
    if (idx < findings.length - 1) showFinding(idx + 1, findings)
    else setDone(true)
  }, [idx, findings, editGrad, editKlokke, editMerknad, editAvstand, obs, showFinding])

  const reject = useCallback(() => {
    setFindings(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], status: 'rejected' }
      return next
    })
    if (idx < findings.length - 1) showFinding(idx + 1, findings)
    else setDone(true)
  }, [idx, findings, showFinding])

  useEffect(() => {
    if (!done || findings.length === 0 || saving.current) return
    saving.current = true
    setSaveError('')
    ;(async () => {
      try {
        await persistReviewedFindings({ findings, jobId: actualJobId, segmentId: segId, baselineJob: job, getJob, saveJob })
        // Leave the original review queue intact until the job and its images are saved.
        try { sessionStorage.removeItem(findingsKey) } catch { /* job is already saved */ }
        await deleteFindings(findingsKey).catch(() => {})
        navigate(reportPath)
      } catch (error) {
        setSaveError(error.message || 'Ukjent lagringsfeil')
      } finally { saving.current = false }
    })()
  }, [done, retrySave])

  useEffect(() => {
    const handler = (e) => {
      if (findings.length === 0 || done || !reviewShortcutAllowed(e.target)) return
      if (e.key === 'Enter') { e.preventDefault(); confirm() }
      else if (e.key === 'Backspace' || e.key === 'Delete') { e.preventDefault(); reject() }
      else if (e.key === 'ArrowLeft' && idx > 0) { e.preventDefault(); showFinding(idx - 1, findings) }
      else if (e.key === 'ArrowRight' && idx < findings.length - 1) { e.preventDefault(); showFinding(idx + 1, findings) }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [confirm, reject, idx, findings, done, showFinding])

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  if (loadState === 'loading' || loadState === 'error' || loadState === 'missing' || findings.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
        <Header back />
        <div style={{ maxWidth: 560, margin: '0 auto', padding: '60px 16px', textAlign: 'center' }}>
          <div style={{ fontSize: 16, fontWeight: 700, marginBottom: 8 }}>
            {loadState === 'loading' ? 'Laster funn…' : loadState === 'error' ? 'Kunne ikke lese funn' : loadState === 'missing' ? 'Ingen lagrede funn å vurdere' : 'Ingen funn å vurdere'}
          </div>
          <div style={{ fontSize: 13, color: T.textMuted, marginBottom: 32 }}>{loadState === 'error' ? loadError : 'Tidligere observasjoner er beholdt.'}</div>
          <button onClick={() => navigate(reportPath)}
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

        {validationError && <div role="alert" style={{ padding: 12, marginBottom: 12, background: T.dangerLight, color: T.danger }}>{validationError}</div>}

        {done && <div role="status" style={{ padding: 12, marginBottom: 12, background: '#fff3cd' }}>
          {saveError ? <>Lagring feilet: {saveError}. Funnene er beholdt. <button onClick={() => setRetrySave(n => n + 1)}>Prøv lagring igjen</button></> : 'Lagrer bekreftede funn og bilder…'}
        </div>}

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
              // Hele bildet vises (contain), slik at kameraets meterverdi i overlegget ikke beskjæres bort.
              <img src={`data:image/jpeg;base64,${current.frameBase64}`} alt="Bilde fra inspeksjonsvideo med kameraoverlegg" style={{ display: 'block', width: '100%', maxHeight: 420, objectFit: 'contain', background: '#000' }} />
            )}
            <div style={{ padding: '16px 18px' }}>

              <div style={{ marginBottom: 14 }}>
                <label htmlFor="review-avstand" style={{ display: 'block', fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 6 }}>AVSTAND (M)</label>
                <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 6 }}>
                  Les meterverdien i bildet og rett feltet. Estimat fra video: {formatDistanceInput(current.avstandEstimert ?? current.avstand) || '—'} m (tid × hastighet, ikke målt).
                </div>
                <input id="review-avstand" type="text" inputMode="decimal" autoComplete="off" value={editAvstand}
                  onChange={e => setEditAvstand(e.target.value)}
                  style={{ width: '100%', boxSizing: 'border-box', padding: '12px', fontSize: 18, fontWeight: 700, fontFamily: T.font, border: `2px solid ${T.border}`, borderRadius: 10, background: T.input, color: T.textPrimary }} />
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
                <span style={{ fontSize: 28 }}>{obs?.ikon || '◦'}</span>
                <div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: T.textPrimary }}>{current.navn}</div>
                  <div style={{ fontSize: 12, color: obs?.farge || T.accent, fontWeight: 700, fontFamily: T.font }}>
                    {current.kode} · AI: {current.confidence}%
                  </div>
                </div>
              </div>

              {!obs?.noGrad && (
              <div style={{ marginBottom: 14 }}>
                <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>ALVORLIGHETSGRAD</div>
                <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 8 }}>Velg selv grad etter faglig vurdering. AI-sikkerhet er ikke en skadegrad.</div>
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
                <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 10 }}>KLOKKESTILLING</div>
                <div style={{ display: 'flex', justifyContent: 'center', padding: '8px 0' }}>
                  <div style={{ position: 'relative', width: 220, height: 220 }}>
                    <div style={{
                      position: 'absolute', inset: 0, borderRadius: '50%',
                      border: `2px solid ${T.border}`, background: T.input,
                      boxShadow: 'inset 0 2px 8px rgba(0,0,0,0.06)',
                    }} />
                    <div style={{
                      position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%,-50%)',
                      width: 8, height: 8, borderRadius: '50%', background: T.textMuted,
                    }} />
                    {KLOKKE_POSISJONER.map(k => {
                      const angle = (parseInt(k) * 30 - 90) * Math.PI / 180
                      const radius = 86
                      const x = 110 + radius * Math.cos(angle) - 22
                      const y = 110 + radius * Math.sin(angle) - 22
                      const active = editKlokke === k
                      return (
                        <button key={k} onClick={() => setEditKlokke(k)} style={{
                          position: 'absolute', left: x, top: y,
                          width: 44, height: 44, border: `1.5px solid ${active ? T.accent : T.border}`,
                          borderRadius: '50%', background: active ? T.accent : T.card,
                          color: active ? '#fff' : T.textBody,
                          fontFamily: T.font, fontSize: 14, fontWeight: 700, cursor: 'pointer',
                          boxShadow: active ? '0 2px 8px rgba(37,99,235,0.4)' : '0 1px 2px rgba(0,0,0,0.05)',
                          transition: 'all 0.15s', padding: 0,
                        }}>
                          {k}
                        </button>
                      )
                    })}
                  </div>
                </div>
                <div style={{ fontSize: 11, color: T.textMuted, textAlign: 'center', marginTop: 4 }}>
                  Valgfri plassering · Kl. 12 = topp av røret · Kl. 6 = bunn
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
          Enter = bekreft · Backspace = avvis · ← → = naviger
        </div>
      </div>

      <div style={{ position: 'fixed', bottom: 64, left: 0, right: 0, background: T.card, borderTop: `1px solid ${T.border}`, padding: '12px 16px', display: 'flex', gap: 10 }}>
        <button onClick={reject} disabled={done} style={{ flex: 1, padding: '18px', border: `2px solid ${T.danger}`, borderRadius: 12, background: T.dangerLight, color: T.danger, fontSize: 16, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          ✕ Avvis
        </button>
        <button onClick={confirm} disabled={done} style={{ flex: 2, padding: '18px', border: 'none', borderRadius: 12, background: 'linear-gradient(135deg, #065F46, #059669)', color: '#fff', fontSize: 16, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          ✓ Bekreft
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
