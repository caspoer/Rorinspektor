import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveSegment, deleteSegment } from '../lib/storage.js'
import {
  MATERIALER, AVRENNING_TYPER, RORBUK_TYPER, FORARBEID_TYPER, RETNING_TYPER, KAMERA_TYPER, DIMENSJONER,
  INSPEKSJONSMETODER, INSPEKSJONSFORMAL, LENGDEREFERANSER, RORFORMER,
} from '../constants/observations.js'
import { T } from '../theme.js'
import { buildSegmentDraft } from '../lib/segmentAutofill.js'

const inputStyle = {
  width: '100%', padding: '11px 14px', boxSizing: 'border-box',
  background: T.input, border: `1.5px solid ${T.inputBorder}`,
  borderRadius: 8, color: T.textPrimary, fontSize: 14,
  fontFamily: T.fontSans, outline: 'none', marginBottom: 12,
}

function Field({ label, children }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <label style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>{label.toUpperCase()}</label>
      {children}
    </div>
  )
}

function SegmentForm({ initial, onSave, onCancel }) {
  const [form, setForm] = useState(() => initial ? { ...initial, ...buildSegmentDraft(initial).patch } : {
    navn: '', fraKum: '', tilKum: '', retning: 'Medstrøms', ledId: '',
    dim: '150', material: 'Plast', avrenning: '', rorBruk: '', forarbeid: '',
    kameratype: '', lengde: '', hastighet: '0.10', standard: 'Norsk Vann 234/2018',
    inspeksjonsmetode: 'Rørinspeksjon med stakekamera', inspeksjonsformal: 'Tilstandskontroll',
    lengdeReferanse: 'Senter kumlokk', overflateforhold: '', rorform: 'Sirkulær',
    lagringsmedium: 'Digital video', lagringsreferanse: '', generellKommentar: '',
  })
  const set = (k, v) => setForm(p => ({ ...p, [k]: v }))
  const [draftApplied, setDraftApplied] = useState(() => !!initial && Object.keys(buildSegmentDraft(initial).patch).length > 0)
  const draft = buildSegmentDraft(form)
  const autofill = () => {
    setForm(previous => ({ ...previous, ...buildSegmentDraft(previous).patch }))
    setDraftApplied(true)
  }

  const sel = (k, opts) => (
    <select value={form[k] || ''} onChange={e => set(k, e.target.value)} style={{ ...inputStyle, cursor: 'pointer', marginBottom: 12 }}>
      <option value="">— velg —</option>
      {opts.map(o => <option key={o} value={o}>{o}</option>)}
    </select>
  )

  return (
    <div style={{ background: '#F8FAFC', borderRadius: 12, padding: 16, marginTop: 12 }}>
      <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, padding: 12, marginBottom: 14 }}>
        <button type="button" onClick={autofill} style={{ ...inputStyle, marginBottom: 6, background: T.accent, color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
          Fyll ut fra analyse
        </button>
        <div role="status" style={{ fontSize: 12, color: T.textMuted, lineHeight: 1.5 }}>
          {draftApplied ? 'Utkast oppdatert. Kontroller før lagring.' : 'Bruker bekreftede observasjoner og oppgitte fakta. Eksisterende tekst beholdes.'}
          {draft.missing.length > 0 && <div style={{ marginTop: 4 }}>Mangler grunnlag: {draft.missing.join(', ')}.</div>}
        </div>
      </div>
      <Field label="Navn på segment">
        <input style={inputStyle} value={form.navn} onChange={e => set('navn', e.target.value)} placeholder="Fra sluk bad" />
      </Field>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Fra"><input style={{ ...inputStyle, marginBottom: 0 }} value={form.fraKum} onChange={e => set('fraKum', e.target.value)} placeholder="Fra..." /></Field>
        <Field label="Til"><input style={{ ...inputStyle, marginBottom: 0 }} value={form.tilKum} onChange={e => set('tilKum', e.target.value)} placeholder="til..." /></Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginTop: 10 }}>
        <Field label="Dimensjon (mm)">{sel('dim', DIMENSJONER)}</Field>
        <Field label="Material">{sel('material', MATERIALER)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Avrenning">{sel('avrenning', AVRENNING_TYPER)}</Field>
        <Field label="Rørtype (bruk)">{sel('rorBruk', RORBUK_TYPER)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Forarbeid">{sel('forarbeid', FORARBEID_TYPER)}</Field>
        <Field label="Retning">{sel('retning', RETNING_TYPER)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Lednings-ID"><input style={{ ...inputStyle, marginBottom: 0 }} value={form.ledId || ''} onChange={e => set('ledId', e.target.value)} placeholder="LED-001" /></Field>
        <Field label="Kameratype">{sel('kameratype', KAMERA_TYPER)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Inspeksjonsmetode">{sel('inspeksjonsmetode', INSPEKSJONSMETODER)}</Field>
        <Field label="Inspeksjonsformål">{sel('inspeksjonsformal', INSPEKSJONSFORMAL)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Lengdereferanse">{sel('lengdeReferanse', LENGDEREFERANSER)}</Field>
        <Field label="Rørform">{sel('rorform', RORFORMER)}</Field>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Overflateforhold"><input style={{ ...inputStyle, marginBottom: 0 }} value={form.overflateforhold || ''} onChange={e => set('overflateforhold', e.target.value)} placeholder="Vei, fortau, bygg…" /></Field>
        <Field label="Lagringsmedium"><input style={{ ...inputStyle, marginBottom: 0 }} value={form.lagringsmedium || ''} onChange={e => set('lagringsmedium', e.target.value)} placeholder="Digital video / skylagring" /></Field>
      </div>
      <Field label="Film-/lagringsreferanse">
        <input style={inputStyle} value={form.lagringsreferanse || ''} onChange={e => set('lagringsreferanse', e.target.value)} placeholder="Filnavn eller mediereferanse" />
      </Field>
      <Field label="Generell segmentkommentar">
        <textarea style={{ ...inputStyle, minHeight: 180, resize: 'vertical' }} value={form.generellKommentar || ''} onChange={e => set('generellKommentar', e.target.value)} />
      </Field>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Field label="Lengde (m)"><input style={{ ...inputStyle, marginBottom: 0 }} type="number" value={form.lengde} onChange={e => set('lengde', e.target.value)} placeholder="50" /></Field>
        <Field label="Kamerahastighet (m/s)"><input style={{ ...inputStyle, marginBottom: 0 }} type="number" value={form.hastighet} onChange={e => set('hastighet', e.target.value)} placeholder="0.10" /></Field>
      </div>
      <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
        <button onClick={() => onSave({ ...form, lengde: parseFloat(form.lengde) || 0, hastighet: parseFloat(form.hastighet) || 0.1, obs: initial?.obs || [] })}
          style={{ flex: 1, padding: '12px', background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', border: 'none', borderRadius: 10, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
          Lagre segment
        </button>
        <button onClick={onCancel}
          style={{ padding: '12px 18px', background: T.card, color: T.textMuted, border: `1.5px solid ${T.border}`, borderRadius: 10, fontSize: 14, cursor: 'pointer', fontFamily: T.fontSans }}>
          Avbryt
        </button>
      </div>
    </div>
  )
}

export default function JobDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [job, setJob] = useState(() => getJob(id))
  const [addingSegment, setAddingSegment] = useState(false)
  const [editingSeg, setEditingSeg] = useState(null)

  const reload = () => setJob(getJob(id))
  useEffect(() => {
    const timer = setTimeout(() => setJob(getJob(id)), 0)
    return () => clearTimeout(timer)
  }, [id])

  if (!job) return <div style={{ padding: 40, color: T.textMuted, fontFamily: T.fontSans }}>Laster...</div>

  const segs = job.segmenter || []
  const confirmed = (s) => (s.obs || []).filter(o => o.status === 'confirmed')

  const handleAddSeg = (formData) => {
    const seg = { id: `SEG-${Date.now()}`, ...formData }
    saveSegment(id, seg)
    setAddingSegment(false)
    reload()
  }

  const handleEditSeg = (formData) => {
    saveSegment(id, { ...editingSeg, ...formData })
    setEditingSeg(null)
    reload()
  }

  const handleDeleteSeg = (segId) => {
    if (!confirm('Slett dette segmentet og alle observasjoner?')) return
    deleteSegment(id, segId)
    reload()
  }

  const goAnalyze = (seg) => navigate(`/analyze/${id}/${seg.id}`)
  const goManual = (seg) => navigate(`/manual/${id}/${seg.id}`)
  const goReport = () => navigate(`/report/${id}`)

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 640, margin: '0 auto', padding: '20px 16px 100px' }}>

        {/* Job header */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 18, marginBottom: 16, boxShadow: T.shadow }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <div>
              <h1 style={{ fontSize: 18, fontWeight: 700, color: T.textPrimary, margin: 0, marginBottom: 4 }}>{job.addr || '—'}</h1>
              <div style={{ fontSize: 13, color: T.textMuted }}>{job.kunde} · {job.dato}</div>
              {job.vaarRef && <div style={{ fontSize: 12, color: T.accent, fontFamily: T.font, marginTop: 4 }}>#{job.vaarRef}</div>}
            </div>
            <button onClick={goReport}
              style={{ padding: '10px 18px', background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', border: 'none', borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, flexShrink: 0 }}>
              📄 Rapport
            </button>
          </div>
        </div>

        {/* Segments */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.12em', marginBottom: 10 }}>
          SEGMENTER ({segs.length})
        </div>

        {segs.map(seg => {
          const obs = confirmed(seg)
          const isEditing = editingSeg?.id === seg.id
          return (
            <div key={seg.id} style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, marginBottom: 10, overflow: 'hidden', boxShadow: T.shadow }}>
              {isEditing ? (
                <div style={{ padding: 16 }}>
                  <SegmentForm initial={editingSeg} onSave={handleEditSeg} onCancel={() => setEditingSeg(null)} />
                </div>
              ) : (
                <>
                  <div style={{ padding: '14px 16px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
                      <div style={{ flex: 1 }}>
                        <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>{seg.navn || `${seg.fraKum || 'Segment'} → ${seg.tilKum || '?'}`}</div>
                        <div style={{ fontSize: 12, color: T.textMuted, marginTop: 3 }}>
                          Ø{seg.dim}mm · {seg.material} · {seg.lengde}m
                          {seg.avrenning && ` · ${seg.avrenning}`}
                        </div>
                        {obs.length > 0 && (
                          <div style={{ fontSize: 12, color: '#D97706', fontWeight: 700, marginTop: 4 }}>
                            ⚠ {obs.length} avvik registrert
                          </div>
                        )}
                      </div>
                      <button onClick={() => handleDeleteSeg(seg.id)}
                        style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 16, padding: '2px 6px' }}>✕</button>
                    </div>

                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      <button onClick={() => goAnalyze(seg)}
                        style={{ padding: '8px 14px', background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', border: 'none', borderRadius: 8, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                        🤖 AI-analyse
                      </button>
                      <button onClick={() => goManual(seg)}
                        style={{ padding: '8px 14px', background: T.card, color: T.textBody, border: `1.5px solid ${T.border}`, borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
                        ✏️ Manuell
                      </button>
                      <button onClick={() => setEditingSeg(seg)}
                        style={{ padding: '8px 14px', background: T.card, color: T.textMuted, border: `1.5px solid ${T.border}`, borderRadius: 8, fontSize: 13, cursor: 'pointer', fontFamily: T.fontSans }}>
                        ✎ Rediger
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          )
        })}

        {/* Add segment */}
        {!addingSegment ? (
          <button onClick={() => setAddingSegment(true)}
            style={{ width: '100%', padding: '14px', background: T.card, color: T.accent, border: `1.5px dashed ${T.accentBorder}`, borderRadius: 12, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, marginTop: 4 }}>
            + Legg til segment
          </button>
        ) : (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: 16, marginTop: 4, boxShadow: T.shadow }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Nytt segment</div>
            <SegmentForm onSave={handleAddSeg} onCancel={() => setAddingSegment(false)} />
          </div>
        )}
      </div>
      <BottomNav />
    </div>
  )
}
