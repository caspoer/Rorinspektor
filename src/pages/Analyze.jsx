import { useState, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { extractFrames } from '../lib/frameExtractor.js'
import { analyzeFrames } from '../lib/anthropic.js'

export default function Analyze() {
  const { id } = useParams()
  const navigate = useNavigate()
  const job = getJob(id)
  const fileRef = useRef()

  const [videoFile, setVideoFile] = useState(null)
  const [videoUrl, setVideoUrl] = useState(null)
  const [phase, setPhase] = useState('idle') // idle | extracting | analyzing | done
  const [frameProgress, setFrameProgress] = useState({ cur: 0, total: 0 })
  const [batchProgress, setBatchProgress] = useState({ cur: 0, total: 0 })
  const [error, setError] = useState(null)
  const [dragging, setDragging] = useState(false)

  if (!job) return <div style={{ padding: 40, color: '#EF4444' }}>Jobb ikke funnet</div>

  const hasApiKey = !!(import.meta.env.VITE_ANTHROPIC_API_KEY || (() => { try { return JSON.parse(localStorage.getItem('ri_settings') || '{}').apiKey } catch { return '' } })())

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
      setFrameProgress({ cur: 0, total: 0 })
      const frames = await extractFrames(videoFile, 3, job.hastighet, (cur, total) => {
        setFrameProgress({ cur, total })
      })

      if (frames.length === 0) {
        setError('Kunne ikke trekke ut frames fra videoen. Prøv et annet format (MP4, MOV).')
        setPhase('idle')
        return
      }

      setPhase('analyzing')
      setBatchProgress({ cur: 0, total: Math.ceil(frames.length / 5) })
      const findings = await analyzeFrames(frames, job, (cur, total) => {
        setBatchProgress({ cur, total })
      })

      // Save findings to sessionStorage for Review page
      sessionStorage.setItem(`findings_${id}`, JSON.stringify(findings))
      setPhase('done')
      setTimeout(() => navigate(`/review/${id}`), 600)

    } catch (err) {
      setError(err.message)
      setPhase('idle')
    }
  }

  const progress = phase === 'extracting'
    ? frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0
    : batchProgress.total > 0 ? (batchProgress.cur / batchProgress.total) * 100 : 0

  const phaseLabel = phase === 'extracting'
    ? `Trekker ut frames... ${frameProgress.cur}/${frameProgress.total}`
    : phase === 'analyzing'
    ? `Analyserer med Claude AI... batch ${batchProgress.cur}/${batchProgress.total}`
    : phase === 'done'
    ? '✓ Analyse fullført!'
    : ''

  return (
    <div style={{ minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '24px 16px' }}>

        {/* Job summary */}
        <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '12px 16px', marginBottom: 24 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>{job.addr}</div>
          <div style={{ fontSize: 10, color: '#475569' }}>
            {job.ledId} · {job.rortype} Ø{job.dim}mm · {job.lengde}m · {job.dato}
          </div>
        </div>

        {!hasApiKey && (
          <div style={{ background: '#1C1008', border: '1px solid #F59E0B40', borderRadius: 8, padding: '12px 16px', marginBottom: 20, fontSize: 11, color: '#F59E0B' }}>
            ⚠ API-nøkkel mangler. Trykk ⚙ øverst til høyre og legg inn Anthropic API-nøkkel.
          </div>
        )}

        <div style={{ marginBottom: 20 }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>Last opp CCTV-video</div>
          <div style={{ fontSize: 11, color: '#475569' }}>MP4, MOV, AVI — Claude analyserer automatisk</div>
        </div>

        {/* Drop zone */}
        <div
          onClick={() => fileRef.current?.click()}
          onDragOver={e => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={e => { e.preventDefault(); setDragging(false); handleFile(e.dataTransfer.files[0]) }}
          style={{
            border: `2px dashed ${dragging ? '#3B82F6' : videoFile ? '#10B981' : '#1E2A3A'}`,
            borderRadius: 12, padding: '40px 20px', textAlign: 'center', cursor: 'pointer',
            background: dragging ? '#0D1A2E' : videoFile ? '#0A1A12' : '#0D1220',
            transition: 'all 0.2s', marginBottom: 20,
          }}
        >
          <input ref={fileRef} type="file" accept="video/*" style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
          {videoFile ? (
            <>
              <div style={{ fontSize: 32, marginBottom: 8 }}>🎥</div>
              <div style={{ fontSize: 13, fontWeight: 700, color: '#10B981', marginBottom: 4 }}>{videoFile.name}</div>
              <div style={{ fontSize: 10, color: '#475569' }}>{(videoFile.size / 1024 / 1024).toFixed(1)} MB · Klikk for å bytte</div>
            </>
          ) : (
            <>
              <div style={{ fontSize: 40, marginBottom: 12 }}>📁</div>
              <div style={{ fontSize: 13, color: '#64748B', marginBottom: 4 }}>Dra og slipp video her</div>
              <div style={{ fontSize: 10, color: '#334155' }}>eller klikk for å velge fil</div>
            </>
          )}
        </div>

        {/* Video preview */}
        {videoUrl && (
          <video src={videoUrl} controls style={{ width: '100%', borderRadius: 10, marginBottom: 20, maxHeight: 220 }} />
        )}

        {/* Progress */}
        {phase !== 'idle' && (
          <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '16px', marginBottom: 20 }}>
            <div style={{ fontSize: 11, color: '#94A3B8', marginBottom: 10 }}>{phaseLabel}</div>
            <div style={{ background: '#111827', borderRadius: 6, height: 8, overflow: 'hidden' }}>
              <div style={{
                height: '100%', borderRadius: 6, transition: 'width 0.3s',
                background: phase === 'done' ? '#10B981' : 'linear-gradient(90deg, #1D4ED8, #3B82F6)',
                width: `${phase === 'done' ? 100 : progress}%`,
              }} />
            </div>
          </div>
        )}

        {error && (
          <div style={{ background: '#1F1015', border: '1px solid #EF444440', borderRadius: 8, padding: '12px 16px', marginBottom: 16, fontSize: 11, color: '#EF4444' }}>
            {error}
          </div>
        )}

        <button
          onClick={startAnalysis}
          disabled={!videoFile || phase !== 'idle'}
          style={{
            width: '100%', padding: '18px',
            background: (!videoFile || phase !== 'idle') ? '#1E2A3A' : 'linear-gradient(135deg, #1D4ED8, #3B82F6)',
            color: (!videoFile || phase !== 'idle') ? '#475569' : '#fff',
            border: 'none', borderRadius: 12,
            fontSize: 15, fontWeight: 700, letterSpacing: '0.1em',
            cursor: (!videoFile || phase !== 'idle') ? 'not-allowed' : 'pointer',
            fontFamily: 'inherit', transition: 'all 0.2s',
          }}
        >
          {phase === 'idle' ? '🔍 Start AI-analyse' : phase === 'done' ? '✓ Ferdig' : '⏳ Analyserer...'}
        </button>

        <div style={{ marginTop: 16, fontSize: 10, color: '#334155', textAlign: 'center' }}>
          Claude AI trekker ut frames hvert 3. sekund og identifiserer avvik iht. EN 13508-2
        </div>
      </div>
    </div>
  )
}
