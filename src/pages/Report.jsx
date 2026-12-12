import { useState, useEffect, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob, getSettings } from '../lib/storage.js'
import { SEVERITY } from '../constants/observations.js'
import { downloadPdf } from '../lib/exportPdf.js'
import { generateReport } from '../lib/ai.js'
import { loadReviewImage } from '../lib/findingsStore.js'
import { confirmedReportObservations, observationFrameTime, reportImageUrl } from '../lib/reportContext.js'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'

function fmtDist(m) {
  if (m == null || m === '') return ''
  return parseFloat(m).toFixed(2).replace('.', ',') + 'm'
}

function sevColor(grad) {
  return SEVERITY.find(s => s.grad === grad)?.farge || '#757575'
}

// Determines row background for observation table
function obsRowStyle(obs) {
  // Info codes (no grade = structural defect)
  const infoCodes = ['SI', 'IF', 'RE', 'IA-A', 'IAA', 'TK-PG', 'VAA']
  if (infoCodes.includes(obs.kode)) return { background: '#fff', color: '#212121' }
  if (obs.grad >= 4) return { background: '#FFEBEE', color: '#B71C1C' }
  if (obs.grad >= 2) return { background: '#F3E5F5', color: '#4A148C' }
  return { background: '#fff', color: '#212121' }
}

// Simple SVG pipe diagram
function PipeDiagram({ observations, totalLength }) {
  const HEIGHT = Math.max(120, observations.length * 22 + 40)
  const cx = 20
  const topY = 20
  const botY = HEIGHT - 20
  const lineH = botY - topY

  const getY = (dist) => {
    if (!totalLength || totalLength === 0) return topY + lineH * 0.5
    return topY + (parseFloat(dist) / parseFloat(totalLength)) * lineH
  }

  return (
    <svg width="44" height={HEIGHT} style={{ flexShrink: 0 }}>
      {/* Pipe line */}
      <line x1={cx} y1={topY} x2={cx} y2={botY} stroke="#90A4AE" strokeWidth="2" />
      {/* Start cap */}
      <circle cx={cx} cy={topY} r="6" fill="#90A4AE" />
      <text x={cx + 8} y={topY + 4} fontSize="8" fill="#607D8B">SI</text>
      {/* End cap */}
      <circle cx={cx} cy={botY} r="4" fill="#90A4AE" />

      {observations.map((obs, i) => {
        const y = getY(obs.avstand || 0)
        const infoCodes = ['SI', 'IF', 'RE', 'IA-A', 'IAA', 'TK-PG', 'VAA']
        const isInfo = infoCodes.includes(obs.kode)
        const col = isInfo ? '#1565C0' : obs.grad >= 4 ? '#C62828' : '#7B1FA2'
        return (
          <g key={obs.id || i}>
            <line x1={cx - 8} y1={y} x2={cx + 8} y2={y} stroke={col} strokeWidth="1.5" />
            <circle cx={cx} cy={y} r="3" fill={col} />
          </g>
        )
      })}
    </svg>
  )
}

