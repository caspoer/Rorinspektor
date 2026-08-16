import { useState, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob, saveSegment } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER, isInfoType } from '../constants/observations.js'
import { T } from '../theme.js'

const ACCEPTED_IMG = 'image/jpeg,image/png,image/webp,image/*'

const emptyForm = () => ({
  type: OBSERVATIONS[0].id,
  kode: OBSERVATIONS[0].kode,
  navn: OBSERVATIONS[0].navn,
  grad: 3,
  avstand: '',
  klokke: '12',
  merknad: '',
  frameBase64: null,
})

export default function Manual() {
  // Support both /manual/:jobId/:segId and legacy /manual/:id
  const { id, jobId, segId } = useParams()
  const actualJobId = jobId || id
  const navigate = useNavigate()
  const [job, setJob] = useState(() => getJob(actualJobId))
  const galleryRef = useRef()
  const cameraRef = useRef()

  const [form, setForm] = useState(emptyForm())
  const [previewUrl, setPreviewUrl] = useState(null)

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  // Find the segment (new model) or fall back to flat obs array
  const getSegment = () => {
    if (!segId) return null
    return (job.segmenter || []).find(s => s.id === segId) || null
  }

  const getConfirmed = () => {
    const seg = getSegment()
    if (seg) return (seg.obs || []).filter(o => o.status === 'confirmed').sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
    return (job.obs || []).filter(o => o.status === 'confirmed').sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
  }

  const set = (k, v) => setForm(p => ({ ...p, [k]: v }))

  const handleImage = (file) => {
    if (!file) return
    setPreviewUrl(URL.createObjectURL(file))
    const reader = new FileReader()
    reader.onload = (e) => {
      const base64 = e.target.result.split(',')[1]
      set('frameBase64', base64)
    }
    reader.readAsDataURL(file)
  }

  const addObservation = () => {
    const obs = {
      id: `MAN-${Date.now()}`,
      ...form,
      grad: isInfoType(form.type) ? 0 : form.grad,
      avstand: parseFloat(form.avstand) || 0,
      status: 'confirmed',
    }
    const seg = getSegment()
    if (seg) {
      const updatedSeg = { ...seg, obs: [...(seg.obs || []), obs] }
      saveSegment(actualJobId, updatedSeg)
      setJob(getJob(actualJobId))
    } else {
      const updated = { ...job, obs: [...(job.obs || []), obs] }
      saveJob(updated)
      setJob(updated)
    }
    setForm(emptyForm())
    setPreviewUrl(null)
  }

  const deleteObs = (obsId) => {
    const seg = getSegment()
    if (seg) {
      const updatedSeg = { ...seg, obs: (seg.obs || []).filter(o => o.id !== obsId) }
      saveSegment(actualJobId, updatedSeg)
      setJob(getJob(actualJobId))
    } else {
      const updated = { ...job, obs: (job.obs || []).filter(o => o.id !== obsId) }
      saveJob(updated)
      setJob(updated)
    }
  }

  const selectObs = (obsId) => {
    const obs = OBSERVATIONS.find(o => o.id === obsId)
    if (obs) setForm(p => ({ ...p, type: obs.id, kode: obs.kode, navn: obs.navn }))
  }

  const confirmed = getConfirmed()
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type, kode) => OBSERVATIONS.find(o => o.id === type || o.kode === kode) || { ikon: '◦', farge: T.textMuted }
  const currentObs = OBSERVATIONS.find(o => o.id === form.type)
  const seg = getSegment()
  const reportPath = `/report/${actualJobId}`

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '16px 16px 100px' }}>

        <div style={{ marginBottom: 16 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Manuell registrering</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>{seg ? (seg.navn || seg.fraKum) : (job.addr || 'Ingen adresse')} · {confirmed.length} avvik registrert</p>
        </div>

        {/* ── REGISTRER AVVIK ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 14 }}>REGISTRER AVVIK</div>

          {/* Bilde */}
          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>BILDE (VALGFRITT)</div>
            <input ref={galleryRef} type="file" accept={ACCEPTED_IMG} style={{ display: 'none' }} onChange={e => handleImage(e.target.files[0])} />
            <input ref={cameraRef} type="file" accept={ACCEPTED_IMG} capture="environment" style={{ display: 'none' }} onChange={e => handleImage(e.target.files[0])} />

            {previewUrl ? (
              <div style={{ position: 'relative', display: 'inline-block' }}>
                <img src={previewUrl} alt="Forhåndsvisning" style={{ width: 160, height: 110, objectFit: 'cover', borderRadius: 10, border: `1px solid ${T.border}` }} />
                <button onClick={() => { setPreviewUrl(null); set('frameBase64', null) }}
                  style={{ position: 'absolute', top: 4, right: 4, background: 'rgba(0,0,0,0.6)', border: 'none', borderRadius: '50%', color: '#fff', width: 24, height: 24, cursor: 'pointer', fontSize: 14, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>✕</button>
              </div>
            ) : (
              <div style={{ display: 'flex', gap: 8 }}>
                <button onClick={() => cameraRef.current?.click()}
                  style={{ padding: '10px 16px', border: `1.5px solid ${T.border}`, borderRadius: 8, background: T.input, color: T.textBody, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
                  📷 Ta bilde
                </button>
                <button onClick={() => galleryRef.current?.click()}
                  style={{ padding: '10px 16px', border: `1.5px solid ${T.border}`, borderRadius: 8, background: T.input, color: T.textBody, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
                  📁 Galleri
                </button>
              </div>
            )}
          </div>

          {/* Observasjonstype */}
          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>OBSERVASJONSTYPE</div>
            <select value={form.type} onChange={e => selectObs(e.target.value)}
              style={{ width: '100%', padding: '12px 14px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 14, fontFamily: T.fontSans, cursor: 'pointer' }}>
              {OBSERVATIONS.map(o => (
                <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>
              ))}
            </select>
            {currentObs && (
              <div style={{ fontSize: 12, color: currentObs.farge, marginTop: 5, fontWeight: 600 }}>
                {currentObs.ikon} {currentObs.navn}
              </div>
            )}
          </div>

          {/* Grad */}
          {!isInfoType(form.type) && (
            <div style={{ marginBottom: 14 }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>ALVORLIGHETSGRAD</div>
              <div style={{ display: 'flex', gap: 6 }}>
                {SEVERITY.map(s => (
                  <button key={s.grad} onClick={() => set('grad', s.grad)} style={{
                    flex: 1, padding: '12px 4px', border: `2px solid ${form.grad === s.grad ? s.farge : T.border}`,
                    borderRadius: 10, background: form.grad === s.grad ? `${s.farge}15` : T.input,
                    color: form.grad === s.grad ? s.farge : T.textMuted,
                    fontFamily: T.fontSans, fontSize: 14, fontWeight: 700, cursor: 'pointer',
                  }}>
                    {s.grad}
                  </button>
                ))}
              </div>
              <div style={{ fontSize: 12, color: sevColor(form.grad), marginTop: 5, fontWeight: 600 }}>
                {SEVERITY.find(s => s.grad === form.grad)?.label}
              </div>
            </div>
          )}

          {/* Avstand */}
          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>AVSTAND FRA START (m)</div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <input
                type="number"
                value={form.avstand}
                onChange={e => set('avstand', e.target.value)}
                placeholder="0.0"
                step="0.1"
                min="0"
                style={{ flex: 1, padding: '12px 14px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 14, fontFamily: T.fontSans, outline: 'none' }}
              />
              {[0.5, 1, 5].map(step => (
                <button key={step} onClick={() => set('avstand', (parseFloat(form.avstand) || 0) + step)}
                  style={{ padding: '12px 12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 8, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, whiteSpace: 'nowrap' }}>
                  +{step}m
                </button>
              ))}
            </div>
          </div>

          {/* Klokkestilling */}
          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 8 }}>KLOKKESTILLING</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {KLOKKE_POSISJONER.map(k => (
                <button key={k} onClick={() => set('klokke', k)} style={{
                  width: 44, height: 44, border: `1.5px solid ${form.klokke === k ? T.accent : T.border}`,
                  borderRadius: 8, background: form.klokke === k ? T.accentLight : T.input,
                  color: form.klokke === k ? T.accent : T.textBody,
                  fontFamily: T.font, fontSize: 13, fontWeight: 700, cursor: 'pointer',
                }}>
                  {k}
                </button>
              ))}
            </div>
          </div>

          {/* Merknad */}
          <div style={{ marginBottom: 16 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 6 }}>MERKNAD</div>
            <textarea value={form.merknad} onChange={e => set('merknad', e.target.value)} rows={2}
              style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, padding: '10px 12px', fontFamily: T.fontSans, resize: 'none', outline: 'none', boxSizing: 'border-box' }}
              placeholder="Valgfri merknad..." />
          </div>

          <button onClick={addObservation}
            style={{ width: '100%', padding: '16px', border: 'none', borderRadius: 12, background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, boxShadow: '0 4px 12px rgba(37,99,235,0.25)' }}>
            + Legg til avvik
          </button>
        </div>

        {/* ── REGISTRERTE AVVIK ── */}
        {confirmed.length > 0 && (
          <>
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10 }}>
              REGISTRERTE AVVIK ({confirmed.length} stk)
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 20 }}>
              {confirmed.map((obs, i) => {
                const info = obsInfo(obs.type, obs.kode)
                return (
                  <div key={obs.id || i} style={{ background: T.card, border: `1px solid ${T.border}`, borderLeft: `4px solid ${info.farge}`, borderRadius: 12, display: 'flex', gap: 0, overflow: 'hidden', boxShadow: T.shadow }}>
                    {obs.frameBase64 ? (
                      <img src={`data:image/jpeg;base64,${obs.frameBase64}`} alt="" style={{ width: 72, height: 64, objectFit: 'cover', flexShrink: 0 }} />
                    ) : (
                      <div style={{ width: 72, height: 64, background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 24, flexShrink: 0 }}>
                        {info.ikon}
                      </div>
                    )}
                    <div style={{ padding: '10px 12px', flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 2 }}>
                        <span style={{ fontSize: 12, fontWeight: 700, color: T.textPrimary }}>{obs.avstand}m</span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: info.farge, fontFamily: T.font }}>{obs.kode}</span>
                        {isInfoType(obs.type)
                          ? <span style={{ fontSize: 11, color: info.farge, fontWeight: 700, marginLeft: 'auto' }}>Info</span>
                          : <span style={{ fontSize: 11, color: sevColor(obs.grad), fontWeight: 700, marginLeft: 'auto' }}>Grad {obs.grad}/5</span>}
                      </div>
                      <div style={{ fontSize: 11, color: T.textMuted }}>kl. {obs.klokke} {obs.merknad ? `· ${obs.merknad}` : ''}</div>
                    </div>
                    <button onClick={() => deleteObs(obs.id)}
                      style={{ padding: '0 14px', background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 18, flexShrink: 0 }}>✕</button>
                  </div>
                )
              })}
            </div>
          </>
        )}

        <button onClick={() => navigate(reportPath)}
          style={{ width: '100%', padding: '16px', border: 'none', borderRadius: 12, background: 'linear-gradient(135deg,#065F46,#059669)', color: '#fff', fontSize: 15, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          → Gå til rapport
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
