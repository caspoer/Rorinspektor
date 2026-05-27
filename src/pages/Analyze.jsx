import { useState, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { extractFrames } from '../lib/frameExtractor.js'
import { analyzeFrames } from '../lib/anthropic.js'
import { getFrameInterval, getApiKey } from '../lib/storage.js'
import { T } from '../theme.js'

export default function Analyze() {
  const { id } = useParams()
  const navigate = useNavigate()
  const job = getJob(id)
  const galleryRef = useRef()
  const cameraRef = useRef()

  const [videoFile, setVideoFile] = useState(null)
  const [videoUrl, setVideoUrl] = useState(null)
  const [phase, setPhase] = useState('idle')
  const [frameProgress, setFrameProgress] = useState({ cur: 0, total: 0 })
  const [batchProgress, setBatchProgress] = useState({ cur: 0, total: 0 })
  const [error, setError] = useState(null)

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  const hasApiKey = !!getApiKey()

  const handleFile = (file) => {
    if (!file) return
    setVideoFile(file)
    setVideoUrl(URL.createObjectURL(file))
    setError(null)
  }

  const startAnalysis = async () => {
    if (!videoFile) return
    setError(null)
    try {
      setPhase('extracting')
      const interval = getFrameInterval()
      const frames = await extractFrames(videoFile, interval, job.hastighet, (cur, total) => {
        setFrameProgress({ cur, total })
      })
      if (frames.length === 0) {
        setError('Ingen frames funnet. Prøv et annet videoformat (MP4, MOV).')
        setPhase('idle')
        return
      }
      setPhase('analyzing')
      setBatchProgress({ cur: 0, total: Math.ceil(frames.length / 5) })
      const findings = await analyzeFrames(frames, job, (cur, total) => {
        setBatchProgress({ cur, total })
      })
      sessionStorage.setItem(`findings_${id}`, JSON.stringify(findings))
      setPhase('done')
      setTimeout(() => navigate(`/review/${id}`), 500)
    } catch (err) {
      setError(err.message)
      setPhase('idle')
    }
  }

  const pct = phase === 'extracting'
    ? (frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0)
    : (batchProgress.total > 0 ? (batchProgress.cur / batchProgress.total) * 100 : 0)

  const phaseLabel = phase === 'extracting'
    ? `Trekker ut frames... ${frameProgress.cur}/${frameProgress.total}`
    : phase === 'analyzing'
    ? `Analyserer med Claude AI... ${batchProgress.cur}/${batchProgress.total} batches`
    : phase === 'done' ? '✓ Analyse fullført!' : ''

  const btnStyle = (color) => ({
    flex: 1, padding: '20px 12px', border: `2px solid ${color}20`, borderRadius: 14,
    background: `${color}08`, color: color, cursor: 'pointer',
    fontFamily: T.fontSans, fontSize: 14, fontWeight: 700,
    display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
    transition: 'all 0.15s',
  })

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '20px 16px 100px' }}>

        {/* Job summary */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '14px 16px', marginBottom: 24, boxShadow: T.shadow }}>
          <div style={{ fontSize: 14, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>{job.addr}</div>
          <div style={{ fontSize: 12, color: T.textMuted, fontFamily: T.font }}>
            {job.ledId} · {job.rortype} Ø{job.dim}mm · {job.lengde}m · {job.dato}
          </div>
        </div>

        {!hasApiKey && (
          <div style={{ background: T.warningLight, border: `1px solid #FCD34D`, borderRadius: 10, padding: '12px 16px', marginBottom: 20, fontSize: 13, color: T.warning, display: 'flex', gap: 8, alignItems: 'center' }}>
            <span style={{ fontSize: 18 }}>⚠️</span>
            <span>API-nøkkel mangler. Trykk <strong>⚙ Innstillinger</strong> i menyen og legg inn Anthropic API-nøkkel.</span>
          </div>
        )}

        <div style={{ marginBottom: 20 }}>
          <h2 style={{ fontSize: 18, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Last opp CCTV-video</h2>
          <p style={{ fontSize: 13, color: T.textMuted }}>Claude analyserer automatisk hvert {getFrameInterval()}. sekund</p>
        </div>

        {/* Two big tablet-friendly buttons */}
        {!videoFile && (
          <div style={{ display: 'flex', gap: 12, marginBottom: 20 }}>
            <input ref={galleryRef} type="file" accept="video/*" style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
            <input ref={cameraRef} type="file" accept="video/*" capture="environment" style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />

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
        )}

        {/* Selected file info */}
        {videoFile && (
          <div style={{ background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 12, padding: '14px 16px', marginBottom: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: T.success }}>✓ {videoFile.name}</div>
              <div style={{ fontSize: 11, color: T.textMuted, marginTop: 2 }}>{(videoFile.size / 1024 / 1024).toFixed(1)} MB</div>
            </div>
            <button onClick={() => { setVideoFile(null); setVideoUrl(null) }}
              style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 18 }}>✕</button>
          </div>
        )}

        {videoUrl && (
          <video src={videoUrl} controls style={{ width: '100%', borderRadius: 12, marginBottom: 16, maxHeight: 240, background: '#000' }} />
        )}

        {/* Progress */}
        {phase !== 'idle' && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px', marginBottom: 16, boxShadow: T.shadow }}>
            <div style={{ fontSize: 13, color: T.textBody, marginBottom: 10, fontWeight: 500 }}>{phaseLabel}</div>
            <div style={{ background: T.bg, borderRadius: 6, height: 8, overflow: 'hidden' }}>
              <div style={{
                height: '100%', borderRadius: 6, transition: 'width 0.3s',
                background: phase === 'done' ? T.success : 'linear-gradient(90deg, #1D4ED8, #2563EB)',
                width: `${phase === 'done' ? 100 : pct}%`,
              }} />
            </div>
          </div>
        )}

        {error && (
          <div style={{ background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, borderRadius: 10, padding: '12px 16px', marginBottom: 16, fontSize: 13, color: T.danger }}>
            {error}
          </div>
        )}

        <button
          onClick={startAnalysis}
          disabled={!videoFile || phase !== 'idle'}
          style={{
            width: '100%', padding: '18px',
            background: (!videoFile || phase !== 'idle') ? T.border : 'linear-gradient(135deg, #1D4ED8, #2563EB)',
            color: (!videoFile || phase !== 'idle') ? T.textMuted : '#fff',
            border: 'none', borderRadius: 12, fontSize: 16, fontWeight: 700,
            cursor: (!videoFile || phase !== 'idle') ? 'not-allowed' : 'pointer',
            fontFamily: T.fontSans, transition: 'all 0.2s',
            boxShadow: (!videoFile || phase !== 'idle') ? 'none' : '0 4px 16px rgba(37,99,235,0.3)',
          }}
        >
          {phase === 'idle' ? '🔍 Start AI-analyse' : phase === 'done' ? '✓ Ferdig' : '⏳ Analyserer...'}
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
