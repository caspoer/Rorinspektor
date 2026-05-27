import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { saveJob, getSettings } from '../lib/storage.js'
import { RORTYPER, DIMENSJONER } from '../constants/observations.js'
import { T } from '../theme.js'

const today = new Date().toISOString().split('T')[0]

function Field({ label, required, error, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <label style={{ fontSize: 11, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>
        {label.toUpperCase()}{required && <span style={{ color: T.danger }}> *</span>}
      </label>
      {children}
      {error && <div style={{ fontSize: 11, color: T.danger, marginTop: 4 }}>Påkrevd felt</div>}
    </div>
  )
}

const inputStyle = (error) => ({
  width: '100%', padding: '12px 14px', boxSizing: 'border-box',
  background: T.input, border: `1.5px solid ${error ? T.danger : T.inputBorder}`,
  borderRadius: 8, color: T.textPrimary, fontSize: 14,
  fontFamily: T.fontSans, outline: 'none', transition: 'border-color 0.2s',
})

export default function NewJob() {
  const navigate = useNavigate()
  const settings = getSettings()
  const [form, setForm] = useState({
    addr: '', kunde: '', firma: settings.firma || '', operatør: settings.operatør || '',
    ledId: '', fraKum: '', tilKum: '', retning: 'FRA',
    rortype: 'PVC', dim: '150', lengde: '', dato: today,
    hastighet: '0.10',
  })
  const [errors, setErrors] = useState({})

  const set = (k, v) => {
    setForm(p => ({ ...p, [k]: v }))
    setErrors(p => ({ ...p, [k]: false }))
  }

  const required = ['addr', 'kunde', 'firma', 'operatør', 'ledId', 'fraKum', 'tilKum', 'lengde', 'dato']

  const submit = () => {
    const errs = {}
    for (const k of required) {
      if (!form[k] || String(form[k]).trim() === '') errs[k] = true
    }
    if (Object.keys(errs).length > 0) {
      setErrors(errs)
      return
    }
    const job = {
      id: `JOB-${Date.now()}`,
      ...form,
      hastighet: parseFloat(form.hastighet) || 0.1,
      lengde: parseFloat(form.lengde) || 0,
      obs: [], status: 'aktiv',
      createdAt: new Date().toISOString(),
    }
    saveJob(job)
    navigate(`/analyze/${job.id}`)
  }

  const inp = (k) => ({ ...inputStyle(errors[k]), value: form[k], onChange: e => set(k, e.target.value) })
  const sel = (k, opts) => (
    <select style={{ ...inputStyle(errors[k]), cursor: 'pointer' }} value={form[k]} onChange={e => set(k, e.target.value)}>
      {opts.map(o => <option key={o.kode ?? o} value={o.kode ?? o}>{o.label ?? o}</option>)}
    </select>
  )

  const sectionHead = (label) => (
    <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.12em', marginBottom: 12, marginTop: 24, paddingBottom: 6, borderBottom: `1px solid ${T.border}` }}>
      {label}
    </div>
  )

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 24 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Ny inspeksjon</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>Obligatoriske felt iht. RIN T25:2012 er merket *</p>
        </div>

        {sectionHead('OPPDRAG')}
        <Field label="Adresse" required error={errors.addr}><input {...inp('addr')} placeholder="Gateveien 1, 0000 By" autoFocus /></Field>
        <Field label="Kunde" required error={errors.kunde}><input {...inp('kunde')} placeholder="Firma AS" /></Field>
        <Field label="Firma (utfører)" required error={errors.firma}><input {...inp('firma')} placeholder="Rørentreprenør AS" /></Field>
        <Field label="Operatør" required error={errors.operatør}><input {...inp('operatør')} placeholder="Navn Navnesen" /></Field>
        <Field label="Dato" required error={errors.dato}><input type="date" {...inp('dato')} /></Field>

        {sectionHead('LEDNINGSINFO (T25:2012)')}
        <Field label="Lednings-ID" required error={errors.ledId}><input {...inp('ledId')} placeholder="LED-001" /></Field>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Fra-kum" required error={errors.fraKum}><input {...inp('fraKum')} placeholder="KUM-A" /></Field>
          <Field label="Til-kum" required error={errors.tilKum}><input {...inp('tilKum')} placeholder="KUM-B" /></Field>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Retning">{sel('retning', [{ kode: 'FRA', label: 'FRA' }, { kode: 'TIL', label: 'TIL' }])}</Field>
          <Field label="Lengde (m)" required error={errors.lengde}><input type="number" {...inp('lengde')} placeholder="50" min="0" /></Field>
        </div>

        {sectionHead('RØRDATA')}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Rørtype">{sel('rortype', RORTYPER)}</Field>
          <Field label="Dimensjon (mm)">{sel('dim', DIMENSJONER)}</Field>
        </div>
        <Field label="Kamerahastighet (m/s)">
          <input type="number" {...inp('hastighet')} placeholder="0.10" step="0.01" min="0.01" max="5" />
        </Field>

        {Object.keys(errors).length > 0 && (
          <div style={{ background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, borderRadius: 8, padding: '12px 14px', marginBottom: 16, fontSize: 13, color: T.danger }}>
            Fyll ut alle obligatoriske felt (merket med *)
          </div>
        )}

        <button
          onClick={submit}
          style={{
            width: '100%', padding: '18px', marginTop: 8,
            background: 'linear-gradient(135deg, #1D4ED8, #2563EB)',
            color: '#fff', border: 'none', borderRadius: 12,
            fontSize: 16, fontWeight: 700, cursor: 'pointer',
            fontFamily: T.fontSans, boxShadow: '0 4px 16px rgba(37,99,235,0.3)',
          }}
        >
          Start analyse →
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
