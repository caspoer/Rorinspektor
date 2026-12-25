import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { saveJob, getSettings, getFrameInterval } from '../lib/storage.js'
import {
  DIMENSJONER, MATERIALER, AVRENNING_TYPER, RORBUK_TYPER,
  FORARBEID_TYPER, RETNING_TYPER, KAMERA_TYPER, INSPEKSJONSMETODER,
  INSPEKSJONSFORMAL, LENGDEREFERANSER, RORFORMER,
} from '../constants/observations.js'
import { extractFrames } from '../lib/frameExtractor.js'
import { analyzeFrames } from '../lib/ai.js'
import { useAiSetupProblem } from '../lib/aiApi.js'
import { searchAddresses } from '../lib/addressApi.js'
import Icon from '../components/Icon.jsx'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'
const today = new Date().toISOString().split('T')[0]

function Field({ label, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <label style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>{label.toUpperCase()}</label>
      {children}
    </div>
  )
}

const inputStyle = {
  width: '100%', padding: '11px 14px', boxSizing: 'border-box',
  background: T.input, border: `1.5px solid ${T.inputBorder}`,
  borderRadius: 8, color: T.textPrimary, fontSize: 14,
  fontFamily: T.fontSans, outline: 'none',
}

function Select({ value, onChange, options }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)}
      style={{ ...inputStyle, cursor: 'pointer' }}>
      <option value="">— velg —</option>
      {options.map(o => {
        const val = typeof o === 'string' ? o : (o.kode || o)
        const lbl = typeof o === 'string' ? o : (o.label || o.kode)
        return <option key={val} value={val}>{lbl}</option>
      })}
    </select>
  )
}

