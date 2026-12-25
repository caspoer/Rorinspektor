import { useEffect, useMemo, useState } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import BBoxDrawer from '../components/BBoxDrawer.jsx'
import { appApi, ApiError } from '../lib/api.js'
import { T } from '../theme.js'

const REVIEW_QUEUE_TAXONOMY_VERSION = 'fp-tk-re-v1'
const DECISIONS = {
  TKx1: { label: 'Én TK', className: 'stikkledning', count: 1, color: '#2563EB', help: 'Marker bare selve tilkoblingspunktet, ikke hele grenrøret, veggen eller skyggen.' },
  TKx2: { label: 'To TK', className: 'stikkledning', count: 2, color: '#2563EB', help: 'Marker de to selvstendige tilkoblingspunktene med én boks per sidegren.' },
  REx1: { label: 'Én RE', className: 'retningsendring', count: 1, color: '#D97706', help: 'Marker den lokaliserte overgangen i hovedløpet, ikke hele røret eller bildet.' },
  NEGATIVE: { label: 'Ingen TK/RE', className: null, count: 0, color: T.success, help: 'Bruk bare når bildet er visuelt kontrollert og sikkert ikke inneholder TK eller RE. Bildet blir et eksplisitt hardt negativt treningseksempel.' },
  EXCLUDE: { label: 'Ekskluder', className: null, count: 0, color: T.danger, help: 'Uklart eller uten stabil TK/RE-betydning. Dette blir ikke et negativt eksempel.' },
}

function downloadJson(payload, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}

function decisionAnnotations(decision, boxes) {
  const definition = DECISIONS[decision]
  if (!definition?.className) return []
  return boxes.map(bbox => ({ className: definition.className, bbox }))
}

function queueProgress(items) {
  const total = items.length
  const pending = items.filter(item => item.decision === 'PENDING').length
  const promoted = items.filter(item => item.promotedDatasetItemId).length
  return { total, pending, reviewed: total - pending, promoted }
}

function filterItems(items, filter) {
  if (filter === 'ALL') return items
  if (filter === 'REVIEWED') return items.filter(item => item.decision !== 'PENDING')
  if (filter === 'PROMOTED') return items.filter(item => item.promotedDatasetItemId)
  return items.filter(item => item.decision === filter)
}

