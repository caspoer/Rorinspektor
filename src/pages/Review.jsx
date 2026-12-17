import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getJob, saveReviewJob, saveToDataset } from '../lib/storage.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER } from '../constants/observations.js'
import { T } from '../theme.js'
import { requiresPositionReview, parseReviewedDistance } from '../lib/livePosition.js'
import { readReviewFindings, reviewTarget, saveConfirmedReview } from '../lib/reviewObservations.js'

function FindingCard({ f, onUpdate }) {
  const obs = OBSERVATIONS.find(o => o.id === f.type || o.kode === f.kode)
  const needsPosition = requiresPositionReview(f)
  const distanceText = f.distanceDraft ?? (f.avstand == null ? '' : String(f.avstand))
  const distanceValue = parseReviewedDistance(distanceText)
  const canConfirm = !needsPosition || distanceValue !== null
  const needsClassification = f.type === 'observasjon' && f.kode === 'OBS'
  const sevInfo = SEVERITY.find(s => s.grad === f.grad)
  const statusStyle = {
    confirmed: { border: T.success, label: '✓ Bekreftet', bg: T.successLight, color: T.success },
    rejected: { border: T.danger, label: '✕ Avvist', bg: T.dangerLight, color: T.danger },
    normal: { border: '#059669', label: '~ Normalt', bg: '#ECFDF5', color: '#059669' },
    pending: { border: obs?.farge || T.accent, label: 'Venter', bg: T.card, color: T.textMuted },
  }[f.status || 'pending']

  return (
    <div style={{
      background: T.card, border: `1px solid ${statusStyle.border}30`, borderLeft: `4px solid ${statusStyle.border}`,
      borderRadius: 14, overflow: 'hidden', marginBottom: 14, boxShadow: T.shadow,
      opacity: f.status === 'rejected' ? 0.6 : 1,
    }}>
      <div style={{ display: 'flex', gap: 0 }}>
        {f.frameBase64 && !needsPosition && (
          <img src={`data:image/jpeg;base64,${f.frameBase64}`} alt="Frame" style={{ width: 110, height: 110, objectFit: 'cover', flexShrink: 0 }} />
        )}
        <div style={{ padding: '12px 14px', flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
              <span style={{ fontSize: 22, flexShrink: 0 }}>{obs?.ikon || '◦'}</span>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: T.textPrimary, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{f.navn}</div>
                <div style={{ fontSize: 11, color: statusStyle.border, fontWeight: 700, fontFamily: T.font }}>
                  {f.kode} · {f.avstand == null ? 'Posisjon ukjent' : `${f.avstand} m`} · AI-score: {f.confidence}
                </div>
              </div>
            </div>
            <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: '0.05em', padding: '4px 8px', borderRadius: 4, background: statusStyle.bg, color: statusStyle.color, flexShrink: 0 }}>
              {statusStyle.label}
            </span>
          </div>
        </div>
      </div>

      <div style={{ padding: '0 14px 14px' }}>
        {needsPosition && (
          <div style={{ marginBottom: 12, padding: 10, borderRadius: 8, background: T.input, border: `1px solid ${T.border}` }}>
            {f.frameBase64 && <img src={`data:image/jpeg;base64,${f.frameBase64}`} alt="Inspeksjonsfoto med DVR-overlegg" style={{ width: '100%', maxHeight: 360, objectFit: 'contain', display: 'block', marginBottom: 8 }} />}
            <div style={{ fontSize: 12, color: T.textBody }}>
              DVR: {f.ocrMeter == null ? 'Uleselig eller usikker' : `${f.ocrMeter} m`}
              {f.ocrDate && ` · ${f.ocrDate}`}
            </div>
            <label style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, display: 'block', marginTop: 8 }}>
              Posisjon fra valgt lengdereferanse (m)
              <input type="text" inputMode="decimal" value={distanceText} onChange={e => onUpdate({
                distanceDraft: e.target.value, avstand: parseReviewedDistance(e.target.value), status: 'pending', positionChecked: false,
              })} style={{ width: '100%', boxSizing: 'border-box', marginTop: 4, padding: 8, border: `1px solid ${T.inputBorder}`, borderRadius: 6, fontSize: 14 }} />
            </label>
            <div style={{ fontSize: 11, color: T.textMuted, marginTop: 6 }}>
              {f.ocrMeter != null && f.ocrMeter < 0
                ? 'Negativ DVR-verdi: avklar nullpunkt og retning før rapportposisjonen fylles inn. Ikke fjern minustegnet automatisk.'
                : 'Sjekk DVR-overlegget før du bekrefter. Uleselig posisjon må fylles inn manuelt eller utelates.'}
            </div>
          </div>
        )}
        {needsClassification && (
          <div style={{ marginBottom: 12, padding: '10px', borderRadius: 8, background: '#FFF7ED', border: '1px solid #FED7AA' }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: '#9A3412', marginBottom: 7 }}>VELG OBSERVASJONSTYPE FØR BEKREFTELSE</div>
            <select
              value=""
              onChange={e => {
                const selected = OBSERVATIONS.find(o => o.id === e.target.value)
                if (selected) onUpdate({ type: selected.id, kode: selected.kode, navn: selected.navn, grad: selected.info ? 0 : f.grad })
              }}
              style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 7, color: T.textPrimary, fontSize: 12, padding: '8px 10px', fontFamily: T.fontSans }}
            >
              <option value="" disabled>Velg riktig WRC-observasjon …</option>
              {OBSERVATIONS.map(o => <option key={o.id} value={o.id}>{o.kode} — {o.navn}</option>)}
            </select>
          </div>
        )}
        {!obs?.info && (
          <div style={{ marginBottom: 10 }}>
            <div style={{ fontSize: 10, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 6 }}>ALVORLIGHETSGRAD</div>
            <div style={{ display: 'flex', gap: 5 }}>
              {SEVERITY.map(s => (
                <button key={s.grad} onClick={() => onUpdate({ grad: s.grad })} style={{
                  flex: 1, padding: '8px 4px', border: `2px solid ${f.grad === s.grad ? s.farge : T.border}`,
                  borderRadius: 8, background: f.grad === s.grad ? `${s.farge}15` : T.input,
                  color: f.grad === s.grad ? s.farge : T.textMuted,
                  fontFamily: T.fontSans, fontSize: 12, fontWeight: 700, cursor: 'pointer',
                }}>
                  {s.grad}
                </button>
              ))}
            </div>
            {sevInfo && <div style={{ fontSize: 11, color: sevInfo.farge, marginTop: 4, fontWeight: 600 }}>{sevInfo.label}</div>}
          </div>
        )}

        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 10, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 6 }}>KLOKKESTILLING</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {KLOKKE_POSISJONER.map(k => (
              <button key={k} onClick={() => onUpdate({ klokke: k })} style={{
                width: 36, height: 36, border: `1.5px solid ${f.klokke === k ? T.accent : T.border}`,
                borderRadius: 7, background: f.klokke === k ? T.accentLight : T.input,
                color: f.klokke === k ? T.accent : T.textBody,
                fontFamily: T.font, fontSize: 12, fontWeight: 700, cursor: 'pointer',
              }}>
                {k}
              </button>
            ))}
          </div>
        </div>

        <div style={{ marginBottom: 12 }}>
          <div style={{ fontSize: 10, fontWeight: 600, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 5 }}>MERKNAD</div>
          <textarea value={f.merknad || ''} onChange={e => onUpdate({ merknad: e.target.value })} rows={2}
            style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 7, color: T.textPrimary, fontSize: 12, padding: '8px 10px', fontFamily: T.fontSans, resize: 'none', outline: 'none', boxSizing: 'border-box' }}
            placeholder="Valgfri merknad..."
          />
        </div>

        <div style={{ display: 'flex', gap: 6 }}>
          <button onClick={() => onUpdate({ status: 'rejected' })} style={{ flex: 1, padding: '9px 6px', border: `1.5px solid ${T.danger}`, borderRadius: 8, background: f.status === 'rejected' ? T.dangerLight : 'transparent', color: T.danger, fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            ✕ Avvis
          </button>
          <button onClick={() => onUpdate({ status: 'normal' })} style={{ flex: 1, padding: '9px 6px', border: '1.5px solid #059669', borderRadius: 8, background: f.status === 'normal' ? '#ECFDF5' : 'transparent', color: '#059669', fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            ~ Normalt
          </button>
          <button disabled={needsClassification || !canConfirm} onClick={() => onUpdate({ status: 'confirmed', ...(needsPosition ? { avstand: distanceValue, positionChecked: true } : {}) })} style={{ flex: 2, padding: '9px 6px', border: 'none', borderRadius: 8, background: f.status === 'confirmed' ? 'linear-gradient(135deg, #065F46, #059669)' : T.input, color: f.status === 'confirmed' ? '#fff' : T.textBody, fontSize: 12, fontWeight: 700, cursor: needsClassification || !canConfirm ? 'not-allowed' : 'pointer', opacity: needsClassification || !canConfirm ? 0.55 : 1, fontFamily: T.fontSans }}>
            {needsClassification ? 'Velg type først' : !canConfirm ? 'Angi posisjon' : needsPosition ? '✓ Bekreft posisjon og funn' : '✓ Bekreft'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Review() {
  const { id, jobId, segId } = useParams()
  const navigate = useNavigate()

  const actualJobId = jobId || id
  const findingsKey = segId ? `findings_${actualJobId}_${segId}` : `findings_${actualJobId}`
  const reportPath = `/report/${actualJobId}`

  const [job] = useState(() => getJob(actualJobId))
  const [findings, setFindings] = useState(() => {
    const raw = sessionStorage.getItem(findingsKey)
    return raw ? readReviewFindings(JSON.parse(raw), findingsKey).map(f => ({ ...f, status: 'pending', klokke: f.klokke || '12' })) : []
  })
  const [finishing, setFinishing] = useState(false)
  const [saveError, setSaveError] = useState('')

  const target = reviewTarget(job, segId)
  const seg = target === job ? null : target

  const updateFinding = (i, patch) => {
    setFindings(prev => {
      const next = [...prev]
      next[i] = { ...next[i], ...patch }
      return next
    })
  }

  const finishReview = async () => {
    setFinishing(true)
    setSaveError('')
    const confirmed = findings
      .filter(f => f.status === 'confirmed')
      .map(f => {
        const o = OBSERVATIONS.find(x => x.id === f.type || x.kode === f.kode)
        return { ...f, grad: o?.info ? 0 : f.grad }
      })
    const normalOnes = findings.filter(f => f.status === 'normal')

    try {
      await saveConfirmedReview({ getJob, saveJob: saveReviewJob, jobId: actualJobId, segmentId: segId, confirmed })

      await Promise.all(confirmed.map(f => saveToDataset({
        image_url: f.frameBase64 ? `data:image/jpeg;base64,${f.frameBase64}` : '',
        observation_type: f.type, kode: f.kode, label: f.navn,
        description: f.merknad, severity: f.grad, position: `kl. ${f.klokke}`,
        bbox: f.bbox || null,
        confidence: f.confidence,
        rortype: seg ? seg.material : job?.rortype,
        dimensjon: seg ? seg.dim : job?.dim,
        source_file: seg ? seg.navn : job?.ledId,
        group_id: actualJobId,
        verified: true,
      })))

      await Promise.all(normalOnes.filter(f => f.frameBase64).map(f => saveToDataset({
        image_url: `data:image/jpeg;base64,${f.frameBase64}`,
        observation_type: 'normal', kode: 'NORMAL', label: 'Normalt rør',
        description: 'Referansebilde — normalt rør uten avvik',
        severity: 0, position: '', confidence: 100,
        rortype: seg ? seg.material : job?.rortype,
        dimensjon: seg ? seg.dim : job?.dim,
        source_file: seg ? seg.navn : job?.ledId,
        group_id: actualJobId,
        verified: true,
        negative_confirmed: true,
      })))

      sessionStorage.removeItem(findingsKey)
      navigate(reportPath)
    } catch (error) {
      setSaveError(error.message || 'Kunne ikke lagre gjennomgangen. Prøv igjen.')
      setFinishing(false)
    }
  }

  if (!job) return <div style={{ padding: 40, color: T.danger }}>Jobb ikke funnet</div>

  if (!target && findings.length > 0) {
    return <div style={{ padding: 40, color: T.danger }}><Header back />Åpne AI-gjennomgang fra riktig rørstrekk.</div>
  }

  if (findings.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
        <Header back />
        <div style={{ maxWidth: 560, margin: '0 auto', padding: '60px 16px', textAlign: 'center' }}>
          <div style={{ fontSize: 56, marginBottom: 16 }}>✅</div>
          <div style={{ fontSize: 16, fontWeight: 700, color: T.success, marginBottom: 8 }}>Ingen avvik funnet</div>
          <div style={{ fontSize: 13, color: T.textMuted, marginBottom: 32 }}>AI foreslo ingen observasjoner i de analyserte bildene. Dette bekrefter ikke at røret er feilfritt.</div>
          <button onClick={() => navigate(reportPath)}
            style={{ padding: '16px 32px', background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', border: 'none', borderRadius: 12, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
            Se rapport →
          </button>
        </div>
        <BottomNav />
      </div>
    )
  }

  const confirmedCount = findings.filter(f => f.status === 'confirmed').length
  const rejectedCount = findings.filter(f => f.status === 'rejected').length
  const normalCount = findings.filter(f => f.status === 'normal').length
  const pendingCount = findings.length - confirmedCount - rejectedCount - normalCount

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '16px 16px 140px' }}>

        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '14px 16px', marginBottom: 16, boxShadow: T.shadow, position: 'sticky', top: 8, zIndex: 10 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
            <span style={{ fontSize: 13, fontWeight: 700, color: T.textPrimary }}>{findings.length} funn — gå gjennom og bekreft hvert enkelt</span>
          </div>
          <div style={{ fontSize: 12, color: T.textMuted }}>
            ✓ {confirmedCount} bekreftet · ✕ {rejectedCount} avvist · ~ {normalCount} normalt · ⬜ {pendingCount} venter
          </div>
          <div style={{ background: T.bg, borderRadius: 4, height: 6, overflow: 'hidden', marginTop: 8 }}>
            <div style={{ height: '100%', borderRadius: 4, background: T.success, transition: 'width 0.3s', width: `${((findings.length - pendingCount) / findings.length) * 100}%` }} />
          </div>
        </div>

        {findings.map((f, i) => (
          <FindingCard key={f.id || i} f={f} onUpdate={patch => updateFinding(i, patch)} />
        ))}
      </div>

      <div style={{ position: 'fixed', bottom: 64, left: 0, right: 0, background: T.card, borderTop: `1px solid ${T.border}`, padding: '12px 16px' }}>
        {saveError && <p role="alert" style={{ color: T.danger }}>{saveError}</p>}
        <button onClick={finishReview} disabled={finishing} style={{
          width: '100%', padding: '15px 8px', border: 'none', borderRadius: 12,
          background: pendingCount > 0 ? T.border : 'linear-gradient(135deg, #1D4ED8, #2563EB)',
          color: pendingCount > 0 ? T.textMuted : '#fff',
          fontSize: 15, fontWeight: 700, cursor: finishing ? 'not-allowed' : 'pointer', fontFamily: T.fontSans,
        }}>
          {finishing ? 'Lagrer…' : pendingCount > 0 ? `Fullfør gjennomgang (${pendingCount} venter fortsatt) →` : 'Fullfør og gå til rapport →'}
        </button>
      </div>
      <BottomNav />
    </div>
  )
}
