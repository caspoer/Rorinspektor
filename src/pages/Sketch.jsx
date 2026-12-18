import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import SketchEditor from '../components/sketch/SketchEditor.jsx'
import { getJob } from '../lib/storage.js'
import { buildSketchFromJob, mergeAutoDraft } from '../lib/sketch/autoLayout.js'
import { loadSketch, saveSketch } from '../lib/sketch/sketchStore.js'
import { T } from '../theme.js'

const SAVE_DELAY_MS = 600

function initialState(jobId) {
  const job = getJob(jobId)
  if (!job) return { job: null }
  const stored = loadSketch(jobId)
  const draft = buildSketchFromJob(job)
  if (stored.sketch) return { job, sketch: stored.sketch, warnings: draft.warnings, loadError: null, fromDraft: false }
  // Ødelagt lagret skisse: vis feilen og start fra utkast, men ikke overskriv før operatøren endrer noe.
  return { job, sketch: draft.sketch, warnings: draft.warnings, loadError: stored.error, fromDraft: true }
}

export default function Sketch() {
  const { jobId } = useParams()
  const [state] = useState(() => initialState(jobId))
  const [warnings, setWarnings] = useState(state.warnings || [])
  const [saveStatus, setSaveStatus] = useState(state.fromDraft ? 'Utkast laget fra registrerte data. Ikke lagret ennå.' : 'Lagret på denne enheten.')
  const pending = useRef(null)
  const timer = useRef(null)

  const flush = useCallback(() => {
    clearTimeout(timer.current)
    timer.current = null
    if (!pending.current) return
    const sketch = pending.current
    pending.current = null
    try {
      saveSketch(sketch)
      setSaveStatus(`Lagret på denne enheten ${new Date().toLocaleTimeString('nb-NO', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}.`)
    } catch (error) {
      setSaveStatus(error.message)
    }
  }, [])

  const handleChange = useCallback(sketch => {
    pending.current = sketch
    setSaveStatus('Lagrer…')
    clearTimeout(timer.current)
    timer.current = setTimeout(flush, SAVE_DELAY_MS)
  }, [flush])

  // Lagre det som gjenstår når siden forlates eller appen legges i bakgrunnen.
  useEffect(() => {
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', flush)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', flush)
      flush()
    }
  }, [flush])

  const buildDraft = useCallback(current => {
    const job = getJob(jobId) || state.job
    const draft = buildSketchFromJob(job)
    setWarnings(draft.warnings)
    return mergeAutoDraft(current, draft.sketch)
  }, [jobId, state.job])

  if (!state.job) {
    return (
      <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
        <Header back />
        <div style={{ padding: 40, color: T.danger }}>Fant ikke oppdraget.</div>
      </div>
    )
  }

  const job = state.job
  const title = ['Skisse', job.oppdragNr, job.addr].filter(Boolean).join(' – ')

  return (
    <div style={{ height: '100dvh', display: 'flex', flexDirection: 'column', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', gap: 8, padding: 12, maxWidth: 1400, width: '100%', margin: '0 auto', boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', justifyContent: 'space-between', gap: 8 }}>
          <h1 style={{ margin: 0, fontSize: 18, color: T.textPrimary }}>{title}</h1>
          <span style={{ fontSize: 13, color: T.textMuted }} aria-live="polite">{saveStatus}</span>
        </div>
        {state.loadError && (
          <div role="alert" style={{ padding: 10, borderRadius: 8, background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, color: T.danger, fontSize: 14 }}>
            {state.loadError} Viser nytt utkast. Den lagrede skissen overskrives først når du endrer noe.
          </div>
        )}
        {warnings.length > 0 && (
          <details style={{ padding: 10, borderRadius: 8, background: T.warningLight, border: `1px solid ${T.warningBorder}`, color: T.warning, fontSize: 14 }}>
            <summary style={{ cursor: 'pointer', minHeight: 32 }}>{warnings.length} merknad{warnings.length === 1 ? '' : 'er'} fra autoutkastet</summary>
            <ul style={{ margin: '8px 0 0', paddingLeft: 20 }}>
              {warnings.map(warning => <li key={warning}>{warning}</li>)}
            </ul>
          </details>
        )}
        <div style={{ flex: 1, minHeight: 0 }}>
          <SketchEditor initialSketch={state.sketch} onChange={handleChange} onBuildDraft={buildDraft} exportTitle={title} />
        </div>
      </div>
    </div>
  )
}
