import { useState, useEffect, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'
import { downloadGeminiTv } from '../lib/geminiTv.js'
import { downloadPdf } from '../lib/exportPdf.js'
import { generateReport } from '../lib/anthropic.js'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'

export default function Report() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [job, setJob] = useState(() => getJob(id))
  const [reportText, setReportText] = useState('')
  const [loadingReport, setLoadingReport] = useState(false)
  const [pdfLoading, setPdfLoading] = useState(false)
  const [lightboxObs, setLightboxObs] = useState(null)
  const [showVideoModal, setShowVideoModal] = useState(false)
  const [videoUrl, setVideoUrl] = useState(null)
  const videoRef = useRef()

  useEffect(() => {
    if (!job) return
    const confirmed = (job.obs || []).filter(o => o.status === 'confirmed')
    if (confirmed.length > 0 && !reportText) {
      setLoadingReport(true)
      generateReport(job, confirmed)
        .then(setReportText)
        .catch(() => setReportText('Rapport ikke tilgjengelig – sjekk API-nøkkel i innstillinger.'))
        .finally(() => setLoadingReport(false))
    }
  }, [job])

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  const confirmed = (job.obs || [])
    .filter(o => o.status === 'confirmed')
    .sort((a, b) => (a.avstand || 0) - (b.avstand || 0))

  const maxGrad = confirmed.length > 0 ? Math.max(...confirmed.map(o => o.grad)) : 0
  const maxSev = SEVERITY.find(s => s.grad === maxGrad)
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type, kode) => OBSERVATIONS.find(o => o.id === type || o.kode === kode) || { ikon: '◦', farge: T.textMuted, navn: kode }

  const missingInfo = !job.addr || !job.ledId

  const handleMarkFerdig = () => {
    const updated = { ...job, status: 'ferdig' }
    saveJob(updated)
    setJob(updated)
  }

  const handleVideoFile = (file) => {
    if (!file) return
    setVideoUrl(URL.createObjectURL(file))
    setShowVideoModal(true)
  }

  const seekTo = (obs) => {
    if (!videoRef.current || !obs.avstand) return
    const seconds = obs.avstand / (job.hastighet || 0.1)
    videoRef.current.currentTime = seconds
    videoRef.current.play()
  }

  const handleExport = async (type) => {
    if (type === 'pdf') {
      setPdfLoading(true)
      try { downloadPdf(job, confirmed, reportText) } finally { setPdfLoading(false) }
    } else {
      downloadGeminiTv(job, confirmed)
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 680, margin: '0 auto', padding: '16px 16px 100px' }}>

        {/* ── KOMPAKT HEADER ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px 18px', marginBottom: 16, boxShadow: T.shadow }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
            <div>
              <div style={{ fontSize: 11, color: T.textMuted, fontFamily: T.font, marginBottom: 2 }}>RIN T25:2012 · EN 13508-2</div>
              <h1 style={{ fontSize: 18, fontWeight: 700, color: T.textPrimary, margin: 0 }}>
                {job.addr || <span style={{ color: T.textMuted }}>Adresse ikke angitt</span>}
              </h1>
            </div>
            {job.status === 'ferdig' && (
              <span style={{ fontSize: 10, fontWeight: 700, color: T.success, background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 20, padding: '4px 10px', letterSpacing: '0.08em', whiteSpace: 'nowrap', marginLeft: 8 }}>FULLFØRT</span>
            )}
          </div>
          <div style={{ fontSize: 12, color: T.textMuted, lineHeight: 1.6 }}>
            <span style={{ marginRight: 12 }}>📅 {job.dato || '—'}</span>
            <span style={{ marginRight: 12 }}>🏢 {job.firma || '—'}</span>
            <span>👤 {job.operatør || '—'}</span>
          </div>
          <div style={{ fontSize: 12, color: T.textMuted, marginTop: 4, fontFamily: T.font }}>
            {[job.ledId, job.kunde, `${job.rortype} Ø${job.dim}mm`, job.lengde ? `${job.lengde}m` : null, job.fraKum && job.tilKum ? `${job.fraKum}→${job.tilKum}` : null].filter(Boolean).join(' · ')}
          </div>
        </div>

        {/* ── MANGLENDE INFO ADVARSEL ── */}
        {missingInfo && (
          <div style={{ background: T.warningLight, border: '1px solid #FCD34D', borderRadius: 10, padding: '12px 16px', marginBottom: 16, fontSize: 13, color: T.warning, display: 'flex', gap: 10, alignItems: 'center' }}>
            <span style={{ fontSize: 18 }}>⚠️</span>
            <div>
              <div style={{ fontWeight: 700 }}>Mangler jobbinfo</div>
              <div style={{ fontSize: 12, marginTop: 2 }}>Adresse og Lednings-ID mangler. Nødvendig for PDF og Gemini-TV eksport.</div>
            </div>
          </div>
        )}

        {/* ── SAMMENDRAG ── */}
        {confirmed.length > 0 && (
          <div style={{ background: `${maxSev?.farge || T.accent}10`, border: `1px solid ${maxSev?.farge || T.accent}30`, borderRadius: 12, padding: '12px 16px', marginBottom: 16, display: 'flex', gap: 16, alignItems: 'center' }}>
            <div style={{ textAlign: 'center', minWidth: 44 }}>
              <div style={{ fontSize: 26, fontWeight: 700, color: maxSev?.farge }}>{confirmed.length}</div>
              <div style={{ fontSize: 9, color: T.textMuted, fontFamily: T.font, letterSpacing: '0.06em' }}>AVVIK</div>
            </div>
            <div style={{ width: 1, height: 36, background: T.border }} />
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: maxSev?.farge }}>Maks: {maxSev?.label} ({maxGrad}/5)</div>
              <div style={{ fontSize: 11, color: T.textMuted }}>Sortert kronologisk etter avstand</div>
            </div>
            <button onClick={() => navigate(`/manual/${id}`)}
              style={{ marginLeft: 'auto', padding: '8px 14px', border: `1.5px solid ${T.border}`, borderRadius: 8, background: T.card, color: T.textBody, fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans, whiteSpace: 'nowrap' }}>
              ✏️ Legg til avvik
            </button>
          </div>
        )}

        {/* ── AVVIKSLISTE ── */}
        <div style={{ marginBottom: 16 }}>
          {confirmed.length === 0 ? (
            <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '28px', textAlign: 'center' }}>
              <div style={{ fontSize: 36, marginBottom: 10 }}>✅</div>
              <div style={{ fontSize: 14, color: T.textBody, fontWeight: 600, marginBottom: 4 }}>Ingen avvik registrert</div>
              <button onClick={() => navigate(`/manual/${id}`)}
                style={{ marginTop: 12, padding: '10px 20px', border: `1.5px solid ${T.border}`, borderRadius: 8, background: T.card, color: T.textBody, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
                ✏️ Legg til avvik manuelt
              </button>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {confirmed.map((obs, i) => {
                const info = obsInfo(obs.type, obs.kode)
                const hasImg = !!obs.frameBase64
                const avstand = typeof obs.avstand === 'number' ? obs.avstand.toFixed(1) : obs.avstand
                const seekSec = obs.avstand && job.hastighet ? Math.round(obs.avstand / job.hastighet) : null
                return (
                  <div key={obs.id || i} style={{ background: T.card, border: `1px solid ${T.border}`, borderLeft: `4px solid ${info.farge}`, borderRadius: 12, display: 'flex', gap: 0, overflow: 'hidden', boxShadow: T.shadow }}>
                    {/* Thumbnail */}
                    <div
                      onClick={() => hasImg && setLightboxObs(obs)}
                      style={{ width: 88, minHeight: 72, flexShrink: 0, background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: hasImg ? 'pointer' : 'default', overflow: 'hidden' }}>
                      {hasImg
                        ? <img src={`data:image/jpeg;base64,${obs.frameBase64}`} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        : <span style={{ fontSize: 28 }}>{info.ikon}</span>}
                    </div>
                    {/* Info */}
                    <div style={{ padding: '10px 14px', flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap', marginBottom: 3 }}>
                        <span style={{ fontSize: 13, fontWeight: 700, color: T.textPrimary }}>{avstand}m</span>
                        <span style={{ fontSize: 12, fontWeight: 700, color: info.farge, fontFamily: T.font }}>{obs.kode}</span>
                        <span style={{ fontSize: 12, color: T.textBody }}>{obs.navn || info.navn}</span>
                        <span style={{ fontSize: 12, fontWeight: 700, color: sevColor(obs.grad), marginLeft: 'auto' }}>Grad {obs.grad}/5</span>
                      </div>
                      <div style={{ fontSize: 11, color: T.textMuted, marginBottom: obs.merknad ? 4 : 0 }}>
                        kl. {obs.klokke || '—'}
                        {seekSec !== null && videoUrl && (
                          <button onClick={() => seekTo(obs)}
                            style={{ marginLeft: 10, padding: '2px 8px', border: `1px solid ${T.accentBorder}`, borderRadius: 4, background: T.accentLight, color: T.accent, fontSize: 10, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                            ▶ {seekSec}s
                          </button>
                        )}
                      </div>
                      {obs.merknad && <div style={{ fontSize: 11, color: T.textMuted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{obs.merknad}</div>}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* ── AI VURDERING ── */}
        {confirmed.length > 0 && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '14px 16px', marginBottom: 16, boxShadow: T.shadow }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 8 }}>AI-VURDERING</div>
            <div style={{ fontSize: 13, lineHeight: 1.7, color: T.textBody, whiteSpace: 'pre-wrap' }}>
              {loadingReport ? <span style={{ color: T.textMuted }}>Genererer vurdering...</span> : reportText || <span style={{ color: T.textMuted }}>—</span>}
            </div>
          </div>
        )}

        {/* ── HANDLINGER ── */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
          <button
            onClick={() => !missingInfo && handleExport('pdf')}
            disabled={missingInfo}
            style={{ padding: '14px', border: 'none', borderRadius: 12, background: missingInfo ? T.border : 'linear-gradient(135deg,#065F46,#059669)', color: missingInfo ? T.textMuted : '#fff', fontSize: 14, fontWeight: 700, cursor: missingInfo ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
            {pdfLoading ? '...' : '↓ PDF'}
          </button>
          <button
            onClick={() => !missingInfo && handleExport('gemini')}
            disabled={missingInfo}
            style={{ padding: '14px', border: `1.5px solid ${missingInfo ? T.border : T.accentBorder}`, borderRadius: 12, background: missingInfo ? T.bg : T.accentLight, color: missingInfo ? T.textMuted : T.accent, fontSize: 14, fontWeight: 700, cursor: missingInfo ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
            ↓ Gemini-TV
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
          <button
            onClick={() => document.getElementById('video-file-input').click()}
            style={{ padding: '14px', border: `1.5px solid #DDD6FE`, borderRadius: 12, background: '#F5F3FF', color: '#7C3AED', fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            🎬 Se video
          </button>
          <input id="video-file-input" type="file" accept={ACCEPTED_VIDEO} style={{ display: 'none' }} onChange={e => handleVideoFile(e.target.files[0])} />

          {job.status !== 'ferdig' ? (
            <button onClick={handleMarkFerdig}
              style={{ padding: '14px', border: `1px solid ${T.border}`, borderRadius: 12, background: T.card, color: T.textMuted, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
              ✓ Merk fullført
            </button>
          ) : (
            <div style={{ padding: '14px', textAlign: 'center', fontSize: 13, color: T.success, fontWeight: 600 }}>✓ Fullført</div>
          )}
        </div>
      </div>

      {/* ── LIGHTBOX ── */}
      {lightboxObs && (
        <div onClick={() => setLightboxObs(null)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.9)', zIndex: 2000, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <img src={`data:image/jpeg;base64,${lightboxObs.frameBase64}`} alt=""
            style={{ maxWidth: '100%', maxHeight: '80vh', borderRadius: 10, objectFit: 'contain' }} />
          <div style={{ color: '#fff', marginTop: 12, fontSize: 14, fontWeight: 600 }}>
            {lightboxObs.avstand}m · {lightboxObs.kode} · {lightboxObs.navn} · Grad {lightboxObs.grad}/5
          </div>
          <button onClick={() => setLightboxObs(null)}
            style={{ marginTop: 16, padding: '10px 24px', border: 'none', borderRadius: 8, background: '#fff', color: '#000', fontSize: 14, fontWeight: 700, cursor: 'pointer' }}>
            Lukk
          </button>
        </div>
      )}

      {/* ── VIDEO MODAL ── */}
      {showVideoModal && videoUrl && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.85)', zIndex: 2000, display: 'flex', flexDirection: 'column', padding: 16, overflowY: 'auto' }}>
          <div style={{ background: T.card, borderRadius: 16, padding: 16, maxWidth: 680, margin: '0 auto', width: '100%' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Videoavspilling</div>
              <button onClick={() => setShowVideoModal(false)}
                style={{ background: 'none', border: 'none', fontSize: 22, color: T.textMuted, cursor: 'pointer' }}>✕</button>
            </div>
            <video ref={videoRef} src={videoUrl} controls style={{ width: '100%', borderRadius: 10, background: '#000', marginBottom: 14, maxHeight: 320 }} />
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.08em', marginBottom: 10 }}>HOPP TIL AVVIK</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {confirmed.map((obs, i) => {
                const info = obsInfo(obs.type, obs.kode)
                const sec = obs.avstand && job.hastighet ? Math.round(obs.avstand / job.hastighet) : null
                return (
                  <button key={i} onClick={() => seekTo(obs)}
                    style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 14px', border: `1px solid ${T.border}`, borderRadius: 10, background: T.bg, cursor: 'pointer', fontFamily: T.fontSans, textAlign: 'left' }}>
                    <span style={{ fontSize: 20 }}>{info.ikon}</span>
                    <span style={{ fontSize: 13, color: T.textBody, flex: 1 }}>{obs.avstand}m · {obs.kode} · {obs.navn || info.navn}</span>
                    {sec !== null && <span style={{ fontSize: 12, color: T.accent, fontWeight: 700, fontFamily: T.font }}>▶ {sec}s</span>}
                  </button>
                )
              })}
            </div>
          </div>
        </div>
      )}

      <BottomNav />
    </div>
  )
}