const SectionHead = ({ label }) => (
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
  const [addrSuggestions, setAddrSuggestions] = useState([])
  const [showSuggestions, setShowSuggestions] = useState(false)

  // Oppdrag fields
  const [oppdrag, setOppdrag] = useState({
    addr: '', kunde: '', kontakt: '', firma: settings.firma || '',
    operatør: settings.operatør || '', epost: '', telefon: '',
    merking: '', tilStede: '', vaarRef: '', dato: today,
  })

  // Segment fields (first segment)
  const [seg, setSeg] = useState({
    navn: '', fraKum: '', tilKum: '', retning: 'Medstrøms',
    ledId: '', dim: '150', material: 'Plast', avrenning: '',
    rorBruk: '', forarbeid: '', kameratype: '', lengde: '',
    hastighet: '0.10', standard: 'Norsk Vann 234/2018',
    inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
    inspeksjonsformal: 'Tilstandskontroll',
    lengdeReferanse: 'Senter kumlokk', overflateforhold: '',
    rorform: 'Sirkulær', lagringsmedium: 'Digital video',
    lagringsreferanse: '', generellKommentar: '',
  })

  const setO = (k, v) => setOppdrag(p => ({ ...p, [k]: v }))
  const setS = (k, v) => setSeg(p => ({ ...p, [k]: v }))

  const aiSetupProblem = useAiSetupProblem()

  useEffect(() => {
    const timer = setTimeout(async () => {
      if (oppdrag.addr.length >= 3) {
        const results = await searchAddresses(oppdrag.addr)
        setAddrSuggestions(results)
        setShowSuggestions(results.length > 0)
      } else {
        setAddrSuggestions([])
        setShowSuggestions(false)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [oppdrag.addr])

  useEffect(() => {
    const h = (e) => { if (addrWrapRef.current && !addrWrapRef.current.contains(e.target)) setShowSuggestions(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])

  const handleFile = (file) => {
    if (!file) return
    setVideoFile(file)
    setVideoUrl(URL.createObjectURL(file))
    setError(null)
  }

  const buildOppdrag = (firstSeg) => ({
    id: `JOB-${Date.now()}`,
    ...oppdrag,
    status: 'aktiv',
    createdAt: new Date().toISOString(),
    segmenter: [firstSeg],
  })

  const buildSeg = () => ({
    id: `SEG-${Date.now()}`,
    ...seg,
    lengde: parseFloat(seg.lengde) || 0,
    hastighet: parseFloat(seg.hastighet) || 0.1,
    obs: [],
  })

  const startAnalysis = async () => {
    if (!videoFile || phase !== 'idle') return
    const segment = buildSeg()
    const job = buildOppdrag(segment)
    saveJob(job)
    setError(null)
    try {
      setPhase('extracting')
      const frames = await extractFrames(videoFile, getFrameInterval(), segment.hastighet, (cur, total) => {
        setFrameProgress({ cur, total })
      })
      if (frames.length === 0) {
        setError('Ingen frames funnet. Prøv MP4 (H.264) eller AVI (MJPEG).')
        setPhase('idle')
        return
      }
      setPhase('analyzing')
      setBatchProgress({ cur: 0, total: Math.ceil(frames.length / 5) })
      const jobInfo = { rortype: segment.material, dim: segment.dim }
      const findings = await analyzeFrames(frames, jobInfo, (cur, total) => {
        setBatchProgress({ cur, total })
      })
      sessionStorage.setItem(`findings_${job.id}_${segment.id}`, JSON.stringify(findings))
      setPhase('done')
      setTimeout(() => navigate(`/review/${job.id}/${segment.id}`), 400)
    } catch (err) {
      setError(err.message)
      setPhase('idle')
    }
  }

  const startManual = () => {
    const segment = buildSeg()
    const job = buildOppdrag(segment)
    saveJob(job)
    navigate(`/manual/${job.id}/${segment.id}`)
  }

  const createAndGoToJob = () => {
    const segment = buildSeg()
    const job = buildOppdrag(segment)
    saveJob(job)
    navigate(`/job/${job.id}`)
  }

  const pct = phase === 'extracting'
    ? (frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0)
    : (batchProgress.total > 0 ? (batchProgress.cur / batchProgress.total) * 100 : 0)

  const phaseLabel = phase === 'extracting'
    ? `Trekker ut frames... ${frameProgress.cur}/${frameProgress.total}`
    : phase === 'analyzing'
    ? `Analyserer... ${batchProgress.cur}/${batchProgress.total} batches`
    : phase === 'done' ? '✓ Analyse fullført!' : ''

  const isRunning = phase !== 'idle'
  const canStart = !!videoFile && !isRunning

  const chooseGalleryVideo = () => galleryRef.current?.click()
  const recordVideo = () => cameraRef.current?.click()

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 600, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Nytt oppdrag</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>Fyll inn info og last opp video for analyse</p>
        </div>

        {/* ── VIDEO UPLOAD ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 16, marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>LAST OPP CCTV-VIDEO</div>

          {aiSetupProblem && (
            <div style={{ background: T.warningLight, border: '1px solid #FCD34D', borderRadius: 8, padding: '10px 14px', marginBottom: 12, fontSize: 12, color: T.warning, display: 'flex', gap: 8, alignItems: 'center' }}>
              ⚠️ <span>{aiSetupProblem}</span>
            </div>
          )}

          {!videoFile ? (
            <>
              <input ref={galleryRef} type="file" accept={ACCEPTED_VIDEO} style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
              <input ref={cameraRef} type="file" accept={ACCEPTED_VIDEO} capture="environment" style={{ display: 'none' }} onChange={e => handleFile(e.target.files[0])} />
              <div style={{ display: 'flex', gap: 12, marginBottom: 10 }}>
                <button onClick={chooseGalleryVideo} style={{
                  flex: 1, padding: '18px 12px', border: `1.5px solid ${T.accent}30`, borderRadius: 14,
                  background: `${T.accent}0C`, color: T.accent, cursor: 'pointer', fontFamily: T.fontSans,
                  fontSize: 14, fontWeight: 700, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 9,
                }}>
                  <Icon name="folder" size={28} strokeWidth={1.6} /><span>Velg fra galleri</span>
                </button>
                <button onClick={recordVideo} style={{
                  flex: 1, padding: '18px 12px', border: `1.5px solid ${T.accentWarm}30`, borderRadius: 14,
                  background: `${T.accentWarm}0C`, color: T.accentWarm, cursor: 'pointer', fontFamily: T.fontSans,
                  fontSize: 14, fontWeight: 700, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 9,
                }}>
                  <Icon name="camera" size={28} strokeWidth={1.6} /><span>Ta opp video</span>
                </button>
              </div>
              <div style={{ fontSize: 11, color: T.textMuted, textAlign: 'center' }}>MP4, MOV, AVI (MJPEG), MKV, WebM</div>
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
                <div style={{ height: '100%', borderRadius: 6, transition: 'width 0.3s', background: phase === 'done' ? T.success : `linear-gradient(90deg, ${T.accentDark}, ${T.accent})`, width: `${phase === 'done' ? 100 : pct}%` }} />
              </div>
            </div>
          )}

          {error && (
            <div style={{ background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, borderRadius: 8, padding: '10px 14px', marginTop: 12, fontSize: 13, color: T.danger }}>{error}</div>
          )}
        </div>

        {/* ── OPPDRAGSINFO ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 16, marginBottom: 16, boxShadow: T.shadow }}>
          <SectionHead label="OPPDRAGSINFO" />

          <Field label="Adresse">
            <div ref={addrWrapRef} style={{ position: 'relative' }}>
              <input style={inputStyle} value={oppdrag.addr} onChange={e => setO('addr', e.target.value)}
                placeholder="Gateveien 1, 0000 By" autoComplete="off"
                onFocus={() => addrSuggestions.length > 0 && setShowSuggestions(true)} />
              {showSuggestions && (
                <div style={{ position: 'absolute', top: '100%', left: 0, right: 0, background: T.card, border: `1.5px solid ${T.accentBorder}`, borderRadius: 8, boxShadow: T.shadowMd, zIndex: 100, overflow: 'hidden', marginTop: 2 }}>
                  {addrSuggestions.map((s, i) => (
                    <button key={i} onMouseDown={() => { setO('addr', s); setShowSuggestions(false) }}
                      style={{ display: 'block', width: '100%', padding: '11px 14px', textAlign: 'left', background: 'none', border: 'none', borderBottom: i < addrSuggestions.length - 1 ? `1px solid ${T.borderLight}` : 'none', color: T.textBody, fontSize: 13, cursor: 'pointer', fontFamily: T.fontSans }}>
                      📍 {s}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </Field>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Oppdragsgiver (kunde)">
              <input style={inputStyle} value={oppdrag.kunde} onChange={e => setO('kunde', e.target.value)} placeholder="Firma AS" />
            </Field>
            <Field label="Kontaktperson">
              <input style={inputStyle} value={oppdrag.kontakt} onChange={e => setO('kontakt', e.target.value)} placeholder="Navn Navnesen" />
            </Field>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Utfører (firma)">
              <input style={inputStyle} value={oppdrag.firma} onChange={e => setO('firma', e.target.value)} placeholder="Rørentreprenør AS" />
            </Field>
            <Field label="Operatør">
              <input style={inputStyle} value={oppdrag.operatør} onChange={e => setO('operatør', e.target.value)} placeholder="Navn Navnesen" />
            </Field>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Epost">
              <input style={inputStyle} type="email" value={oppdrag.epost} onChange={e => setO('epost', e.target.value)} placeholder="post@firma.no" />
            </Field>
            <Field label="Telefon">
              <input style={inputStyle} type="tel" value={oppdrag.telefon} onChange={e => setO('telefon', e.target.value)} placeholder="91234567" />
            </Field>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Oppdragsreferanse (ID)">
              <input style={inputStyle} value={oppdrag.vaarRef} onChange={e => setO('vaarRef', e.target.value)} placeholder="#ML3129" />
            </Field>
            <Field label="Dato">
              <input style={inputStyle} type="date" value={oppdrag.dato} onChange={e => setO('dato', e.target.value)} />
            </Field>
          </div>
        </div>

        {/* ── SEGMENT 1 ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 16, marginBottom: 20, boxShadow: T.shadow }}>
          <SectionHead label="SEGMENT / RØRSTREKK" />
          <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 12, marginTop: 0 }}>Første segment. Du kan legge til flere etter opprettelse.</p>

          <Field label="Navn på segment">
            <input style={inputStyle} value={seg.navn} onChange={e => setS('navn', e.target.value)} placeholder="Fra sluk bad, Tak terrasse sluk, ..." />
          </Field>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Fra">
              <input style={inputStyle} value={seg.fraKum} onChange={e => setS('fraKum', e.target.value)} placeholder="Fra sluk bad" />
            </Field>
            <Field label="Til">
              <input style={inputStyle} value={seg.tilKum} onChange={e => setS('tilKum', e.target.value)} placeholder="til stamme" />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Retning">
              <Select value={seg.retning} onChange={v => setS('retning', v)} options={RETNING_TYPER} />
            </Field>
            <Field label="Lednings-ID">
              <input style={inputStyle} value={seg.ledId} onChange={e => setS('ledId', e.target.value)} placeholder="LED-001" />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Dimensjon (mm)">
              <Select value={seg.dim} onChange={v => setS('dim', v)} options={DIMENSJONER} />
            </Field>
            <Field label="Material">
              <Select value={seg.material} onChange={v => setS('material', v)} options={MATERIALER} />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Avrenning">
              <Select value={seg.avrenning} onChange={v => setS('avrenning', v)} options={AVRENNING_TYPER} />
            </Field>
            <Field label="Rørtype (bruk)">
              <Select value={seg.rorBruk} onChange={v => setS('rorBruk', v)} options={RORBUK_TYPER} />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Forarbeid">
              <Select value={seg.forarbeid} onChange={v => setS('forarbeid', v)} options={FORARBEID_TYPER} />
            </Field>
            <Field label="Kameratype">
              <Select value={seg.kameratype} onChange={v => setS('kameratype', v)} options={KAMERA_TYPER} />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Inspeksjonsmetode">
              <Select value={seg.inspeksjonsmetode} onChange={v => setS('inspeksjonsmetode', v)} options={INSPEKSJONSMETODER} />
            </Field>
            <Field label="Inspeksjonsformål">
              <Select value={seg.inspeksjonsformal} onChange={v => setS('inspeksjonsformal', v)} options={INSPEKSJONSFORMAL} />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Lengdereferanse">
              <Select value={seg.lengdeReferanse} onChange={v => setS('lengdeReferanse', v)} options={LENGDEREFERANSER} />
            </Field>
            <Field label="Rørform">
              <Select value={seg.rorform} onChange={v => setS('rorform', v)} options={RORFORMER} />
            </Field>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Overflateforhold">
              <input style={inputStyle} value={seg.overflateforhold} onChange={e => setS('overflateforhold', e.target.value)} placeholder="Tørr, våt, avleiringer …" />
            </Field>
            <Field label="Lagringsmedium">
              <input style={inputStyle} value={seg.lagringsmedium} onChange={e => setS('lagringsmedium', e.target.value)} placeholder="Digital video" />
            </Field>
          </div>

          <Field label="Lagringsreferanse / videofil">
            <input style={inputStyle} value={seg.lagringsreferanse} onChange={e => setS('lagringsreferanse', e.target.value)} placeholder="Filnavn, arkivreferanse eller opptaks-ID" />
          </Field>

          <Field label="Generell kommentar for strekningen">
            <textarea style={{ ...inputStyle, minHeight: 82, resize: 'vertical' }} value={seg.generellKommentar} onChange={e => setS('generellKommentar', e.target.value)} placeholder="Forhold ved inspeksjonen, avgrensninger eller annen relevant informasjon" />
          </Field>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <Field label="Lengde (m)">
              <input style={inputStyle} type="number" value={seg.lengde} onChange={e => setS('lengde', e.target.value)} placeholder="50" min="0" />
            </Field>
            <Field label="Kamerahastighet (m/s)">
              <input style={inputStyle} type="number" value={seg.hastighet} onChange={e => setS('hastighet', e.target.value)} placeholder="0.10" step="0.01" min="0.01" max="5" />
            </Field>
          </div>
        </div>

        {/* ── ACTIONS ── */}
        <button onClick={startAnalysis} disabled={!canStart}
          style={{
            width: '100%', padding: 18, marginBottom: 10,
            background: !canStart ? T.border : `linear-gradient(135deg, ${T.accentDark}, ${T.accent})`,
            color: !canStart ? T.textMuted : '#fff',
            border: 'none', borderRadius: 12, fontSize: 16, fontWeight: 700,
            cursor: !canStart ? 'not-allowed' : 'pointer', fontFamily: T.fontSans,
            boxShadow: !canStart ? 'none' : '0 6px 18px rgba(51,54,155,0.3)',
          }}>
          {!videoFile ? 'Velg video for AI-analyse' : isRunning ? 'Analyserer...' : phase === 'done' ? '✓ Ferdig' : 'Start AI-analyse'}
        </button>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          <button onClick={startManual} disabled={isRunning}
            style={{ padding: 14, background: T.card, color: T.textBody, border: `1.5px solid ${T.border}`, borderRadius: 12, fontSize: 14, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            ✏️ Manuell registrering
          </button>
          <button onClick={createAndGoToJob} disabled={isRunning}
            style={{ padding: 14, background: T.card, color: T.accent, border: `1.5px solid ${T.accentBorder}`, borderRadius: 12, fontSize: 14, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            📋 Opprett uten video
          </button>
        </div>
      </div>
      <BottomNav />
    </div>
  )
}