export default function ReviewQueue() {
  const [queues, setQueues] = useState([])
  const [queueId, setQueueId] = useState('')
  const [items, setItems] = useState([])
  const [datasets, setDatasets] = useState([])
  const [datasetId, setDatasetId] = useState('')
  const [filter, setFilter] = useState('PENDING')
  const [index, setIndex] = useState(0)
  const [decision, setDecision] = useState('PENDING')
  const [boxes, setBoxes] = useState([])
  const [note, setNote] = useState('')
  const [videoLinkConfirmed, setVideoLinkConfirmed] = useState(false)
  const [drawerDecision, setDrawerDecision] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')

  const applyDraft = (item) => {
    const initialDecision = item?.decision && item.decision !== 'PENDING'
      ? item.decision
      : item?.suggestedDecision || 'PENDING'
    setDecision(initialDecision)
    setBoxes((item?.annotations || []).map(annotation => annotation.bbox))
    setNote(item?.reviewerNote || '')
    setVideoLinkConfirmed(Boolean(item?.videoLinkConfirmed))
  }

  useEffect(() => {
    let active = true
    Promise.all([appApi.listReviewQueues(), appApi.listDatasets()])
      .then(([queueResult, datasetResult]) => {
        if (!active) return
        const loadedQueues = queueResult.queues || []
        const draftDatasets = (datasetResult.datasets || []).filter(dataset => (
          dataset.status === 'draft' && dataset.taxonomyVersion === REVIEW_QUEUE_TAXONOMY_VERSION
        ))
        setQueues(loadedQueues)
        setQueueId(current => current || loadedQueues[0]?.id || '')
        setDatasets(draftDatasets)
        setDatasetId(current => current || draftDatasets[0]?.id || '')
        setLoading(loadedQueues.length > 0)
      })
      .catch(error => {
        if (!active) return
        setMessage(`✕ ${error.message}`)
        setLoading(false)
      })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!queueId) return
    let active = true
    appApi.listReviewQueueItems(queueId)
      .then(result => {
        if (!active) return
        const loadedItems = result.items || []
        setItems(loadedItems)
        setIndex(0)
        applyDraft(loadedItems.find(item => item.decision === 'PENDING') || null)
      })
      .catch(error => active && setMessage(`✕ ${error.message}`))
      .finally(() => active && setLoading(false))
    return () => { active = false }
  }, [queueId])

  const visibleItems = useMemo(() => filterItems(items, filter), [filter, items])
  const current = visibleItems[Math.min(index, Math.max(visibleItems.length - 1, 0))] || null
  const progress = queueProgress(items)

  const selectIndex = (nextIndex) => {
    const clamped = Math.min(Math.max(nextIndex, 0), Math.max(visibleItems.length - 1, 0))
    setIndex(clamped)
    applyDraft(visibleItems[clamped] || null)
    setMessage('')
  }

  const changeFilter = (nextFilter) => {
    const nextItems = filterItems(items, nextFilter)
    setFilter(nextFilter)
    setIndex(0)
    applyDraft(nextItems[0] || null)
    setMessage('')
  }

  const refreshItems = async (keepReviewId = current?.reviewId) => {
    const result = await appApi.listReviewQueueItems(queueId)
    const refreshedItems = result.items || []
    setItems(refreshedItems)
    const refreshedVisible = filterItems(refreshedItems, filter)
    const matchingIndex = keepReviewId ? refreshedVisible.findIndex(item => item.reviewId === keepReviewId) : -1
    const nextIndex = matchingIndex >= 0 ? matchingIndex : Math.min(index, Math.max(refreshedVisible.length - 1, 0))
    setIndex(nextIndex)
    applyDraft(refreshedVisible[nextIndex] || null)
  }

  const chooseDecision = (nextDecision) => {
    const selectedQueue = queues.find(queue => queue.id === queueId)
    if (!current || current.invalidatedReason || current.promotedDatasetItemId || !selectedQueue?.cutoverAt) return
    const definition = DECISIONS[nextDecision]
    if (!definition || !current.allowedDecisions.includes(nextDecision)) return
    if (nextDecision === 'EXCLUDE' || nextDecision === 'NEGATIVE') {
      setDecision(nextDecision)
      setBoxes([])
      setMessage(nextDecision === 'NEGATIVE'
        ? 'Eksplisitt negativ er valgt. Lagre bare hvis du har kontrollert at bildet ikke inneholder TK eller RE.'
        : 'Ekskludering er valgt. Bildet blir ikke brukt som negativt treningsdata.')
      return
    }
    setDrawerDecision(nextDecision)
  }

  const save = async () => {
    if (!current || decision === 'PENDING') {
      setMessage('✕ Velg TK, RE, Ingen TK/RE eller EXCLUDE før lagring.')
      return
    }
    setSaving(true)
    setMessage('')
    try {
      const result = await appApi.updateReviewQueueItem(current.id, {
        revision: current.revision,
        decision,
        annotations: decisionAnnotations(decision, boxes),
        reviewerNote: note.trim(),
        videoLinkConfirmed,
      })
      const updatedItems = items.map(item => item.id === result.item.id ? result.item : item)
      const nextVisible = filterItems(updatedItems, filter)
      const nextIndex = filter === 'PENDING'
        ? Math.min(index, Math.max(nextVisible.length - 1, 0))
        : Math.min(index + 1, Math.max(nextVisible.length - 1, 0))
      setItems(updatedItems)
      setIndex(nextIndex)
      applyDraft(nextVisible[nextIndex] || null)
      setMessage(`✓ ${current.reviewId} lagret som ${decision}.`)
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        await refreshItems()
        setMessage('✕ Posten ble endret et annet sted. Siste revisjon er lastet inn; kontroller før du lagrer igjen.')
      } else {
        setMessage(`✕ ${error.message}`)
      }
    } finally {
      setSaving(false)
    }
  }

  const promote = async () => {
    if (!current || !datasetId) return
    setSaving(true)
    setMessage('')
    try {
      const result = await appApi.promoteReviewQueueItem(current.id, datasetId)
      setItems(existing => existing.map(item => item.id === result.item.id ? result.item : item))
      applyDraft(result.item)
      setMessage(result.idempotent ? '✓ Posten var allerede promotert til dette datasettet.' : '✓ Posten er promotert til datasettutkastet.')
    } catch (error) {
      setMessage(`✕ ${error.message}`)
    } finally {
      setSaving(false)
    }
  }

  const exportQueue = async () => {
    try {
      const payload = await appApi.exportReviewQueue(queueId)
      downloadJson(payload, `vurderingsko_${payload.queue?.name || queueId}_${Date.now()}.json`)
      setMessage('✓ Servergenerert køeksport er lastet ned.')
    } catch (error) {
      setMessage(`✕ ${error.message}`)
    }
  }

  const selectedQueue = queues.find(queue => queue.id === queueId)
  const selectedDataset = datasets.find(dataset => dataset.id === datasetId)
  const queueReady = Boolean(selectedQueue?.cutoverAt)
  const currentDefinition = DECISIONS[decision]
  const unresolvedVideo = Boolean(current?.reportGroup || current?.videoLinkStatus)
    && (!['entydig', 'tvetydig'].includes(current.videoLinkStatus) || !current.videoId || !current.videoSha256)
  const canSave = queueReady && current && !current.invalidatedReason && !current.promotedDatasetItemId && decision !== 'PENDING'
    && (!unresolvedVideo || decision === 'EXCLUDE')
    && (current.videoLinkStatus !== 'tvetydig' || decision === 'EXCLUDE' || videoLinkConfirmed)
    && (currentDefinition?.count === 0 || boxes.length === currentDefinition?.count)

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <main style={{ maxWidth: 1180, margin: '0 auto', padding: '20px 16px 100px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, alignItems: 'flex-start', flexWrap: 'wrap', marginBottom: 18 }}>
          <div>
            <h1 style={{ margin: '0 0 5px', fontSize: 22, color: T.textPrimary }}>TK/RE-vurderingskø</h1>
            <p style={{ margin: 0, fontSize: 12, lineHeight: 1.5, color: T.textMuted }}>Køen er bundet til TK/RE-taksonomien. NEGATIVE krever eksplisitt visuell bekreftelse; EXCLUDE og PENDING blir aldri negative treningsbilder.</p>
          </div>
          <button onClick={exportQueue} disabled={!queueId} style={{ padding: '9px 13px', border: `1px solid ${T.border}`, borderRadius: 9, background: T.card, color: queueId ? T.textBody : T.textMuted, fontWeight: 700, cursor: queueId ? 'pointer' : 'not-allowed' }}>
            Eksporter gjeldende status
          </button>
        </div>

        <section style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 14, boxShadow: T.shadow, marginBottom: 16 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))', gap: 12 }}>
            <label style={{ fontSize: 11, fontWeight: 700, color: T.textLabel }}>
              VURDERINGSKØ
              <select value={queueId} onChange={event => { setLoading(true); setFilter('PENDING'); setIndex(0); setItems([]); applyDraft(null); setQueueId(event.target.value) }} style={{ width: '100%', marginTop: 5, padding: '10px 11px', border: `1px solid ${T.inputBorder}`, borderRadius: 8, background: T.input, color: T.textPrimary }}>
                {queues.length === 0 && <option value="">Ingen importert kø</option>}
                {queues.map(queue => <option key={queue.id} value={queue.id}>{queue.name} · {queue.pendingCount ?? 0} ventende{queue.cutoverAt ? '' : ' · import ikke aktivert'}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 11, fontWeight: 700, color: T.textLabel }}>
              DATASETTUTKAST FOR EKSPLISITT PROMOTERING
              <select value={datasetId} onChange={event => setDatasetId(event.target.value)} style={{ width: '100%', marginTop: 5, padding: '10px 11px', border: `1px solid ${T.inputBorder}`, borderRadius: 8, background: T.input, color: T.textPrimary }}>
                {datasets.length === 0 && <option value="">Ingen skrivbar datasettversjon</option>}
                {datasets.map(dataset => <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.semanticVersion}</option>)}
              </select>
            </label>
          </div>
          {selectedQueue && (
            <div style={{ marginTop: 12, display: 'grid', gridTemplateColumns: 'repeat(4,minmax(70px,1fr))', gap: 8 }}>
              {[
                ['Totalt', progress.total],
                ['Gjennomgått', progress.reviewed],
                ['Ventende', progress.pending],
                ['Promotert', progress.promoted],
              ].map(([name, value]) => (
                <div key={name} style={{ padding: '9px 10px', borderRadius: 9, background: T.input, border: `1px solid ${T.borderLight}` }}>
                  <div style={{ fontSize: 10, color: T.textMuted }}>{name}</div>
                  <div style={{ marginTop: 2, fontSize: 18, fontWeight: 800, color: T.textPrimary }}>{value}</div>
                </div>
              ))}
            </div>
          )}
          {selectedQueue && !queueReady && (
            <div style={{ marginTop: 10, padding: '10px 11px', borderRadius: 9, background: T.warningLight, border: `1px solid ${T.warningBorder}`, color: T.warning, fontSize: 11, lineHeight: 1.5 }}>
              Køen er fortsatt en importkladd. Beslutninger er låst til manifesttellinger, bildefiler og SHA-256 er verifisert gjennom cutover-porten.
            </div>
          )}
        </section>

        <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', marginBottom: 14 }}>
          {[
            ['PENDING', `Ventende (${progress.pending})`],
            ['REVIEWED', `Gjennomgått (${progress.reviewed})`],
            ['PROMOTED', `Promotert (${progress.promoted})`],
            ['ALL', `Alle (${progress.total})`],
          ].map(([value, label]) => (
            <button key={value} onClick={() => changeFilter(value)} style={{ padding: '8px 11px', border: `1px solid ${filter === value ? T.accentBorder : T.border}`, borderRadius: 8, background: filter === value ? T.accentLight : T.card, color: filter === value ? T.accent : T.textMuted, fontSize: 11, fontWeight: 700, cursor: 'pointer' }}>
              {label}
            </button>
          ))}
        </div>

        {loading && <div style={{ padding: 30, textAlign: 'center', color: T.textMuted }}>Laster vurderingskø…</div>}
        {!loading && !queueId && (
          <div style={{ padding: 28, background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, color: T.textMuted, lineHeight: 1.6 }}>
            Ingen kø er importert ennå. Claude kan generere manifest og hasher, men serverimporten må kontrolleres før CSV-en settes skrivebeskyttet.
          </div>
        )}
        {!loading && queueId && !current && (
          <div style={{ padding: 28, background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 14, color: T.success }}>
            Ingen poster i dette filteret.
          </div>
        )}

        {!loading && current && (
          <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(320px,1fr))', gap: 16, alignItems: 'start' }}>
            <div style={{ background: '#090B10', borderRadius: 14, overflow: 'hidden', border: `1px solid ${T.darkBorder}`, boxShadow: T.shadowMd }}>
              <img src={current.imageUrl} alt={`Vurderingsbilde ${current.reviewId}`} style={{ width: '100%', display: 'block', maxHeight: '72vh', objectFit: 'contain' }} />
            </div>

            <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: 16, boxShadow: T.shadow }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'start' }}>
                <div>
                  <div style={{ fontSize: 11, color: T.textMuted }}>{index + 1} av {visibleItems.length}</div>
                  <div style={{ marginTop: 2, fontSize: 17, fontWeight: 800, color: T.textPrimary }}>{current.reviewId}</div>
                </div>
                <span style={{ padding: '5px 8px', borderRadius: 7, background: current.decision === 'PENDING' ? T.warningLight : T.successLight, color: current.decision === 'PENDING' ? T.warning : T.success, fontSize: 10, fontWeight: 800 }}>
                  {current.decision}{current.decision === 'PENDING' && current.suggestedDecision ? ` · foreslått ${current.suggestedDecision}` : ''}
                </span>
              </div>

              <dl style={{ margin: '14px 0', display: 'grid', gridTemplateColumns: '92px 1fr', gap: '6px 8px', fontSize: 11 }}>
                <dt style={{ color: T.textMuted }}>Gruppe</dt><dd style={{ margin: 0, color: T.textBody, fontWeight: 650 }}>{current.inspectionGroup}</dd>
                <dt style={{ color: T.textMuted }}>Bunt</dt><dd style={{ margin: 0, color: T.textBody, overflowWrap: 'anywhere' }}>{current.observationBundle || '—'}</dd>
                <dt style={{ color: T.textMuted }}>Kilde</dt><dd style={{ margin: 0, color: T.textBody, overflowWrap: 'anywhere' }}>{current.sourceImagePath}</dd>
                <dt style={{ color: T.textMuted }}>Revisjon</dt><dd style={{ margin: 0, color: T.textBody }}>{current.revision}</dd>
              </dl>

              {current.invalidatedReason && <p role="alert" style={{ color: T.danger }}>Ugyldiggjort: {current.invalidatedReason}. Ikke treningsdata.</p>}
              {current.videoId && <p style={{ fontSize: 12, color: T.textMuted }}>Video: {current.videoId} · {current.reportGroup || '—'}</p>}
              {unresolvedVideo && <p role="alert" style={{ color: T.warning }}>Uavklart videoidentitet. Bygg køen på nytt med video-mapping. Posten kan bare ekskluderes, ikke godkjennes.</p>}
              {!unresolvedVideo && current.videoLinkStatus === 'tvetydig' && (
                <div style={{ padding: 10, marginBottom: 10, background: T.warningLight, color: T.warning, borderRadius: 8, fontSize: 12 }}>
                  <strong>Tvetydig videokobling.</strong> {current.videoLinkNotes || 'Kontroller videokilde og rørstrekk.'}
                  <label style={{ display: 'block', marginTop: 8 }}>
                    <input type="checkbox" checked={videoLinkConfirmed} disabled={Boolean(current.invalidatedReason || current.promotedDatasetItemId)} onChange={e => setVideoLinkConfirmed(e.target.checked)} /> Jeg har kontrollert at bildet tilhører rapportens rørstrekk.
                  </label>
                </div>
              )}
              <div style={{ padding: '10px 11px', borderRadius: 9, background: T.accentWarmLight, border: `1px solid ${T.accentWarmBorder}`, color: T.accentWarm, fontSize: 11, lineHeight: 1.5 }}>
                <strong>Boksregel:</strong> {current.boxRule || 'Følg standardregelen for valgt klasse.'}
              </div>

              {current.decision === 'PENDING' && current.suggestedDecision && (
                <div style={{ marginTop: 9, padding: '9px 10px', borderRadius: 8, background: T.warningLight, border: `1px solid ${T.warningBorder}`, color: T.warning, fontSize: 11, lineHeight: 1.45 }}>
                  Klassifiseringen <strong>{current.suggestedDecision}</strong> er bevart fra gjennomgangen, men er ikke fasit før du tegner de påkrevde boksene og lagrer.
                </div>
              )}

              <div style={{ marginTop: 14, fontSize: 10, fontWeight: 800, color: T.textLabel, letterSpacing: '0.08em' }}>BESLUTNING</div>
              <div style={{ marginTop: 7, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {Object.entries(DECISIONS).map(([value, definition]) => {
                  const allowed = current.allowedDecisions.includes(value)
                  const selected = decision === value
                  const enabled = allowed && queueReady && !current.promotedDatasetItemId && (!unresolvedVideo || value === 'EXCLUDE')
                  return (
                    <button key={value} onClick={() => chooseDecision(value)} disabled={!enabled} style={{ padding: '10px 8px', border: `2px solid ${selected ? definition.color : T.border}`, borderRadius: 9, background: selected ? `${definition.color}14` : T.input, color: enabled ? (selected ? definition.color : T.textBody) : T.textMuted, cursor: enabled ? 'pointer' : 'not-allowed', fontSize: 12, fontWeight: 800, opacity: enabled ? 1 : 0.45 }}>
                      {definition.label}{definition.count ? ` · ${definition.count} ${definition.count === 1 ? 'boks' : 'bokser'}` : ''}
                    </button>
                  )
                })}
              </div>

              {decision !== 'PENDING' && (
                <div style={{ marginTop: 10, padding: '9px 10px', borderRadius: 8, background: T.input, color: T.textMuted, fontSize: 11, lineHeight: 1.45 }}>
                  {currentDefinition?.help} {currentDefinition?.count > 0 && <strong>{boxes.length}/{currentDefinition?.count} bokser klare.</strong>}
                </div>
              )}

              <label style={{ display: 'block', marginTop: 13, fontSize: 10, fontWeight: 800, color: T.textLabel, letterSpacing: '0.08em' }}>
                VURDERINGSNOTAT
                <textarea value={note} onChange={event => setNote(event.target.value)} disabled={Boolean(current.promotedDatasetItemId)} rows={3} placeholder="Kort begrunnelse eller usikkerhet…" style={{ width: '100%', marginTop: 6, padding: '9px 10px', boxSizing: 'border-box', border: `1px solid ${T.inputBorder}`, borderRadius: 8, background: T.input, color: T.textPrimary, resize: 'vertical', fontFamily: T.fontSans, fontSize: 12 }} />
              </label>

              {current.promotedDatasetItemId ? (
                <div style={{ marginTop: 12, padding: 10, borderRadius: 8, background: T.successLight, border: `1px solid ${T.successBorder}`, color: T.success, fontSize: 11, fontWeight: 700 }}>
                  Promotert og låst · datasettpost {current.promotedDatasetItemId}
                </div>
              ) : (
                <button onClick={save} disabled={!canSave || saving} style={{ width: '100%', marginTop: 12, padding: 12, border: 0, borderRadius: 9, background: canSave && !saving ? 'linear-gradient(135deg,#33369B,#24265F)' : T.border, color: canSave && !saving ? '#fff' : T.textMuted, cursor: canSave && !saving ? 'pointer' : 'not-allowed', fontSize: 13, fontWeight: 800 }}>
                  {saving ? 'Lagrer…' : 'Lagre vurdering'}
                </button>
              )}

              {current.decision !== 'PENDING' && current.decision !== 'EXCLUDE' && !unresolvedVideo && !current.invalidatedReason && (current.videoLinkStatus !== 'tvetydig' || current.videoLinkConfirmed) && !current.promotedDatasetItemId && (
                <button onClick={promote} disabled={!queueReady || !selectedDataset || saving} style={{ width: '100%', marginTop: 8, padding: 10, border: `1px solid ${T.successBorder}`, borderRadius: 9, background: queueReady && selectedDataset ? T.successLight : T.input, color: queueReady && selectedDataset ? T.success : T.textMuted, cursor: queueReady && selectedDataset && !saving ? 'pointer' : 'not-allowed', fontSize: 11, fontWeight: 800 }}>
                  Promoter lagret vurdering til {selectedDataset?.semanticVersion || 'datasettutkast'}
                </button>
              )}

              {message && <div style={{ marginTop: 10, fontSize: 11, lineHeight: 1.45, color: message.startsWith('✕') ? T.danger : message.startsWith('✓') ? T.success : T.warning }}>{message}</div>}

              <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
                <button onClick={() => selectIndex(index - 1)} disabled={index === 0} style={{ flex: 1, padding: 9, border: `1px solid ${T.border}`, borderRadius: 8, background: T.input, color: index === 0 ? T.textMuted : T.textBody, cursor: index === 0 ? 'not-allowed' : 'pointer' }}>← Forrige</button>
                <button onClick={() => selectIndex(index + 1)} disabled={index >= visibleItems.length - 1} style={{ flex: 1, padding: 9, border: `1px solid ${T.border}`, borderRadius: 8, background: T.input, color: index >= visibleItems.length - 1 ? T.textMuted : T.textBody, cursor: index >= visibleItems.length - 1 ? 'not-allowed' : 'pointer' }}>Neste →</button>
              </div>
            </div>
          </section>
        )}
      </main>

      {drawerDecision && current && (
        <BBoxDrawer
          multiple
          imageSrc={current.imageUrl}
          label={`${current.reviewId} · ${DECISIONS[drawerDecision].label}`}
          instructions={DECISIONS[drawerDecision].help}
          initialBoxes={decision === drawerDecision ? boxes : []}
          maxBoxes={DECISIONS[drawerDecision].count}
          requiredBoxes={DECISIONS[drawerDecision].count}
          boxColor={DECISIONS[drawerDecision].color}
          onCancel={() => setDrawerDecision('')}
          onSave={nextBoxes => {
            setDecision(drawerDecision)
            setBoxes(nextBoxes)
            setDrawerDecision('')
            setMessage('Boksene er klare lokalt. Trykk «Lagre vurdering» for å skrive dem til serveren.')
          }}
        />
      )}

      <BottomNav />
    </div>
  )
}
