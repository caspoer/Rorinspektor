import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import SketchEditor from '../components/sketch/SketchEditor.jsx'
import { appApi } from '../lib/api.js'
import { getJob } from '../lib/storage.js'
import { buildSketchFromJob, mergeAutoDraft } from '../lib/sketch/autoLayout.js'
import { fetchServerSketch, loadSketch, newestSketch, pushServerSketch, saveSketch, serverSketchSupported } from '../lib/sketch/sketchStore.js'
import { T } from '../theme.js'

const SAVE_DELAY_MS = 600

function clock() {
  return new Date().toLocaleTimeString('nb-NO', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function initialState(jobId) {
  const job = getJob(jobId)
  if (!job) return { job: null }
  const stored = loadSketch(jobId)
  const draft = buildSketchFromJob(job)
  if (stored.sketch) return { job, sketch: stored.sketch, warnings: draft.warnings, loadError: null, storedLocally: true }
  // Ødelagt lagret skisse: vis feilen og start fra utkast, men ikke overskriv før operatøren endrer noe.
  return { job, sketch: draft.sketch, warnings: draft.warnings, loadError: stored.error, storedLocally: false }
}

export default function Sketch() {
  const { jobId } = useParams()
  const [state] = useState(() => initialState(jobId))
  const [editor, setEditor] = useState(() => ({ key: 0, sketch: state.sketch }))
  const [warnings, setWarnings] = useState(state.warnings || [])
  const [saveStatus, setSaveStatus] = useState(state.storedLocally ? 'Lagret på denne enheten.' : 'Utkast laget fra registrerte data. Ikke lagret ennå.')
  const pending = useRef(null)
  const timer = useRef(null)
  const edited = useRef(false)

  const pushToServer = useCallback(sketch => {
    if (!serverSketchSupported(appApi)) {
      setSaveStatus(`Lagret på denne enheten ${clock()}.`)
      return
    }
    pushServerSketch(sketch, appApi)
      .then(() => setSaveStatus(`Lagret og synkronisert ${clock()}.`))
      .catch(error => setSaveStatus(error?.status === 401 || error?.status === 403
        ? `Lagret på enheten ${clock()}. Ikke synkronisert: ${error.message}`
        : `Lagret på enheten ${clock()}. Synkroniseres når det er nett.`))
  }, [])

  const flush = useCallback(() => {
    clearTimeout(timer.current)
    timer.current = null
    if (!pending.current) return
    const sketch = pending.current
    pending.current = null
    try {
      saveSketch(sketch)
      setSaveStatus(serverSketchSupported(appApi) ? `Lagret på enheten ${clock()}. Synkroniserer…` : `Lagret på denne enheten ${clock()}.`)
      pushToServer(sketch)
    } catch (error) {
      setSaveStatus(error.message)
    }
  }, [pushToServer])

  const handleChange = useCallback(sketch => {
    edited.current = true
    pending.current = sketch
    setSaveStatus('Lagrer…')
    clearTimeout(timer.current)
    timer.current = setTimeout(flush, SAVE_DELAY_MS)
  }, [flush])

  // Hent serverens versjon én gang. Nyeste vinner så lenge operatøren ikke har begynt å tegne.
  useEffect(() => {
    if (!state.job || !serverSketchSupported(appApi)) return undefined
    let active = true
    fetchServerSketch(jobId, appApi)
      .then(remote => {
        if (!active || edited.current) return
        const local = state.storedLocally ? state.sketch : null
        const newest = newestSketch(local, remote)
        if (remote && newest === remote) {
          saveSketch(remote)
          setEditor(current => ({ key: current.key + 1, sketch: remote }))
          setSaveStatus(`Hentet nyeste versjon fra server ${clock()}.`)
        } else if (local) {
          pushToServer(local)
        }
      })
      .catch(() => { if (active) setSaveStatus(current => `${current} Ingen kontakt med server.`) })
    return () => { active = false }
  }, [jobId, state, pushToServer])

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
      <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', gap: 8, padding: 'clamp(6px, 2vw, 12px)', maxWidth: 1400, width: '100%', margin: '0 auto', boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', justifyContent: 'space-between', gap: '2px 8px' }}>
          <h1 style={{ margin: 0, fontSize: 'clamp(15px, 4vw, 18px)', color: T.textPrimary }}>{title}</h1>
          <span style={{ fontSize: 12, color: T.textMuted }} aria-live="polite">{saveStatus}</span>
        </div>
        {state.loadError && (
          <div role="alert" style={{ padding: 10, borderRadius: 8, background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, color: T.danger, fontSize: 14 }}>
            {state.loadError} Viser nytt utkast. Den lagrede skissen overskrives først når du endrer noe.
          </div>
        )}
        {warnings.length > 0 && (
          <details style={{ padding: '6px 10px', borderRadius: 8, background: T.warningLight, border: `1px solid ${T.warningBorder}`, color: T.warning, fontSize: 14 }}>
            <summary style={{ cursor: 'pointer', minHeight: 32, lineHeight: '32px' }}>{warnings.length} merknad{warnings.length === 1 ? '' : 'er'} fra autoutkastet</summary>
            <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>
              {warnings.map(warning => <li key={warning}>{warning}</li>)}
            </ul>
          </details>
        )}
        <div style={{ flex: 1, minHeight: 0 }}>
          <SketchEditor key={editor.key} initialSketch={editor.sketch} onChange={handleChange} onBuildDraft={buildDraft} exportTitle={title} />
        </div>
      </div>
    </div>
  )
}
