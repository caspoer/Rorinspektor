import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from '../lib/auth-context.js'
import { T } from '../theme.js'

const fieldStyle = {
  width: '100%', height: 46, borderRadius: 7, border: `1px solid ${T.inputBorder}`,
  background: T.input, color: T.textPrimary, fontSize: 14, padding: '0 13px',
  fontFamily: T.fontSans, outline: 'none',
}

function Field({ label, ...props }) {
  return (
    <label style={{ display: 'grid', gap: 7 }}>
      <span style={{ color: T.textLabel, fontSize: 12, fontWeight: 700, letterSpacing: '0.035em' }}>{label}</span>
      <input {...props} style={fieldStyle} />
    </label>
  )
}

export default function Login() {
  const { user, requiresBootstrap, serviceError, login, bootstrap, refresh } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [values, setValues] = useState({ fullName: '', email: '', password: '', confirmPassword: '' })
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const destination = location.state?.from?.pathname || '/'

  useEffect(() => {
    if (user) navigate(destination, { replace: true })
  }, [user, destination, navigate])

  const update = (key) => (event) => setValues(current => ({ ...current, [key]: event.target.value }))

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (requiresBootstrap && values.password !== values.confirmPassword) {
      setError('Passordene er ikke like.')
      return
    }
    setSubmitting(true)
    try {
      if (requiresBootstrap) {
        await bootstrap({ fullName: values.fullName, email: values.email, password: values.password })
      } else {
        await login({ email: values.email, password: values.password })
      }
      navigate(destination, { replace: true })
    } catch (submitError) {
      setError(submitError.message || 'Innloggingen mislyktes.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main style={{ minHeight: '100vh', background: T.bg, display: 'grid', placeItems: 'center', padding: 22, fontFamily: T.fontSans }}>
      <section style={{ width: '100%', maxWidth: 430, background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, boxShadow: T.shadowMd, overflow: 'hidden' }}>
        <header style={{ background: T.dark, color: T.darkText, padding: '26px 28px 24px', borderBottom: `1px solid ${T.darkBorder}` }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 23 }}>
            <div style={{ width: 38, height: 38, borderRadius: 9, background: 'linear-gradient(135deg, #5558C5, #2D2F82)', display: 'grid', placeItems: 'center', color: '#E4E5F9', fontSize: 18 }}>⬡</div>
            <div>
              <div style={{ fontSize: 18, fontWeight: 750, letterSpacing: '0.01em' }}>Rørinspektør</div>
              <div style={{ color: '#969AA6', fontSize: 11, marginTop: 2, letterSpacing: '0.06em' }}>INTERN INSPEKSJON OG RAPPORTERING</div>
            </div>
          </div>
          <h1 style={{ fontSize: 22, margin: 0, fontWeight: 700 }}>
            {requiresBootstrap ? 'Opprett første administrator' : 'Logg inn'}
          </h1>
          <p style={{ margin: '8px 0 0', color: '#AEB2BD', fontSize: 13.5, lineHeight: 1.5 }}>
            {requiresBootstrap
              ? 'Dette gjøres én gang. Administratoren kan deretter opprette ansatte og inspektører.'
              : 'Tilgang til kundeoppdrag, inspeksjonsfiler og godkjente rapporter krever en gyldig brukerkonto.'}
          </p>
        </header>

        <form onSubmit={submit} style={{ padding: '25px 28px 28px', display: 'grid', gap: 17 }}>
          {requiresBootstrap && <Field label="FULLT NAVN" autoComplete="name" value={values.fullName} onChange={update('fullName')} required />}
          <Field label="E-POST" type="email" autoComplete="username" value={values.email} onChange={update('email')} required />
          <Field label="PASSORD" type="password" autoComplete={requiresBootstrap ? 'new-password' : 'current-password'} minLength={12} value={values.password} onChange={update('password')} required />
          {requiresBootstrap && <Field label="BEKREFT PASSORD" type="password" autoComplete="new-password" minLength={12} value={values.confirmPassword} onChange={update('confirmPassword')} required />}

          {(error || serviceError) && (
            <div role="alert" style={{ padding: '11px 12px', borderRadius: 7, background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, color: T.danger, fontSize: 13, lineHeight: 1.45 }}>
              {error || serviceError}
            </div>
          )}

          <button type="submit" disabled={submitting || Boolean(serviceError)} style={{ height: 47, border: 0, borderRadius: 7, background: submitting || serviceError ? '#8789B2' : T.accent, color: '#fff', fontSize: 14, fontWeight: 750, cursor: submitting || serviceError ? 'default' : 'pointer', fontFamily: T.fontSans }}>
            {submitting ? 'VENTER…' : requiresBootstrap ? 'OPPRETT ADMINISTRATOR' : 'LOGG INN'}
          </button>

          {serviceError && (
            <button type="button" onClick={refresh} style={{ background: 'none', border: 0, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
              Prøv tilkoblingen på nytt
            </button>
          )}
        </form>
      </section>
    </main>
  )
}
