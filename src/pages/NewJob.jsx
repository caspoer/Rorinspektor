import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { saveJob, getSettings, getFrameInterval, getApiKey } from '../lib/storage.js'
import { RORTYPER, DIMENSJONER } from '../constants/observations.js'
import { extractFrames } from '../lib/frameExtractor.js'
import { analyzeFrames } from '../lib/anthropic.js'
import { searchAddresses } from '../lib/addressApi.js'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'
const today = new Date().toISOString().split('T')[0]

function Field({ label, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <label style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>
        {label.toUpperCase()}
      </label>
      {children}
    </div>
  )
}

const inputStyle = {
  width: '100%', padding: '12px 14px', boxSizing: 'border-box',
  background: T.input, border: `1.5px solid ${T.inputBorder}`,
  borderRadius: 8, color: T.textPrimary, fontSize: 14,
  fontFamily: T.fontSans, outline: 'none', transition: 'border-color 0.2s',
}

const sectionHead = (label) => (
  <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.12em', marginBottom: 12, marginTop: 20, paddingBottom: 6, borderBottom: `1px solid ${T.border}` }}>
    {label}
  </div>
)

export default function NewJob() {
  const navigate = useNavigate()
  const settings = getSettings()
  const galleryRef = useRef()
  const cameraRef = useRef()
  const addrWrapRef = useRef()

  const [videoFile, setVideoFile] = useState(null)
  const [videoUrl, setVideoUrl] = useState(null)
  const [phase, setPhase] = useState('idle')
  const [frameProgress, setFrameProgress] = useState({ cur: 0, total: 0 })
  const [batchProgress, setBatchProgress] = useState({ cur: 0, total: 0 })
  const [error, setError] = useState(null)

  const [form, setForm] = useState({
    addr: '', kunde: '', firma: settings.firma || '', operatør: settings.operatør || '',
    ledId: '', fraKum: '', tilKum: '', retning: 'FRA',
    rortype: 'PVC', dim: '150', lengde: '', dato: today,
    hastighet: '0.10',
  })

  const [addrSuggestions, setAddrSuggestions] = useState([])
  const [showSuggestions, setShowSuggestions] = useState(false)

  const hasApiKey = !!getApiKey()

  const set = (k, v) => setForm(p => ({ ...p, [k]: v }))

  // Address autocomplete
  useEffect(() => {
    const timer = setTimeout(async () => {
      if (form.addr.length >= 3) {
        const results = await searchAddresses(form.addr)
        setAddrSuggestions(results)
        setShowSuggestions(results.length > 0)
      } else {
        setAddrSuggestions([])
        setShowSuggestions(false)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [form.addr])

  useEffect(() => {
    const handler = (e) => {
      if (addrWrapRef.current && !addrWrapRef.current.contains(e.target)) {
        setShowSuggestions(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  const handleFile = (file) => {
    if (!file) return
    setVideoFile(file)
    setVideoUrl(URL.createObjectURL(file))
    setError(null)
  }

  const buildJob = () => ({
    id: `JOB-${Date.now()}`,
    ...form,
    hastighet: parseFloat(form.hastighet) || 0.1,
    lengde: parseFloat(form.lengde) || 0,
    obs: [], status: 'aktiv',
    createdAt: new Date().toISOString(),
  })

  const startAnalysis = async () => {
    if (!videoFile || phase !== 'idle') return
    const job = buildJob()
    saveJob(job)
    setError(null)
    try {
      setPhase('extracting')
      const frames = await extractFrames(videoFile, getFrameInterval(), job.hastighet, (cur, total) => {
        setFrameProgress({ cur, total })
      })
      if (frames.length === 0) {
        setError('Ingen frames funnet. Prøv MP4 (H.264) eller MOV.')
        setPhase('idle')
        return
      }
      setPhase('analyzing')
      setBatchProgress({ cur: 0, total: Math.ceil(frames.length / 5) })
      const findings = await analyzeFrames(frames, job, (cur, total) => {
        setBatchProgress({ cur, total })
      })
      sessionStorage.setItem(`findings_${job.id}`, JSON.stringify(findings))
      setPhase('done')
      setTimeout(() => navigate(`/review/${job.id}`), 400)
    } catch (err) {
      setError(err.message)
      setPhase('idle')
    }
  }

  const startManual = () => {
    const job = buildJob()
    saveJob(job)
    navigate(`/manual/${job.id}`)
  }

  const pct = phase === 'extracting'
    ? (frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0)
    : (batchProgress.total > 0 ? (batchProgress.cur / batchProgress.total) * 100 : 0)

  const phaseLabel = phase === 'extracting'
    ? `Trekker ut frames... ${frameProgress.cur}/${frameProgress.total}`
    : phase === 'analyzing'
    ? `Analyserer med Claude AI... ${batchProgress.cur}/${batchProgress.total} batches`
    : phase === 'done' ? '✓ Analyse fullført!' : ''

  const inp = (k) => ({ ...inputStyle, value: form[k], onChange: e => set(k, e.target.value) })
  const sel = (k, opts) => (
    <select style={{ ...inputStyle, cursor: 'pointer' }} value={form[k]} onChange={e => set(k, e.target.value)}>
      {opts.map(o => <option key={o.kode ?? o} value={o.kode ?? o}>{o.label ?? o}</option>)}
    </select>
  )

  const btnStyle = (color) => ({
    flex: 1, padding: '20px 12px', border: `2px solid ${color}20`, borderRadius: 14,
    background: `${color}08`, color, cursor: 'pointer',
    fontFamily: T.fontSans, fontSize: 14, fontWeight: 700,
    display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
    transition: 'all 0.15s',
  })

  const isRunning = phase !== 'idle'
  const canStart = !!videoFile && !isRunning

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Ny inspeksjon</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>Last opp video eller registrer manuelt</p>
        </div>

        {/* ── VIDEO UPLOAD ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>LAST OPP CCTV-VIDEO</div>

          {!hasApiKey && (
            <div style={{ background: T.warningLight, border: '1px solid #FCD34D', borderRadius: 8, padding: '10px 14px', marginBottom: 12, fontSize: 12, color: T.warning, display: 'flex', gap: 8, alignItems: 'center' }}>
              <span>⚠️</span>
              <span>API-nøkkel mangler — gå til <strong>⚙ Innstillinger</strong></span>
            </div>
          )}

          {!videoFile ? (
            <>
              <input ref={galleryRef} type="file" accept={ACCEPTED_VIDEO} style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
              <input ref={cameraRef} type="file" accept={ACCEPTED_VIDEO} capture="environment" style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
              <div style={{ display: 'flex', gap: 12, marginBottom: 10 }}>
                <button style={btnStyle(T.accent)} onClick={() => galleryRef.current?.click()}
                  onMouseEnter={e => { e.currentTarget.style.background = T.accentLight; e.currentTarget.style.borderColor = T.accent }}
                  onMouseLeave={e => { e.currentTarget.style.background = `${T.accent}08`; e.currentTarget.style.borderColor = `${T.accent}20` }}>
                  <span style={{ fontSize: 36 }}>📁</span>
                  <span>Velg fra galleri</span>
                </button>
                <button style={btnStyle('#7C3AED')} onClick={() => cameraRef.current?.click()}
                  onMouseEnter={e => { e.currentTarget.style.background = '#F5F3FF'; e.currentTarget.style.borderColor = '#7C3AED' }}
                  onMouseLeave={e => { e.currentTarget.style.background = '#7C3AED08'; e.currentTarget.style.borderColor = '#7C3AED20' }}>
                  <span style={{ fontSize: 36 }}>🎥</span>
                  <span>Ta opp video</span>
                </button>
              </div>
              <div style={{ fontSize: 11, color: T.textMuted, textAlign: 'center' }}>
                Støtter MP4, MOV, AVI, MKV, 3GP, WMV · Anbefalt: MP4 (H.264)
              </div>
            </>
          ) : (
            <>
              <div style={{ background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 10, padding: '12px 16px', marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: T.success }}>✓ {videoFile.name}</div>
                  <div style={{ fontSize: 11, color: T.textMuted, marginTop: 2 }}>{(videoFile.size / 1024 / 1024).toFixed(1)} MB</div>
                </div>
                {!isRunning && (
                  <button onClick={() => { setVideoFile(null); setVideoUrl(null) }}
                    style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
                )}
              </div>
              <video src={videoUrl} controls style={{ width: '100%', borderRadius: 10, maxHeight: 200, background: '#000' }} />
            </>
          )}

          {isRunning && (
            <div style={{ marginTop: 14 }}>
              <div style={{ fontSize: 13, color: T.textBody, marginBottom: 8, fontWeight: 500 }}>{phaseLabel}</div>
              <div style={{ background: T.bg, borderRadius: 6, height: 8, overflow: 'hidden' }}>
                <div style={{ height: '100%', borderRadius: 6, transition: 'width 0.3s', background: phase === 'done' ? T.success : 'linear-gradient(90deg,#1D4ED8,#2563EB)', width: `${phase === 'done' ? 100 : pct}%` }} />
              </div>
            </div>
          )}

          {error && (
            <div style={{ background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, borderRadius: 8, padding: '10px 14px', marginTop: 12, fontSize: 13, color: T.danger }}>
              {error}
            </div>
          )}
        </div>

        {/* ── JOBBINFORMASJON ── */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.12em', marginBottom: 10 }}>JOBBINFORMASJON (RIN T25:2012)</div>
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 4, marginTop: 0 }}>Kan fylles inn nå eller etterpå i rapporten</p>

          {sectionHead('OPPDRAG')}

          {/* Address with autocomplete */}
          <Field label="Adresse">
            <div ref={addrWrapRef} style={{ position: 'relative' }}>
              <input
                {...inp('addr')}
                placeholder="Gateveien 1, 0000 By"
                autoComplete="off"
                onFocus={() => addrSuggestions.length > 0 && setShowSuggestions(true)}
              />
              {showSuggestions && (
                <div style={{ position: 'absolute', top: '100%', left: 0, right: 0, background: T.card, border: `1.5px solid ${T.accentBorder}`, borderRadius: 8, boxShadow: T.shadowMd, zIndex: 100, overflow: 'hidden', marginTop: 2 }}>
                  {addrSuggestions.map((s, i) => (
                    <button key={i} onMouseDown={() => { set('addr', s); setShowSuggestions(false) }}
                      style={{ display: 'block', width: '100%', padding: '11px 14px', textAlign: 'left', background: 'none', border: 'none', borderBottom: i < addrSuggestions.length - 1 ? `1px solid ${T.borderLight}` : 'none', color: T.textBody, fontSize: 13, cursor: 'pointer', fontFamily: T.fontSans }}
                      onMouseEnter={e => e.currentTarget.style.background = T.accentLight}
                      onMouseLeave={e => e.currentTarget.style.background = 'none'}>
                      📍 {s}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </Field>

          <Field label="Kunde"><input {...inp('kunde')} placeholder="Firma AS" /></Field>
          <Field label="Firma (utfører)"><input {...inp('firma')} placeholder="Rørentreprenør AS" /></Field>
          <Field label="Operatør"><input {...inp('operatør')} placeholder="Navn Navnesen" /></Field>
          <Field label="Dato"><input type="date" {...inp('dato')} /></Field>

          {sectionHead('LEDNINGSINFO')}
          <Field label="Lednings-ID"><input {...inp('ledId')} placeholder="LED-001" /></Field>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Fra-kum"><input {...inp('fraKum')} placeholder="KUM-A" /></Field>
            <Field label="Til-kum"><input {...inp('tilKum')} placeholder="KUM-B" /></Field>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Retning">{sel('retning', [{ kode: 'FRA', label: 'FRA' }, { kode: 'TIL', label: 'TIL' }])}</Field>
            <Field label="Lengde (m)"><input type="number" {...inp('lengde')} placeholder="50" min="0" /></Field>
          </div>

          {sectionHead('RØRDATA')}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Rørtype">{sel('rortype', RORTYPER)}</Field>
            <Field label="Dimensjon (mm)">{sel('dim', DIMENSJONER)}</Field>
          </div>
          <Field label="Kamerahastighet (m/s)">
            <input type="number" {...inp('hastighet')} placeholder="0.10" step="0.01" min="0.01" max="5" />
          </Field>
        </div>

        {/* ── ACTION BUTTONS ── */}
        <button
          onClick={startAnalysis}
          disabled={!canStart}
          style={{
            width: '100%', padding: '18px', marginBottom: 10,
            background: !canStart ? T.border : 'linear-gradient(135deg,#1D4ED8,#2563EB)',
            color: !canStart ? T.textMuted : '#fff',
            border: 'none', borderRadius: 12, fontSize: 16, fontWeight: 700,
            cursor: !canStart ? 'not-allowed' : 'pointer',
            fontFamily: T.fontSans, transition: 'all 0.2s',
            boxShadow: !canStart ? 'none' : '0 4px 16px rgba(37,99,235,0.3)',
          }}
        >
          {!videoFile ? '📁 Velg video for AI-analyse' : isRunning ? '⏳ Analyserer...' : phase === 'done' ? '✓ Ferdig' : '🤖 Start AI-analyse'}
        </button>

        <button
          onClick={startManual}
          disabled={isRunning}
          style={{
            width: '100%', padding: '14px',
            background: T.card, color: T.textBody,
            border: `1.5px solid ${T.border}`, borderRadius: 12, fontSize: 14, fontWeight: 600,
            cursor: isRunning ? 'not-allowed' : 'pointer',
            fontFamily: T.fontSans,
          }}
        >
          ✏️ Registrer avvik manuelt (uten video)
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