function SegmentReport({ job, seg, onLightbox, videoUrl, onSeek }) {
  const obs = (seg.obs || []).filter(o => o.status === 'confirmed').sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
  const scale = seg.lengde > 0 ? `1:${Math.round(seg.lengde * 100 / 1.5)}` : ''

  const cellStyle = { border: '1px solid #BDBDBD', padding: '6px 8px', fontSize: 11, verticalAlign: 'top' }
  const headCell = { ...cellStyle, background: '#ECEFF1', fontWeight: 700, fontSize: 10, letterSpacing: '0.04em' }

  return (
    <div style={{ marginBottom: 32 }}>
      {/* Segment title */}
      <h2 style={{ fontSize: 22, fontWeight: 700, textAlign: 'center', color: '#212121', marginBottom: 16 }}>
        {seg.navn || `${seg.fraKum || 'Segment'}`}
      </h2>

      {/* Info table */}
      <table style={{ width: '100%', borderCollapse: 'collapse', marginBottom: 2, fontSize: 11 }}>
        <tbody>
          <tr>
            {[['Dato', job.dato], ['Oppdragsgiver', job.kunde], ['Kontakt', job.kontakt], ['Operatør', job.operatør], ['Adresse', job.addr], ['Standard', seg.standard || 'T25:2012 og 234:2018']].map(([l, v]) => (
              <td key={l} style={{ ...cellStyle, width: '16.6%' }}>
                <div style={{ color: '#757575', fontSize: 9, marginBottom: 2 }}>{l}</div>
                <div style={{ fontWeight: 600 }}>{v || '—'}</div>
              </td>
            ))}
          </tr>
          <tr>
            <td colSpan={2} style={cellStyle}><span style={{ color: '#757575', fontSize: 9 }}>Fra</span><br /><strong>{seg.fraKum || '—'}</strong></td>
            <td colSpan={2} style={cellStyle}><span style={{ color: '#757575', fontSize: 9 }}>Til</span><br /><strong>{seg.tilKum || '—'}</strong></td>
            <td colSpan={2} style={cellStyle}><span style={{ color: '#757575', fontSize: 9 }}>Retning</span><br /><strong>{seg.retning || '—'}</strong></td>
          </tr>
          <tr>
            {[['Dimensjon', seg.dim ? `${seg.dim}` : '—'], ['Material', seg.material], ['Avrenning', seg.avrenning], ['Rørtype', seg.rorBruk], ['Forarbeid', seg.forarbeid], ['Kameratype', seg.kameratype]].map(([l, v]) => (
              <td key={l} style={{ ...cellStyle, width: '16.6%' }}>
                <div style={{ color: '#757575', fontSize: 9, marginBottom: 2 }}>{l}</div>
                <div style={{ fontWeight: 600 }}>{v || '—'}</div>
              </td>
            ))}
          </tr>
        </tbody>
      </table>

      {/* Anmerkning */}
      <div style={{ border: '1px solid #BDBDBD', borderTop: 'none', padding: '6px 8px', fontSize: 11, minHeight: 24, marginBottom: 8 }}>
        <span style={{ color: '#757575', fontSize: 9 }}>Anmerkning</span>
      </div>

      {/* Observation table */}
      {obs.length > 0 && (
        <div style={{ display: 'flex', gap: 0, alignItems: 'flex-start', marginBottom: 8 }}>
          {/* Scale + pipe diagram */}
          <div style={{ flexShrink: 0, marginRight: 4 }}>
            {scale && <div style={{ fontSize: 9, color: '#757575', textAlign: 'center', marginBottom: 4 }}>{scale}</div>}
            <PipeDiagram observations={obs} totalLength={seg.lengde} />
          </div>

          {/* Table */}
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr>
                {['Posisjon', 'Kode', 'Observasjon', 'Gradering', 'Bilder'].map(h => (
                  <th key={h} style={headCell}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {obs.map((o, i) => {
                const { background, color } = obsRowStyle(o)
                const isDefect = o.grad && o.grad > 0 && !['SI','IF','RE','IA-A','IAA','TK-PG','VAA'].includes(o.kode)
                return (
                  <tr key={o.id || i} style={{ background }}>
                    <td style={{ ...cellStyle, color, fontWeight: isDefect ? 700 : 400, whiteSpace: 'nowrap' }}>
                      {fmtDist(o.avstand)}{o.avstandKilde === 'estimat' && <span title="Estimert fra tid × hastighet, ikke lest av inspektør"> (est.)</span>}
                    </td>
                    <td style={{ ...cellStyle, color, fontWeight: 700 }}>{o.kode}</td>
                    <td style={{ ...cellStyle, color }}>
                      {o.navn || o.type}
                      {o.klokke && o.klokke !== '12' ? `, Kl ${o.klokke}` : ''}
                      {o.merknad ? ` — ${o.merknad}` : ''}
                    </td>
                    <td style={{ ...cellStyle, color: isDefect ? sevColor(o.grad) : color, fontWeight: 700, textAlign: 'center' }}>
                      {isDefect ? o.grad : ''}
                    </td>
                    <td style={{ ...cellStyle, padding: '4px' }}>
                      {o.frameBase64 ? (
                        <img
                          src={reportImageUrl(o.frameBase64)}
                          style={{ width: 48, height: 36, objectFit: 'cover', cursor: 'pointer', borderRadius: 3 }}
                          onClick={() => onLightbox(o)}
                        />
                      ) : null}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Sammendrag */}
      <div style={{ border: '1px solid #BDBDBD', padding: '6px 8px', fontSize: 11, minHeight: 24, marginBottom: 16 }}>
        <div style={{ color: '#757575', fontSize: 9, marginBottom: 4 }}>Sammendrag</div>
      </div>

      {/* Photos */}
      {obs.filter(o => o.frameBase64).length > 0 && (
        <>
          <h3 style={{ fontSize: 18, fontWeight: 700, textAlign: 'center', color: '#212121', marginBottom: 12 }}>
            Foto fra {seg.navn || seg.fraKum}
          </h3>
          {obs.filter(o => o.frameBase64).map((o, i) => (
            <div key={o.id || i} style={{ border: '1px solid #E0E0E0', borderRadius: 4, marginBottom: 12, overflow: 'hidden' }}>
              <img
                src={reportImageUrl(o.frameBase64)}
                style={{ width: '100%', display: 'block', cursor: 'pointer' }}
                onClick={() => onLightbox(o)}
              />
              <div style={{ padding: '6px 10px', fontSize: 12, color: '#424242', borderTop: '1px solid #E0E0E0', background: '#FAFAFA' }}>
                {o.kode} {fmtDist(o.avstand)} {o.navn}
                {o.grad ? `, Gradering ${o.grad}` : ''}
                {o.klokke ? `, Kl ${o.klokke}` : ''}
              </div>
            </div>
          ))}
        </>
      )}

      {/* Video links per segment */}
      {videoUrl && obs.length > 0 && (
        <div style={{ marginBottom: 16 }}>
          {obs.map((o, i) => (
            <button key={o.id || i} onClick={() => onSeek(o)} disabled={observationFrameTime(o) == null} title={observationFrameTime(o) == null ? 'Tidspunkt for bildet er ikke registrert' : undefined}
              style={{ marginRight: 8, marginBottom: 6, padding: '5px 12px', background: '#E3F2FD', color: '#1565C0', border: '1px solid #90CAF9', borderRadius: 6, fontSize: 12, cursor: 'pointer', fontFamily: T.fontSans }}>
              ▶ {fmtDist(o.avstand)} {o.kode}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function Report() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [job, setJob] = useState(() => getJob(id))
  const [images, setImages] = useState({})
  const [reportText, setReportText] = useState('')
  const [reportError, setReportError] = useState('')
  const [loadingReport, setLoadingReport] = useState(false)
  const [pdfLoading, setPdfLoading] = useState(false)
  const [lightboxObs, setLightboxObs] = useState(null)
  const [showVideoModal, setShowVideoModal] = useState(false)
  const [videoUrl, setVideoUrl] = useState(null)
  const videoRef = useRef()
  const settings = getSettings()

  useEffect(() => {
    let cancelled = false
    const keys = [...new Set((job?.segmenter || []).flatMap(segment =>
      (segment.obs || []).filter(o => o.status === 'confirmed' && !o.frameBase64 && o.frameStorageKey)
        .map(o => o.frameStorageKey)))]
    Promise.all(keys.map(async key => {
      try { return [key, { data: await loadReviewImage(key) }] }
      catch { return [key, { error: true }] }
    })).then(entries => {
      if (!cancelled) setImages(Object.fromEntries(entries))
    })
    return () => { cancelled = true }
  }, [job])

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Oppdrag ikke funnet</div>

  const segs = (job.segmenter || []).map(seg => ({ ...seg, obs: (seg.obs || []).map(o => {
    const stored = images[o.frameStorageKey]
    return o.frameBase64 || !o.frameStorageKey ? o : { ...o, frameBase64: stored?.data || null, imageLoadError: !!stored?.error }
  }) }))
  const imagesPending = (job.segmenter || []).some(seg =>
    (seg.obs || []).some(o => o.status === 'confirmed' && !o.frameBase64 && o.frameStorageKey && !images[o.frameStorageKey]))
  const allObs = segs.flatMap(seg => (seg.obs || []).filter(o => o.status === 'confirmed'))
  const handleGenerateReport = async () => {
    const observations = confirmedReportObservations(job)
    setLoadingReport(true)
    setReportError('')
    try { setReportText(await generateReport(job, observations)) }
    catch (error) { setReportError(error.message || 'Kunne ikke generere vurdering.') }
    finally { setLoadingReport(false) }
  }
  const handlePdf = async () => {
    setPdfLoading(true)
    try {
      const warnings = await downloadPdf({ ...job, segmenter: segs }, reportText)
      if (warnings.length) alert(`PDF ble opprettet, men noen bilder mangler:\n${warnings.join('\n')}`)
    }
    catch (e) { alert('PDF-feil: ' + e.message) }
    finally { setPdfLoading(false) }
  }

  const handleMarkDone = () => {
    const next = job.status === 'sendt' ? 'aktiv' : job.status === 'fullfort' ? 'sendt' : 'fullfort'
    const updated = { ...job, status: next }
    saveJob(updated)
    setJob(updated)
  }

  const handleVideoFile = (file) => {
    if (!file) return
    if (videoUrl) URL.revokeObjectURL(videoUrl)
    setVideoUrl(URL.createObjectURL(file))
  }

  const seekTo = (obs) => {
    if (!videoRef.current) return
    const time = observationFrameTime(obs)
    if (time == null) return
    videoRef.current.currentTime = time
    videoRef.current.play()
  }

  const statusLabel = { aktiv: 'AKTIV', fullfort: 'FULLFØRT', sendt: 'SENDT' }[job.status] || 'AKTIV'
  const statusColor = job.status === 'sendt' ? '#1B5E20' : job.status === 'fullfort' ? '#2E7D32' : T.accent

  return (
    <div style={{ minHeight: '100vh', background: '#F5F5F5', fontFamily: T.fontSans }}>

      {/* ── TOP HEADER (logo + company) ── */}
      <div style={{ background: '#fff', borderBottom: '1px solid #E0E0E0', padding: '10px 16px', display: 'flex', alignItems: 'center', gap: 12 }}>
        {settings.firmaLogo ? (
          <img src={settings.firmaLogo} style={{ height: 44, objectFit: 'contain' }} alt="logo" />
        ) : (
          <div style={{ fontSize: 13, fontWeight: 700, color: '#212121' }}>{job.firma || settings.firma || 'Firma'}</div>
        )}
        <div style={{ flex: 1, borderLeft: '1px solid #E0E0E0', paddingLeft: 12 }}>
          <div style={{ fontSize: 13, fontWeight: 700, color: '#212121' }}>OPPDRAG ID {job.vaarRef ? `#${job.vaarRef}` : `#${job.id?.slice(-6)}`}</div>
        </div>
        <div style={{ textAlign: 'right', fontSize: 11, color: '#616161' }}>
          {settings.firmaNavn || job.firma || ''}<br />
          {settings.firmaTelefon && `Tlf: ${settings.firmaTelefon}`}<br />
          {settings.firmaWebsite}<br />
          {settings.firmaEpost}
        </div>
        {/* Buttons */}
        <div style={{ display: 'flex', gap: 8, marginLeft: 8 }}>
          <button onClick={() => setShowVideoModal(true)}
            style={{ width: 44, height: 44, borderRadius: 22, background: '#1565C0', color: '#fff', border: 'none', fontSize: 18, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            🎬
          </button>
          <button onClick={handlePdf} disabled={pdfLoading || imagesPending}
            style={{ width: 44, height: 44, borderRadius: 22, background: '#C62828', color: '#fff', border: 'none', fontSize: 16, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            {pdfLoading ? '…' : 'PDF'}
          </button>
        </div>
      </div>

      <div style={{ maxWidth: 760, margin: '0 auto', padding: '20px 16px 100px' }}>

        {imagesPending && <p role="status">Henter lagrede observasjonsbilder …</p>}
        {Object.values(images).some(image => image.error) && (
          <p role="alert">Ett eller flere lagrede observasjonsbilder kunne ikke hentes. Kontroller bildene før rapporten brukes.</p>
        )}

        {/* ── RAPPORT HEADING ── */}
        <div style={{ background: '#fff', border: '1px solid #E0E0E0', borderRadius: 4, padding: '20px 24px', marginBottom: 20 }}>
          <h1 style={{ fontSize: 28, fontWeight: 700, margin: '0 0 4px' }}>Rapport</h1>
          <h2 style={{ fontSize: 20, fontWeight: 400, margin: '0 0 20px', color: '#424242' }}>Rørinspeksjon</h2>

          {/* Summary table */}
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, marginBottom: 16 }}>
            <tbody>
              {[
                ['Utført', job.dato],
                ['Lokasjon', job.addr],
                ['Vår ref.', job.vaarRef || '—'],
                ['Kunde', job.kunde],
                ['Kontakt', job.kontakt],
                ['Epost', job.epost],
                ['Telefon', job.telefon],
                ['Merking', job.merking],
                ['Operatør', job.operatør],
                ['Til stede', job.tilStede],
              ].filter(([, v]) => v).map(([label, value]) => (
                <tr key={label}>
                  <td style={{ width: 100, padding: '4px 0', fontWeight: 700, color: '#212121', fontSize: 13 }}>{label}</td>
                  <td style={{ padding: '4px 8px', color: '#424242', fontSize: 13 }}>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {/* Status */}
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 16 }}>
            <span style={{ fontSize: 12, fontWeight: 700, padding: '5px 14px', borderRadius: 4, background: statusColor, color: '#fff' }}>
              {statusLabel}
            </span>
            <button onClick={handleMarkDone}
              style={{ fontSize: 12, padding: '5px 14px', background: '#ECEFF1', color: '#424242', border: 'none', borderRadius: 4, cursor: 'pointer', fontFamily: T.fontSans }}>
              {job.status === 'sendt' ? '↩ Angre sendt' : job.status === 'fullfort' ? '✉ Merk sendt' : '✓ Merk fullført'}
            </button>
            <button onClick={() => navigate(`/job/${id}`)}
              style={{ fontSize: 12, padding: '5px 14px', background: '#ECEFF1', color: '#424242', border: 'none', borderRadius: 4, cursor: 'pointer', fontFamily: T.fontSans }}>
              ✎ Rediger
            </button>
          </div>

          {/* Beskrivelse */}
          <div style={{ marginBottom: 16 }}>
            <button onClick={handleGenerateReport} disabled={loadingReport}>
              Generer AI-vurdering
            </button>
            <div style={{ fontSize: 12, color: T.textMuted, marginTop: 4 }}>
              Kan sende oppdrags- og observasjonstekst til valgt AI-leverandør. Bilder sendes ikke av denne funksjonen.
            </div>
            {reportError && <p role="alert">{reportError}</p>}
          </div>
          {(reportText || loadingReport) && (
            <div style={{ marginBottom: 16 }}>
              <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 8 }}>Beskrivelse</h3>
              {loadingReport ? (
                <div style={{ color: T.textMuted, fontSize: 13 }}>Genererer AI-vurdering…</div>
              ) : (
                <div style={{ fontSize: 13, color: '#424242', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{reportText}</div>
              )}
            </div>
          )}

          {/* Innhold */}
          {segs.length > 1 && (
            <div>
              <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>Innhold:</h3>
              {segs.map(s => (
                <a key={s.id} href={`#seg-${s.id}`}
                  style={{ display: 'block', color: '#1565C0', fontSize: 13, marginBottom: 4, textDecoration: 'none' }}>
                  {s.navn || s.fraKum}
                </a>
              ))}
            </div>
          )}
        </div>

        {/* ── SEGMENTS ── */}
        {segs.map(seg => (
          <div key={seg.id} id={`seg-${seg.id}`} style={{ background: '#fff', border: '1px solid #E0E0E0', borderRadius: 4, padding: '20px 16px', marginBottom: 20 }}>
            <SegmentReport
              job={job} seg={seg}
              onLightbox={setLightboxObs} videoUrl={videoUrl} onSeek={seekTo}
            />
          </div>
        ))}

        {/* Add obs button */}
        <button onClick={() => navigate(`/job/${id}`)}
          style={{ padding: '12px 20px', background: T.card, color: T.accent, border: `1.5px solid ${T.accentBorder}`, borderRadius: 10, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, marginBottom: 16 }}>
          + Legg til segment / observasjoner
        </button>
      </div>

      {/* ── LIGHTBOX ── */}
      {lightboxObs && (
        <div onClick={() => setLightboxObs(null)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.92)', zIndex: 500, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <img src={reportImageUrl(lightboxObs.frameBase64)} style={{ maxWidth: '100%', maxHeight: '80vh', borderRadius: 8 }} />
          <div style={{ marginTop: 12, fontSize: 14, color: '#fff', textAlign: 'center' }}>
            {lightboxObs.kode} · {fmtDist(lightboxObs.avstand)} · {lightboxObs.navn}
            {lightboxObs.grad ? ` · Grad ${lightboxObs.grad}` : ''}
          </div>
          <button onClick={() => setLightboxObs(null)} style={{ marginTop: 16, padding: '8px 24px', background: 'rgba(255,255,255,0.15)', color: '#fff', border: '1px solid rgba(255,255,255,0.3)', borderRadius: 8, cursor: 'pointer', fontFamily: T.fontSans }}>Lukk</button>
        </div>
      )}

      {/* ── VIDEO MODAL ── */}
      {showVideoModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.75)', zIndex: 400, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: '#fff', borderRadius: 14, padding: 20, width: '100%', maxWidth: 560 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
              <div style={{ fontSize: 16, fontWeight: 700 }}>🎬 Videoavspilling</div>
              <button onClick={() => setShowVideoModal(false)} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>
            {!videoUrl ? (
              <>
                <p style={{ fontSize: 13, color: T.textMuted, marginBottom: 12 }}>Velg videofilen for å spille av med tidsstempler</p>
                <input type="file" accept={ACCEPTED_VIDEO} onChange={e => handleVideoFile(e.target.files[0])} style={{ fontSize: 13 }} />
              </>
            ) : (
              <>
                <video ref={videoRef} src={videoUrl} controls style={{ width: '100%', borderRadius: 8, marginBottom: 12, maxHeight: 300 }} />
                <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 8 }}>Klikk ▶ for å hoppe til observasjon:</p>
                <div style={{ maxHeight: 200, overflowY: 'auto' }}>
                  {allObs.map((o, i) => (
                    <button key={o.id || i} onClick={() => seekTo(o)} disabled={observationFrameTime(o) == null} title={observationFrameTime(o) == null ? 'Tidspunkt for bildet er ikke registrert' : undefined}
                      style={{ display: 'block', width: '100%', textAlign: 'left', padding: '8px 12px', background: '#F5F5F5', border: 'none', borderBottom: '1px solid #E0E0E0', cursor: 'pointer', fontSize: 13, fontFamily: T.fontSans }}>
                      ▶ {fmtDist(o.avstand)} — {o.kode} {o.navn}
                    </button>
                  ))}
                </div>
                <button onClick={() => { URL.revokeObjectURL(videoUrl); setVideoUrl(null) }}
                  style={{ marginTop: 10, padding: '6px 16px', background: T.dangerLight, color: T.danger, border: 'none', borderRadius: 6, cursor: 'pointer', fontSize: 12 }}>
                  Fjern video
                </button>
              </>
            )}
          </div>
        </div>
      )}

      <BottomNav />
    </div>
  )
}
