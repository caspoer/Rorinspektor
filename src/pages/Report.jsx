import { useState, useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'
import { downloadGeminiTv } from '../lib/geminiTv.js'
import { downloadPdf } from '../lib/exportPdf.js'
import { generateReport } from '../lib/anthropic.js'
import { T } from '../theme.js'

export default function Report() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [job, setJob] = useState(() => getJob(id))
  const [reportText, setReportText] = useState('')
  const [loadingReport, setLoadingReport] = useState(false)
  const [pdfLoading, setPdfLoading] = useState(false)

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

  const confirmed = (job.obs || []).filter(o => o.status === 'confirmed')
  const maxGrad = confirmed.length > 0 ? Math.max(...confirmed.map(o => o.grad)) : 0
  const maxSev = SEVERITY.find(s => s.grad === maxGrad)
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type, kode) => OBSERVATIONS.find(o => o.id === type || o.kode === kode) || { ikon: '◦', farge: T.textMuted }

  const handleMarkFerdig = () => {
    const updated = { ...job, status: 'ferdig' }
    saveJob(updated)
    setJob(updated)
  }

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 700, margin: '0 auto', padding: '20px 16px 100px' }}>

        {/* Title */}
        <div style={{ marginBottom: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 4 }}>
            <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary }}>Inspeksjonsrapport</h1>
            {job.status === 'ferdig' && (
              <span style={{ fontSize: 10, fontWeight: 700, color: T.success, background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 20, padding: '4px 10px', letterSpacing: '0.08em' }}>FULLFØRT</span>
            )}
          </div>
          <p style={{ fontSize: 12, color: T.textMuted, fontFamily: T.font }}>RIN T25:2012 · EN 13508-2 · Gemini-TV kompatibel</p>
        </div>

        {/* Summary */}
        {confirmed.length > 0 && (
          <div style={{ background: `${maxSev?.farge || T.accent}10`, border: `1px solid ${maxSev?.farge || T.accent}30`, borderRadius: 12, padding: '14px 18px', marginBottom: 20, display: 'flex', gap: 16, alignItems: 'center' }}>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 28, fontWeight: 700, color: maxSev?.farge }}>{confirmed.length}</div>
              <div style={{ fontSize: 10, color: T.textMuted, fontFamily: T.font }}>AVVIK</div>
            </div>
            <div style={{ width: 1, height: 40, background: T.border }} />
            <div>
              <div style={{ fontSize: 14, fontWeight: 700, color: maxSev?.farge }}>Maks: {maxSev?.label}</div>
              <div style={{ fontSize: 11, color: T.textMuted }}>Høyeste alvorlighetsgrad ({maxGrad}/5)</div>
            </div>
          </div>
        )}

        {/* Job info */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10, marginTop: 20 }}>JOBBINFORMASJON</div>
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px 24px' }}>
            {[['Adresse', job.addr], ['Kunde', job.kunde], ['Lednings-ID', job.ledId], ['Fra kum', job.fraKum], ['Til kum', job.tilKum], ['Rørtype', `${job.rortype} Ø${job.dim}mm`], ['Lengde', `${job.lengde}m`], ['Retning', job.retning || 'FRA'], ['Operatør', job.operatør], ['Firma', job.firma], ['Dato', job.dato]].map(([l, v]) => (
              <div key={l}>
                <div style={{ fontSize: 10, color: T.textMuted, fontFamily: T.font, letterSpacing: '0.06em' }}>{l.toUpperCase()}</div>
                <div style={{ fontSize: 13, fontWeight: 600, color: T.textPrimary, marginTop: 2 }}>{v || '—'}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Observations */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10 }}>OBSERVASJONER ({confirmed.length} stk)</div>
        {confirmed.length === 0 ? (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '24px', textAlign: 'center', color: T.textMuted, fontSize: 13 }}>
            Ingen avvik registrert
          </div>
        ) : (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, overflow: 'hidden', boxShadow: T.shadow }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ background: T.bg, borderBottom: `1px solid ${T.border}` }}>
                  {['Avstand', 'Kode', 'Type', 'Grad', 'Klokke', 'Merknad'].map(h => (
                    <th key={h} style={{ padding: '10px 12px', textAlign: 'left', color: T.textLabel, fontSize: 10, letterSpacing: '0.08em', fontWeight: 700 }}>{h.toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {confirmed.map((obs, i) => {
                  const info = obsInfo(obs.type, obs.kode)
                  return (
                    <tr key={obs.id || i} style={{ borderBottom: `1px solid ${T.borderLight}` }}>
                      <td style={{ padding: '10px 12px', color: T.textMuted, fontFamily: T.font }}>{typeof obs.avstand === 'number' ? obs.avstand.toFixed(1) : obs.avstand}m</td>
                      <td style={{ padding: '10px 12px', fontWeight: 700, color: info.farge, fontFamily: T.font }}>{obs.kode}</td>
                      <td style={{ padding: '10px 12px', color: T.textBody }}><span style={{ marginRight: 5 }}>{info.ikon}</span>{obs.navn}</td>
                      <td style={{ padding: '10px 12px', fontWeight: 700, color: sevColor(obs.grad), fontFamily: T.font }}>{obs.grad}/5</td>
                      <td style={{ padding: '10px 12px', color: T.textMuted, fontFamily: T.font }}>kl. {obs.klokke || '—'}</td>
                      <td style={{ padding: '10px 12px', color: T.textMuted, maxWidth: 140, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{obs.merknad || '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* AI report text */}
        {confirmed.length > 0 && (
          <>
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10, marginTop: 24 }}>VURDERING OG ANBEFALINGER</div>
            <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px 18px', fontSize: 13, lineHeight: 1.75, color: T.textBody, whiteSpace: 'pre-wrap', minHeight: 80, boxShadow: T.shadow }}>
              {loadingReport ? <span style={{ color: T.textMuted }}>Genererer vurdering...</span> : reportText || <span style={{ color: T.textMuted }}>—</span>}
            </div>
          </>
        )}

        {/* Actions */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 24 }}>
          <button onClick={async () => { setPdfLoading(true); try { downloadPdf(job, confirmed, reportText) } finally { setPdfLoading(false) } }}
            style={{ padding: '16px', border: 'none', borderRadius: 12, background: 'linear-gradient(135deg,#065F46,#059669)', color: '#fff', fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            {pdfLoading ? '...' : '↓ Last ned PDF'}
          </button>
          <button onClick={() => downloadGeminiTv(job, confirmed)}
            style={{ padding: '16px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 12, background: T.accentLight, color: T.accent, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            ↓ Gemini-TV .txt
          </button>
        </div>

        {job.status !== 'ferdig' && (
          <button onClick={handleMarkFerdig}
            style={{ width: '100%', marginTop: 10, padding: '14px', border: `1px solid ${T.border}`, borderRadius: 12, background: T.card, color: T.textMuted, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            ✓ Merk som fullført
          </button>
        )}
      </div>
      <BottomNav />
    </div>
  )
}
