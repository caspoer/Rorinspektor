import { useState, useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { getJob, saveJob } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY } from '../constants/observations.js'
import { downloadGeminiTv } from '../lib/geminiTv.js'
import { downloadPdf } from '../lib/exportPdf.js'
import { generateReport } from '../lib/anthropic.js'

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
        .catch(() => setReportText('Rapport ikke tilgjengelig – sjekk API-nøkkel.'))
        .finally(() => setLoadingReport(false))
    }
  }, [job])

  if (!job) return <div style={{ padding: 40, color: '#EF4444' }}>Jobb ikke funnet</div>

  const confirmed = (job.obs || []).filter(o => o.status === 'confirmed')
  const maxGrad = confirmed.length > 0 ? Math.max(...confirmed.map(o => o.grad)) : 0
  const maxSev = SEVERITY.find(s => s.grad === maxGrad)

  const handleMarkFerdig = () => {
    const updated = { ...job, status: 'ferdig' }
    saveJob(updated)
    setJob(updated)
  }

  const handlePdf = async () => {
    setPdfLoading(true)
    try { downloadPdf(job, confirmed, reportText) }
    finally { setPdfLoading(false) }
  }

  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || '#94A3B8'
  const obsInfo = (type, kode) => OBSERVATIONS.find(o => o.id === type || o.kode === kode) || { ikon: '◦', farge: '#6B7280' }

  const S = {
    page: { minHeight: '100vh', background: '#0A0E1A', color: '#E2E8F0', fontFamily: "'IBM Plex Mono','Courier New',monospace" },
    inner: { maxWidth: 700, margin: '0 auto', padding: '24px 16px 40px' },
    section: { fontSize: 10, fontWeight: 700, color: '#475569', letterSpacing: '0.15em', marginBottom: 10, marginTop: 24 },
    infoGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px 20px', background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '14px 16px', marginBottom: 8 },
    infoRow: { display: 'flex', flexDirection: 'column', gap: 2 },
    infoLabel: { fontSize: 9, color: '#475569', letterSpacing: '0.1em' },
    infoVal: { fontSize: 12, color: '#F1F5F9' },
    btn: { padding: '16px', border: 'none', borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit', letterSpacing: '0.06em' },
  }

  return (
    <div style={S.page}>
      <Header back />
      <div style={S.inner}>

        {/* Title */}
        <div style={{ marginBottom: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 4 }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: '#F1F5F9' }}>Inspeksjonsrapport</div>
            {job.status === 'ferdig' && (
              <span style={{ fontSize: 9, fontWeight: 700, color: '#10B981', background: '#064E3B', borderRadius: 4, padding: '3px 8px', letterSpacing: '0.1em' }}>FULLFØRT</span>
            )}
          </div>
          <div style={{ fontSize: 10, color: '#475569' }}>RIN T25:2012 · EN 13508-2 · Gemini-TV kompatibel</div>
        </div>

        {/* Summary badge */}
        {confirmed.length > 0 && (
          <div style={{ background: `${maxSev?.farge || '#3B82F6'}15`, border: `1px solid ${maxSev?.farge || '#3B82F6'}40`, borderRadius: 10, padding: '12px 16px', marginBottom: 16, display: 'flex', gap: 16, alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: 22, fontWeight: 700, color: maxSev?.farge }}>{confirmed.length}</div>
              <div style={{ fontSize: 9, color: '#475569' }}>AVVIK</div>
            </div>
            <div style={{ width: 1, height: 36, background: '#1E2A3A' }} />
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: maxSev?.farge }}>Maks: {maxSev?.label}</div>
              <div style={{ fontSize: 9, color: '#475569' }}>Høyeste alvorlighetsgrad ({maxGrad}/5)</div>
            </div>
          </div>
        )}

        {/* Job info */}
        <div style={S.section}>JOBBINFORMASJON</div>
        <div style={S.infoGrid}>
          {[
            ['Adresse', job.addr],
            ['Kunde', job.kunde],
            ['Lednings-ID', job.ledId],
            ['Fra kum', job.fraKum],
            ['Til kum', job.tilKum],
            ['Rørtype', `${job.rortype} Ø${job.dim}mm`],
            ['Lengde', `${job.lengde}m`],
            ['Retning', job.retning || 'FRA'],
            ['Operatør', job.operatør],
            ['Firma', job.firma],
            ['Dato', job.dato],
          ].map(([l, v]) => (
            <div key={l} style={S.infoRow}>
              <span style={S.infoLabel}>{l.toUpperCase()}</span>
              <span style={S.infoVal}>{v || '—'}</span>
            </div>
          ))}
        </div>

        {/* Observations table */}
        <div style={S.section}>OBSERVASJONER ({confirmed.length} stk)</div>
        {confirmed.length === 0 ? (
          <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '24px', textAlign: 'center', fontSize: 12, color: '#475569' }}>
            Ingen avvik registrert for denne inspeksjonen
          </div>
        ) : (
          <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, overflow: 'hidden' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
              <thead>
                <tr style={{ background: '#111827', borderBottom: '1px solid #1E2A3A' }}>
                  {['Avstand', 'Kode', 'Type', 'Grad', 'Klokke', 'Merknad'].map(h => (
                    <th key={h} style={{ padding: '10px 12px', textAlign: 'left', color: '#64748B', fontSize: 9, letterSpacing: '0.1em', fontWeight: 700 }}>{h.toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {confirmed.map((obs, i) => {
                  const info = obsInfo(obs.type, obs.kode)
                  return (
                    <tr key={obs.id || i} style={{ borderBottom: '1px solid #1E2A3A' }}>
                      <td style={{ padding: '10px 12px', color: '#94A3B8' }}>{typeof obs.avstand === 'number' ? obs.avstand.toFixed(1) : obs.avstand}m</td>
                      <td style={{ padding: '10px 12px', fontWeight: 700, color: info.farge }}>{obs.kode}</td>
                      <td style={{ padding: '10px 12px', color: '#E2E8F0' }}>
                        <span style={{ marginRight: 6 }}>{info.ikon}</span>{obs.navn}
                      </td>
                      <td style={{ padding: '10px 12px', fontWeight: 700, color: sevColor(obs.grad) }}>{obs.grad}/5</td>
                      <td style={{ padding: '10px 12px', color: '#94A3B8' }}>kl. {obs.klokke || '—'}</td>
                      <td style={{ padding: '10px 12px', color: '#64748B', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{obs.merknad || '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* AI Report text */}
        {confirmed.length > 0 && (
          <>
            <div style={S.section}>VURDERING OG ANBEFALINGER</div>
            <div style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 10, padding: '16px 18px', fontSize: 12, lineHeight: 1.7, color: '#CBD5E1', whiteSpace: 'pre-wrap', minHeight: 80 }}>
              {loadingReport ? (
                <span style={{ color: '#475569' }}>Genererer vurdering...</span>
              ) : (
                reportText || <span style={{ color: '#475569' }}>—</span>
              )}
            </div>
          </>
        )}

        {/* Actions */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 28 }}>
          <button
            onClick={handlePdf}
            disabled={pdfLoading}
            style={{ ...S.btn, background: 'linear-gradient(135deg,#065F46,#10B981)', color: '#fff' }}
          >
            {pdfLoading ? '...' : '↓ Last ned PDF'}
          </button>
          <button
            onClick={() => downloadGeminiTv(job, confirmed)}
            style={{ ...S.btn, background: 'transparent', border: '1px solid #1E3A5F', color: '#60A5FA' }}
          >
            ↓ Gemini-TV .txt
          </button>
        </div>

        {job.status !== 'ferdig' && (
          <button
            onClick={handleMarkFerdig}
            style={{ ...S.btn, width: '100%', marginTop: 12, background: 'transparent', border: '1px solid #1E2A3A', color: '#475569' }}
          >
            ✓ Merk som fullført
          </button>
        )}
      </div>
    </div>
  )
}
