import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { saveJob } from '../lib/storage.js'
import { RORTYPER, DIMENSJONER } from '../constants/observations.js'

const today = new Date().toISOString().split('T')[0]

const FIELD_S = {
  label: { fontSize: 10, color: '#64748B', letterSpacing: '0.1em', marginBottom: 5, display: 'block' },
  input: {
    width: '100%', padding: '12px 14px', boxSizing: 'border-box',
    background: '#111827', border: '1px solid #1E2A3A', borderRadius: 8,
    color: '#F1F5F9', fontSize: 13, fontFamily: "'IBM Plex Mono','Courier New',monospace",
    outline: 'none',
  },
  section: { fontSize: 11, fontWeight: 700, color: '#64748B', letterSpacing: '0.15em', marginBottom: 12, marginTop: 28 },
}

function Field({ label, required, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <label style={FIELD_S.label}>{label.toUpperCase()}{required && <span style={{ color: '#EF4444' }}> *</span>}</label>
      {children}
    </div>
  )
}

export default function NewJob() {
  const navigate = useNavigate()
  const [form, setForm] = useState({
    addr: '', kunde: '', firma: '', operatør: '', ledId: '',
    fraKum: '', tilKum: '', retning: 'FRA',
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
      document.querySelector('[data-err="true"]')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      return
    }

    const job = {
      id: `JOB-${Date.now()}`,
      ...form,
      hastighet: parseFloat(form.hastighet) || 0.1,
      lengde: parseFloat(form.lengde) || 0,
      obs: [],
      status: 'aktiv',
      createdAt: new Date().toISOString(),
    }
    saveJob(job)
    navigate(`/analyze/${job.id}`)
  }

  const inp = (k) => ({
    ...FIELD_S.input,
    borderColor: errors[k] ? '#EF4444' : '#1E2A3A',
    value: form[k],
    onChange: e => set(k, e.target.value),
    'data-err': errors[k] ? 'true' : 'false',
  })

  const sel = (k, opts) => (
    <select
      style={{ ...FIELD_S.input, borderColor: errors[k] ? '#EF4444' : '#1E2A3A' }}
      value={form[k]}
      onChange={e => set(k, e.target.value)}
    >
      {opts.map(o => <option key={o.kode ?? o} value={o.kode ?? o}>{o.label ?? o}</option>)}
    </select>
  )

  return (
    <div style={{ minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '24px 16px 100px' }}>
        <div style={{ marginBottom: 24 }}>
          <div style={{ fontSize: 20, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>Ny inspeksjon</div>
          <div style={{ fontSize: 11, color: '#475569' }}>Obligatoriske felter iht. RIN T25:2012 er merket *</div>
        </div>

        <div style={FIELD_S.section}>OPPDRAG</div>
        <Field label="Adresse" required><input {...inp('addr')} placeholder="Gateveien 1, 0000 By" /></Field>
        <Field label="Kunde" required><input {...inp('kunde')} placeholder="Firma AS" /></Field>
        <Field label="Firma (utfører)" required><input {...inp('firma')} placeholder="Rørentreprenør AS" /></Field>
        <Field label="Operatør" required><input {...inp('operatør')} placeholder="Navn Navnesen" /></Field>
        <Field label="Dato" required><input type="date" {...inp('dato')} /></Field>

        <div style={FIELD_S.section}>LEDNINGSINFO (T25:2012)</div>
        <Field label="Lednings-ID" required><input {...inp('ledId')} placeholder="LED-001" /></Field>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Fra-kum" required><input {...inp('fraKum')} placeholder="KUM-A" /></Field>
          <Field label="Til-kum" required><input {...inp('tilKum')} placeholder="KUM-B" /></Field>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Inspeksjonsretning">
            {sel('retning', [{ kode: 'FRA', label: 'FRA' }, { kode: 'TIL', label: 'TIL' }])}
          </Field>
          <Field label="Lengde (m)" required><input type="number" {...inp('lengde')} placeholder="50" min="0" /></Field>
        </div>

        <div style={FIELD_S.section}>RØRDATA</div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Rørtype">{sel('rortype', RORTYPER)}</Field>
          <Field label="Dimensjon (mm)">{sel('dim', DIMENSJONER)}</Field>
        </div>
        <Field label="Kamerahastighet (m/s)">
          <input type="number" {...inp('hastighet')} placeholder="0.10" step="0.01" min="0.01" max="5" />
        </Field>

        {Object.keys(errors).length > 0 && (
          <div style={{ background: '#1F1015', border: '1px solid #EF444440', borderRadius: 8, padding: '10px 14px', marginBottom: 16, fontSize: 11, color: '#EF4444' }}>
            Fyll ut alle obligatoriske felt (markert med *)
          </div>
        )}

        <button
          onClick={submit}
          style={{
            width: '100%', padding: '18px', marginTop: 8,
            background: 'linear-gradient(135deg, #1D4ED8, #3B82F6)',
            color: '#fff', border: 'none', borderRadius: 12,
            fontSize: 15, fontWeight: 700, letterSpacing: '0.1em', cursor: 'pointer',
            fontFamily: 'inherit', boxShadow: '0 4px 20px #1D4ED840',
          }}
        >
          Start analyse →
        </button>
      </div>
    </div>
  )
}
