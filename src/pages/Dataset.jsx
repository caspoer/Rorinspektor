import { useState, useEffect, useRef } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getDataset, deleteFromDataset, saveToDataset, getFrameInterval, getSettings } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER } from '../constants/observations.js'
import { extractFrames } from '../lib/frameExtractor.js'
import { startTraining, getTrainingStatus } from '../lib/yolo.js'
import { loadReviewImage } from '../lib/findingsStore.js'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'
const YOLO_CLASSES = OBSERVATIONS.map((o, i) => ({ id: i, kode: o.kode, navn: o.navn, ikon: o.ikon, farge: o.farge }))

const emptyAnnotation = () => ({ type: OBSERVATIONS[0].id, kode: OBSERVATIONS[0].kode, grad: 3, klokke: '12', merknad: '' })

export default function Dataset() {
  const [entries, setEntries] = useState(() => getDataset())
  const [storedImages, setStoredImages] = useState({})
  const [filter, setFilter] = useState('all')
  const [showClassModal, setShowClassModal] = useState(false)

  // Training video state
  const videoRef = useRef()
  const [trainingVideo, setTrainingVideo] = useState(null)
  const [trainingFrames, setTrainingFrames] = useState([])
  const [extracting, setExtracting] = useState(false)
  const [frameProgress, setFrameProgress] = useState({ cur: 0, total: 0 })
  const [annotations, setAnnotations] = useState({})
  const [savedCount, setSavedCount] = useState(0)

  // Manual entry state
  const [showManualModal, setShowManualModal] = useState(false)
  const [manualForm, setManualForm] = useState(emptyAnnotation())

  // YOLO training state
  const [trainStatus, setTrainStatus] = useState(null)
  const [trainMsg, setTrainMsg] = useState('')

  useEffect(() => {
    let cancelled = false
    const keys = [...new Set(entries.filter(e => !e.image_url && e.frameStorageKey).map(e => e.frameStorageKey))]
    Promise.all(keys.map(async key => {
      try {
        const image = await loadReviewImage(key)
        return [key, { url: image.startsWith('data:') ? image : `data:image/jpeg;base64,${image}` }]
      } catch { return [key, { error: true }] }
    })).then(result => { if (!cancelled) setStoredImages(Object.fromEntries(result)) })
    return () => { cancelled = true }
  }, [entries])

  const hydratedEntries = entries.map(entry => entry.image_url || !entry.frameStorageKey ? entry : {
    ...entry, image_url: storedImages[entry.frameStorageKey]?.url || '',
  })
  const missingStoredImages = entries.some(entry => !entry.image_url && entry.frameStorageKey && !storedImages[entry.frameStorageKey]?.url)

  useEffect(() => {
    if (!getSettings().yoloServerUrl) return
    const poll = async () => setTrainStatus(await getTrainingStatus())
    poll()
    const id = setInterval(poll, 5000)
    return () => clearInterval(id)
  }, [])

  const handleTrain = async () => {
    setTrainMsg('')
    try {
      if (missingStoredImages) throw new Error('Vent på bildene, eller kontroller bilder som ikke kunne hentes før trening.')
      const result = await startTraining(hydratedEntries, 50)
      setTrainMsg(`✓ Trening startet (${result.samples_received} prøver, ${result.epochs} epoker)`)
    } catch (err) {
      setTrainMsg('✕ ' + err.message)
    }
  }

  const reload = () => setEntries(getDataset())

  const types = ['all', ...new Set(entries.map(e => e.observation_type).filter(Boolean))]
  const filtered = filter === 'all' ? hydratedEntries : hydratedEntries.filter(e => e.observation_type === filter)

  const exportJSON = () => {
    if (filtered.some(entry => entry.frameStorageKey && !entry.image_url)) {
      alert('Vent på bildene, eller kontroller bilder som ikke kunne hentes før eksport.')
      return
    }
    const blob = new Blob([JSON.stringify(filtered, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_dataset_${Date.now()}.json`
    a.click()
  }

  const exportYOLO = () => {
    const lines = filtered.map(entry => {
      const cls = YOLO_CLASSES.find(c => c.kode === entry.kode)
      return `${cls ? cls.id : 0} 0.5 0.5 0.9 0.9`
    })
    const blob = new Blob([lines.join('\n')], { type: 'text/plain' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_yolo_labels_${Date.now()}.txt`
    a.click()
  }

  const handleDelete = (id) => {
    deleteFromDataset(id)
    reload()
  }

  // Training video handlers
  const handleTrainingVideo = async (file) => {
    if (!file) return
    setTrainingVideo(file)
    setTrainingFrames([])
    setAnnotations({})
    setSavedCount(0)
    setExtracting(true)
    setFrameProgress({ cur: 0, total: 0 })
    try {
      const frames = await extractFrames(file, getFrameInterval(), 0.1, (cur, total) => {
        setFrameProgress({ cur, total })
      })
      setTrainingFrames(frames)
      const initial = {}
      frames.forEach((_, i) => { initial[i] = emptyAnnotation() })
      setAnnotations(initial)
    } catch (err) {
      alert('Kunne ikke laste video: ' + err.message)
    } finally {
      setExtracting(false)
    }
  }

  const updateAnnotation = (frameIdx, field, value) => {
    setAnnotations(prev => {
      const ann = { ...prev[frameIdx], [field]: value }
      if (field === 'type') {
        const obs = OBSERVATIONS.find(o => o.id === value)
        if (obs) ann.kode = obs.kode
      }
      return { ...prev, [frameIdx]: ann }
    })
  }

  const saveFrame = (frameIdx) => {
    const frame = trainingFrames[frameIdx]
    const ann = annotations[frameIdx]
    const obs = OBSERVATIONS.find(o => o.id === ann.type)
    saveToDataset({
      image_url: `data:image/jpeg;base64,${frame.base64Jpeg}`,
      observation_type: ann.type,
      kode: obs?.kode || ann.kode,
      label: obs?.navn || ann.type,
      description: ann.merknad || '',
      severity: ann.grad,
      position: `kl. ${ann.klokke}`,
      confidence: 100,
      rortype: '',
      dimensjon: '',
      source_file: trainingVideo?.name || '',
      verified: true,
    })
    setSavedCount(c => c + 1)
    reload()
  }

  const saveAllAnnotated = () => {
    trainingFrames.forEach((_, i) => {
      if (annotations[i]?.type) saveFrame(i)
    })
  }

  // Manual entry
  const saveManual = () => {
    const obs = OBSERVATIONS.find(o => o.id === manualForm.type)
    saveToDataset({
      image_url: '',
      observation_type: manualForm.type,
      kode: obs?.kode || '',
      label: obs?.navn || manualForm.type,
      description: manualForm.merknad || '',
      severity: manualForm.grad,
      position: `kl. ${manualForm.klokke}`,
      confidence: 100,
      rortype: '',
      dimensjon: '',
      source_file: 'manuell',
      verified: true,
    })
    reload()
    setShowManualModal(false)
    setManualForm(emptyAnnotation())
  }

  const counts = OBSERVATIONS.map(o => ({ ...o, count: entries.filter(e => e.observation_type === o.id).length }))
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type) => OBSERVATIONS.find(o => o.id === type) || { ikon: '◦', farge: T.textMuted }

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 960, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Treningsdatasett</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>{entries.length} verifiserte observasjoner · For YOLO8-trening</p>
        </div>

        {/* ── YOLO TRENING ── */}
        {getSettings().yoloServerUrl && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 8 }}>YOLO TRENING (SERVER)</div>
            <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 12, marginTop: 0 }}>
              Send datasettet til serveren og la den trene en YOLOv8-modell automatisk i bakgrunnen.
            </p>

            {trainStatus && trainStatus.phase !== 'idle' && (
              <div style={{ background: trainStatus.phase === 'error' ? T.dangerLight : trainStatus.phase === 'done' ? T.successLight : T.accentLight, border: `1px solid ${trainStatus.phase === 'error' ? T.dangerBorder : trainStatus.phase === 'done' ? T.successBorder : T.accentBorder}`, borderRadius: 8, padding: '10px 12px', marginBottom: 10, fontSize: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {trainStatus.phase === 'preparing' && '⏳ Forbereder datasett...'}
                  {trainStatus.phase === 'training' && `🤖 Trener (epoke ${trainStatus.epoch}/${trainStatus.total_epochs})`}
                  {trainStatus.phase === 'validating' && '🔍 Validerer modell...'}
                  {trainStatus.phase === 'done' && '✓ Trening fullført — ny modell er aktiv'}
                  {trainStatus.phase === 'error' && `✕ Feil: ${trainStatus.error}`}
                </div>
                {trainStatus.samples > 0 && <div style={{ color: T.textMuted }}>{trainStatus.samples} prøver</div>}
                {trainStatus.metrics && !trainStatus.metrics.error && (
                  <div style={{ color: T.textMuted, marginTop: 4 }}>
                    mAP50: <strong>{trainStatus.metrics.mAP50}</strong> · mAP50-95: <strong>{trainStatus.metrics.mAP50_95}</strong>
                  </div>
                )}
              </div>
            )}

            <button onClick={handleTrain}
              disabled={trainStatus?.running}
              style={{ width: '100%', padding: '12px', border: 'none', borderRadius: 10,
                background: trainStatus?.running ? T.border : 'linear-gradient(135deg,#7C3AED,#6D28D9)',
                color: trainStatus?.running ? T.textMuted : '#fff',
                fontSize: 14, fontWeight: 700, cursor: trainStatus?.running ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
              {trainStatus?.running ? 'Trening pågår...' : `🚀 Tren YOLO med ${entries.length} prøver`}
            </button>

            {trainMsg && <div style={{ marginTop: 8, fontSize: 12, color: trainMsg.startsWith('✓') ? T.success : T.danger }}>{trainMsg}</div>}
          </div>
        )}

        {/* ── LAST OPP TRENINGSVIDEO ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>LAST OPP TRENINGSVIDEO</div>
          <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 14, marginTop: 0 }}>
            Last opp CCTV-video, velg frames og annotter manuelt — bygger treningsdatasettet for YOLO8
          </p>

          <input ref={videoRef} type="file" accept={ACCEPTED_VIDEO} style={{ display: 'none' }}
            onChange={e => handleTrainingVideo(e.target.files[0])} />

          {!trainingVideo ? (
            <button onClick={() => videoRef.current?.click()}
              style={{ width: '100%', padding: '20px', border: `2px dashed ${T.accentBorder}`, borderRadius: 12, background: T.accentLight, color: T.accent, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              📁 Velg treningsvideo (MP4, MOV, AVI, MKV...)
            </button>
          ) : (
            <>
              <div style={{ background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 10, padding: '10px 14px', marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ fontSize: 13, fontWeight: 700, color: T.success }}>✓ {trainingVideo.name}</div>
                <button onClick={() => { setTrainingVideo(null); setTrainingFrames([]); setAnnotations({}) }}
                  style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 18 }}>✕</button>
              </div>

              {extracting && (
                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 12, color: T.textBody, marginBottom: 6 }}>Trekker ut frames... {frameProgress.cur}/{frameProgress.total}</div>
                  <div style={{ background: T.bg, borderRadius: 4, height: 6, overflow: 'hidden' }}>
                    <div style={{ height: '100%', background: 'linear-gradient(90deg,#1D4ED8,#2563EB)', borderRadius: 4, transition: 'width 0.3s', width: `${frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0}%` }} />
                  </div>
                </div>
              )}

              {trainingFrames.length > 0 && (
                <>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                    <div style={{ fontSize: 12, color: T.textMuted }}>{trainingFrames.length} frames ekstrahert · {savedCount} lagret</div>
                    <button onClick={saveAllAnnotated}
                      style={{ padding: '8px 16px', border: 'none', borderRadius: 8, background: T.success, color: '#fff', fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                      ✓ Lagre alle i datasett
                    </button>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
                    {trainingFrames.map((frame, i) => {
                      const ann = annotations[i] || emptyAnnotation()
                      const obs = OBSERVATIONS.find(o => o.id === ann.type)
                      return (
                        <div key={i} style={{ background: T.bg, border: `1px solid ${T.border}`, borderRadius: 12, overflow: 'hidden' }}>
                          <img src={`data:image/jpeg;base64,${frame.base64Jpeg}`} alt={`Frame ${i + 1}`}
                            style={{ width: '100%', height: 120, objectFit: 'cover' }} />
                          <div style={{ padding: '10px 12px' }}>
                            <div style={{ fontSize: 10, color: T.textMuted, marginBottom: 6, fontFamily: T.font }}>
                              {frame.timeSeconds.toFixed(1)}s · {frame.distanceMeters.toFixed(1)}m
                            </div>
                            <select value={ann.type}
                              onChange={e => updateAnnotation(i, 'type', e.target.value)}
                              style={{ width: '100%', padding: '8px 10px', background: T.input, border: `1px solid ${T.inputBorder}`, borderRadius: 6, color: T.textPrimary, fontSize: 12, fontFamily: T.fontSans, marginBottom: 6, cursor: 'pointer' }}>
                              {OBSERVATIONS.map(o => (
                                <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>
                              ))}
                            </select>
                            <div style={{ display: 'flex', gap: 4, marginBottom: 8 }}>
                              {SEVERITY.map(s => (
                                <button key={s.grad} onClick={() => updateAnnotation(i, 'grad', s.grad)}
                                  style={{ flex: 1, padding: '6px 2px', border: `1.5px solid ${ann.grad === s.grad ? s.farge : T.border}`, borderRadius: 6, background: ann.grad === s.grad ? `${s.farge}15` : T.input, color: ann.grad === s.grad ? s.farge : T.textMuted, fontFamily: T.fontSans, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                                  {s.grad}
                                </button>
                              ))}
                            </div>
                            <button onClick={() => saveFrame(i)}
                              style={{ width: '100%', padding: '8px', border: 'none', borderRadius: 8, background: obs?.farge ? `${obs.farge}15` : T.accentLight, color: obs?.farge || T.accent, fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                              + Legg til i datasett
                            </button>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </>
              )}
            </>
          )}
        </div>

        {/* ── YOLO8 EKSPORT ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px 18px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>YOLO8 EKSPORT</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <button onClick={exportJSON}
              style={{ padding: '12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 10, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ JSON
            </button>
            <button onClick={exportYOLO}
              style={{ padding: '12px', border: '1.5px solid #DDD6FE', borderRadius: 10, background: '#F5F3FF', color: '#7C3AED', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ YOLO .txt
            </button>
            <button onClick={() => { setShowManualModal(true); setManualForm(emptyAnnotation()) }}
              style={{ padding: '12px', border: `1.5px solid ${T.successBorder}`, borderRadius: 10, background: T.successLight, color: T.success, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              + Manuell
            </button>
          </div>
          <button onClick={() => setShowClassModal(true)}
            style={{ width: '100%', marginTop: 10, padding: '10px', border: `1px solid ${T.border}`, borderRadius: 8, background: T.bg, color: T.textMuted, fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            📋 Vis klasse-mapping (class_id → WRc kode)
          </button>
        </div>

        {/* ── TRENINGSDATASETT PER KLASSE ── */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10 }}>TRENINGSDATASETT PER KLASSE</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 8, marginBottom: 24 }}>
          {counts.map(o => {
            const pct = Math.min(100, Math.round((o.count / 100) * 100))
            return (
              <div key={o.id} style={{ background: T.card, border: `1px solid ${T.border}`, borderLeft: `3px solid ${o.farge}`, borderRadius: 10, padding: '12px 14px', boxShadow: T.shadow }}>
                <div style={{ fontSize: 10, color: T.textMuted, letterSpacing: '0.08em', marginBottom: 4, fontFamily: T.font }}>{o.ikon} {o.kode}</div>
                <div style={{ fontSize: 22, fontWeight: 700, color: o.farge }}>{o.count}</div>
                <div style={{ fontSize: 9, color: T.textMuted, marginBottom: 6 }}>{o.navn}</div>
                <div style={{ background: T.bg, borderRadius: 3, height: 4, overflow: 'hidden' }}>
                  <div style={{ height: '100%', borderRadius: 3, background: o.farge, width: `${pct}%`, transition: 'width 0.3s' }} />
                </div>
                <div style={{ fontSize: 9, color: T.textMuted, marginTop: 3 }}>{o.count}/100 anbefalt</div>
              </div>
            )
          })}
        </div>

        {/* ── FILTER ── */}
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 16 }}>
          {types.map(t => (
            <button key={t} onClick={() => setFilter(t)} style={{
              padding: '6px 14px', borderRadius: 20, fontFamily: T.fontSans, fontSize: 11, fontWeight: 700, cursor: 'pointer',
              background: filter === t ? T.accent : T.card,
              border: `1.5px solid ${filter === t ? T.accent : T.border}`,
              color: filter === t ? '#fff' : T.textMuted,
            }}>
              {t === 'all' ? `Alle (${entries.length})` : `${t.toUpperCase()} (${entries.filter(e => e.observation_type === t).length})`}
            </button>
          ))}
        </div>

        {/* ── ENTRIES GRID ── */}
        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '48px 0' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>🗄️</div>
            <div style={{ fontSize: 14, color: T.textBody, fontWeight: 600, marginBottom: 6 }}>Ingen data ennå</div>
            <div style={{ fontSize: 12, color: T.textMuted }}>Last opp treningsvideo eller bekreft observasjoner i en inspeksjon</div>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
            {filtered.map((entry, i) => {
              const info = obsInfo(entry.observation_type)
              return (
                <div key={entry.id || i} style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, overflow: 'hidden', boxShadow: T.shadow }}>
                  {entry.image_url ? (
                    <img src={entry.image_url} alt="" style={{ width: '100%', height: 110, objectFit: 'cover' }} />
                  ) : (
                    <div style={{ height: 80, background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: T.textMuted }}>
                      {entry.frameStorageKey ? (storedImages[entry.frameStorageKey]?.error ? 'Bildet kunne ikke hentes' : 'Henter bilde …') : 'Ingen bilder'}
                    </div>
                  )}
                  <div style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <span style={{ fontSize: 14 }}>{info.ikon}</span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: T.textPrimary, fontFamily: T.font }}>{entry.kode || entry.label}</span>
                      </div>
                      <button onClick={() => handleDelete(entry.id)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 14, padding: 2 }}>✕</button>
                    </div>
                    <div style={{ fontSize: 11, color: T.textMuted, marginBottom: 6, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {entry.description || entry.source_file || '—'}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: 11, color: sevColor(entry.severity), fontWeight: 700 }}>Grad {entry.severity}</span>
                      <span style={{ fontSize: 11, color: T.textMuted, fontFamily: T.font }}>{entry.confidence}%</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── MANUELL ANNOTERINGS-MODAL ── */}
      {showManualModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 24, maxWidth: 400, width: '100%', boxShadow: T.shadowMd }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 }}>
              <div style={{ fontSize: 16, fontWeight: 700, color: T.textPrimary }}>Legg til observasjon</div>
              <button onClick={() => setShowManualModal(false)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>

            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>OBSERVASJONSTYPE</label>
              <select value={manualForm.type}
                onChange={e => { const obs = OBSERVATIONS.find(o => o.id === e.target.value); setManualForm(p => ({ ...p, type: e.target.value, kode: obs?.kode || '' })) }}
                style={{ width: '100%', padding: '12px 14px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, fontFamily: T.fontSans, cursor: 'pointer' }}>
                {OBSERVATIONS.map(o => <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>)}
              </select>
            </div>

            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>ALVORLIGHETSGRAD</label>
              <div style={{ display: 'flex', gap: 6 }}>
                {SEVERITY.map(s => (
                  <button key={s.grad} onClick={() => setManualForm(p => ({ ...p, grad: s.grad }))}
                    style={{ flex: 1, padding: '10px 4px', border: `2px solid ${manualForm.grad === s.grad ? s.farge : T.border}`, borderRadius: 8, background: manualForm.grad === s.grad ? `${s.farge}15` : T.input, color: manualForm.grad === s.grad ? s.farge : T.textMuted, fontFamily: T.fontSans, fontSize: 14, fontWeight: 700, cursor: 'pointer' }}>
                    {s.grad}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>KLOKKESTILLING</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {KLOKKE_POSISJONER.map(k => (
                  <button key={k} onClick={() => setManualForm(p => ({ ...p, klokke: k }))}
                    style={{ width: 42, height: 42, border: `1.5px solid ${manualForm.klokke === k ? T.accent : T.border}`, borderRadius: 8, background: manualForm.klokke === k ? T.accentLight : T.input, color: manualForm.klokke === k ? T.accent : T.textBody, fontFamily: T.font, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                    {k}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 18 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>MERKNAD</label>
              <textarea value={manualForm.merknad} onChange={e => setManualForm(p => ({ ...p, merknad: e.target.value }))} rows={2}
                style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, padding: '10px 12px', fontFamily: T.fontSans, resize: 'none', outline: 'none', boxSizing: 'border-box' }}
                placeholder="Valgfri beskrivelse..." />
            </div>

            <button onClick={saveManual}
              style={{ width: '100%', padding: '14px', border: 'none', borderRadius: 10, background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              + Legg til i datasett
            </button>
          </div>
        </div>
      )}

      {/* ── KLASSE-MAPPING MODAL ── */}
      {showClassModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 24, maxWidth: 420, width: '100%', maxHeight: '80vh', overflowY: 'auto', boxShadow: T.shadowMd }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Klasse-mapping</div>
              <button onClick={() => setShowClassModal(false)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>
            <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>class_id brukes i YOLO .txt label-filer</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: `1px solid ${T.border}` }}>
                  {['class_id', 'Kode', 'Navn', 'Antall'].map(h => (
                    <th key={h} style={{ padding: '8px 10px', textAlign: 'left', fontSize: 10, color: T.textLabel, letterSpacing: '0.08em', fontWeight: 700 }}>{h.toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {YOLO_CLASSES.map(c => {
                  const count = entries.filter(e => e.kode === c.kode).length
                  return (
                    <tr key={c.id} style={{ borderBottom: `1px solid ${T.borderLight}` }}>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: T.accent, fontFamily: T.font }}>{c.id}</td>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: c.farge, fontFamily: T.font }}>{c.kode}</td>
                      <td style={{ padding: '8px 10px', color: T.textBody }}><span style={{ marginRight: 4 }}>{c.ikon}</span>{c.navn}</td>
                      <td style={{ padding: '8px 10px', color: count > 0 ? T.success : T.textMuted, fontWeight: count > 0 ? 700 : 400 }}>{count}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <BottomNav />
    </div>
  )
}
