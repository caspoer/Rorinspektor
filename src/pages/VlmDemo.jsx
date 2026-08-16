import { useRef, useState } from 'react'
import Header from '../components/Header.jsx'
import { OBSERVATIONS } from '../constants/observations.js'
import { generateVlmReport, imageFileToBase64 } from '../lib/vlmDemo.js'
import { T } from '../theme.js'

const ACCEPTED_IMAGES = 'image/jpeg,image/png,image/webp,image/*'

function findObs(kode) {
  return OBSERVATIONS.find(x => x.kode === kode)
}

function obsLabel(kode) {
  const o = findObs(kode)
  return o ? `${o.ikon || ''} ${o.navn}`.trim() : kode
}

export default function VlmDemo() {
  const fileRef = useRef()
  const [previews, setPreviews] = useState([]) // [{ name, url }]
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null) // { findings, reportText }
  const [adresse, setAdresse] = useState('')
  const [rortype, setRortype] = useState('')

  const handleFiles = async (files) => {
    if (!files || files.length === 0) return
    setError('')
    setResult(null)
    setPreviews(Array.from(files).map(f => ({ name: f.name, url: URL.createObjectURL(f) })))
    setLoading(true)
    try {
      const images = await Promise.all(Array.from(files).map(async f => ({
        base64Jpeg: await imageFileToBase64(f),
      })))
      const res = await generateVlmReport(images, { adresse, rortype })
      setResult(res)
    } catch (e) {
      setError(e.message || 'Noe gikk galt')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 720, margin: '0 auto', padding: '24px 16px 60px' }}>
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, padding: '20px 24px', marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, margin: '0 0 4px', color: T.textPrimary }}>AI-demo</h1>
          <p style={{ fontSize: 13, color: T.textMuted, margin: '0 0 20px' }}>
            Last opp ett eller flere bilder fra en rørinspeksjon. Vår finjusterte modell finner avvik og skriver et
            utkast til rapporttekst — dette er en prototype, ikke en ferdig rapport.
          </p>

          <div style={{ display: 'flex', gap: 10, marginBottom: 14 }}>
            <input
              placeholder="Adresse (valgfritt)"
              value={adresse}
              onChange={e => setAdresse(e.target.value)}
              style={{ flex: 1, padding: '8px 10px', border: `1px solid ${T.inputBorder}`, borderRadius: 6, background: T.input, fontSize: 13, fontFamily: T.fontSans }}
            />
            <input
              placeholder="Rørtype (valgfritt)"
              value={rortype}
              onChange={e => setRortype(e.target.value)}
              style={{ flex: 1, padding: '8px 10px', border: `1px solid ${T.inputBorder}`, borderRadius: 6, background: T.input, fontSize: 13, fontFamily: T.fontSans }}
            />
          </div>

          <input
            ref={fileRef}
            type="file"
            accept={ACCEPTED_IMAGES}
            multiple
            onChange={e => handleFiles(e.target.files)}
            style={{ fontSize: 13 }}
          />

          {previews.length > 0 && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 16 }}>
              {previews.map((p, i) => (
                <img key={i} src={p.url} alt={p.name} style={{ width: 84, height: 64, objectFit: 'cover', borderRadius: 6, border: `1px solid ${T.border}` }} />
              ))}
            </div>
          )}

          {loading && (
            <div style={{ marginTop: 16, fontSize: 13, color: T.textMuted }}>
              Analyserer bilder og genererer rapport … (kan ta litt tid på CPU/liten GPU)
            </div>
          )}

          {error && (
            <div style={{ marginTop: 16, padding: '10px 14px', background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, borderRadius: 6, color: T.danger, fontSize: 13 }}>
              {error}
            </div>
          )}
        </div>

        {result && (
          <>
            <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, padding: '20px 24px', marginBottom: 20 }}>
              <h2 style={{ fontSize: 16, fontWeight: 700, margin: '0 0 12px', color: T.textPrimary }}>
                Funn ({result.findings.length})
              </h2>
              {result.findings.length === 0 ? (
                <div style={{ fontSize: 13, color: T.textMuted }}>Ingen avvik funnet.</div>
              ) : (
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                  <thead>
                    <tr>
                      {['Kode', 'Observasjon', 'Grad', 'Kl.', 'Merknad'].map(h => (
                        <th key={h} style={{ textAlign: 'left', padding: '6px 8px', borderBottom: `1px solid ${T.border}`, color: T.textMuted, fontWeight: 700, fontSize: 10, letterSpacing: '0.04em' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.findings.map((o, i) => (
                      <tr key={i}>
                        <td style={{ padding: '6px 8px', borderBottom: `1px solid ${T.borderLight}`, fontWeight: 700 }}>{o.kode}</td>
                        <td style={{ padding: '6px 8px', borderBottom: `1px solid ${T.borderLight}` }}>{obsLabel(o.kode)}</td>
                        <td style={{ padding: '6px 8px', borderBottom: `1px solid ${T.borderLight}` }}>{findObs(o.kode)?.info ? '—' : o.grad}</td>
                        <td style={{ padding: '6px 8px', borderBottom: `1px solid ${T.borderLight}` }}>{o.klokke}</td>
                        <td style={{ padding: '6px 8px', borderBottom: `1px solid ${T.borderLight}`, color: T.textMuted }}>{o.merknad}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 10, padding: '20px 24px' }}>
              <h2 style={{ fontSize: 16, fontWeight: 700, margin: '0 0 12px', color: T.textPrimary }}>Rapportutkast</h2>
              <div style={{ fontSize: 13, color: T.textBody, lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{result.reportText}</div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
