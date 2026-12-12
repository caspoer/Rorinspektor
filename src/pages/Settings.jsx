import { useState, useRef } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getSettings, saveSettings, exportAllData, importAllData, getStorageUsageKb } from '../lib/storage.js'
import { T } from '../theme.js'

function maskApiKey(key) {
  if (!key || key.length < 12) return key
  return `...${key.slice(-4)}`
}

const inputStyle = {
  width: '100%', padding: '12px 14px', boxSizing: 'border-box',
  background: T.input, border: `1.5px solid ${T.inputBorder}`,
  borderRadius: 8, color: T.textPrimary, fontSize: 14,
  fontFamily: T.fontSans, outline: 'none', marginBottom: 12,
}

const selectStyle = { ...inputStyle, cursor: 'pointer' }

export default function Settings() {
  const [settings, setSettings] = useState(() => getSettings())
  const [saved, setSaved] = useState({})
  const [backupMsg, setBackupMsg] = useState('')
  const [backupBusy, setBackupBusy] = useState(false)
  const [modelMsg, setModelMsg] = useState('')
  const importRef = useRef()
  const modelRef = useRef()

  const update = (key, value) => setSettings(prev => ({ ...prev, [key]: value }))

  const saveSection = (keys) => {
    saveSettings({ ...getSettings(), ...Object.fromEntries(keys.map(k => [k, settings[k]])) })
    setSaved(prev => ({ ...prev, [keys[0]]: true }))
    setTimeout(() => setSaved(prev => ({ ...prev, [keys[0]]: false })), 1500)
  }

  const sectionHead = (label) => (
    <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 14 }}>{label}</div>
  )

  const saveBtn = (sectionKey, onSave) => (
    <button onClick={onSave}
      style={{
        padding: '12px 24px', border: 'none', borderRadius: 8, cursor: 'pointer', fontFamily: T.fontSans,
        fontSize: 13, fontWeight: 700,
        background: saved[sectionKey] ? T.success : 'linear-gradient(135deg,#1D4ED8,#2563EB)',
        color: '#fff',
      }}>
      {saved[sectionKey] ? '✓ Lagret' : 'Lagre'}
    </button>
  )

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header />
      <div style={{ maxWidth: 560, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 24 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Innstillinger</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>Lagres lokalt på enheten</p>
        </div>

        {/* AI Provider */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('AI-LEVERANDØR')}
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>VELG AI-MOTOR</label>
          <select
            value={settings.aiProvider || 'claude'}
            onChange={e => update('aiProvider', e.target.value)}
            style={selectStyle}
          >
            <option value="claude">Claude (Anthropic) — claude-sonnet-4-6</option>
            <option value="gemini">Gemini (Google) — gemini-2.0-flash</option>
            <option value="yolo">YOLOv8 (egen server)</option>
          </select>
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: (settings.aiProvider === 'yolo') ? 10 : 14 }}>
            {settings.aiProvider === 'yolo'
              ? 'Bruker din egen YOLOv8-server for rask lokal analyse.'
              : 'Begge cloud-modeller støtter bildeanalyse. Gemini 2.0 Flash er rask og gratis å starte med.'}
          </div>
          {settings.aiProvider === 'yolo' && (
            <>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>YOLO SERVER URL</label>
              <input
                type="url"
                value={settings.yoloServerUrl || ''}
                onChange={e => update('yoloServerUrl', e.target.value)}
                placeholder="https://din-server.onrender.com"
                style={inputStyle}
              />
              <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
                Se server/README.md for oppsett med Docker eller Render.com
              </div>
            </>
          )}
          {saveBtn('aiProvider', () => saveSection(['aiProvider', 'yoloServerUrl']))}
        </div>

        {/* API Keys */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('API-NØKLER')}
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>ANTHROPIC API-NØKKEL (CLAUDE)</label>
          <input
            type="password"
            value={settings.apiKey || ''}
            onChange={e => update('apiKey', e.target.value)}
            placeholder={settings.apiKey ? maskApiKey(settings.apiKey) : 'sk-ant-...'}
            style={inputStyle}
          />
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            console.anthropic.com
          </div>
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>GOOGLE GEMINI API-NØKKEL</label>
          <input
            type="password"
            value={settings.geminiApiKey || ''}
            onChange={e => update('geminiApiKey', e.target.value)}
            placeholder={settings.geminiApiKey ? maskApiKey(settings.geminiApiKey) : 'AIza...'}
            style={inputStyle}
          />
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            aistudio.google.com — gratis API-nøkkel, ingen betalingskort nødvendig
          </div>
          {saveBtn('apiKey', () => saveSection(['apiKey', 'geminiApiKey']))}
        </div>

        {/* Firm info + logo */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('FIRMAINFORMASJON')}
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>Vises i rapport-hode og forhåndsutfyller skjemaer</div>

          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>FIRMALOGO</label>
          {settings.firmaLogo ? (
            <div style={{ marginBottom: 12 }}>
              <img src={settings.firmaLogo} style={{ maxHeight: 60, maxWidth: 180, objectFit: 'contain', marginBottom: 8, display: 'block' }} alt="logo" />
              <button onClick={() => { update('firmaLogo', ''); saveSettings({ ...getSettings(), firmaLogo: '' }) }}
                style={{ fontSize: 12, padding: '4px 12px', background: T.dangerLight, color: T.danger, border: 'none', borderRadius: 4, cursor: 'pointer' }}>
                Fjern logo
              </button>
            </div>
          ) : (
            <div style={{ marginBottom: 12 }}>
              <input type="file" accept="image/*" style={{ fontSize: 13 }}
                onChange={e => {
                  const file = e.target.files[0]
                  if (!file) return
                  const reader = new FileReader()
                  reader.onload = (ev) => update('firmaLogo', ev.target.result)
                  reader.readAsDataURL(file)
                }} />
            </div>
          )}

          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>FIRMANAVN</label>
          <input type="text" value={settings.firmaNavn || ''} onChange={e => update('firmaNavn', e.target.value)} placeholder="Rørentreprenør AS" style={inputStyle} />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>FIRMA (UTFØRER)</label>
          <input type="text" value={settings.firma || ''} onChange={e => update('firma', e.target.value)} placeholder="Rørentreprenør AS" style={inputStyle} />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>OPERATØR</label>
          <input type="text" value={settings.operatør || ''} onChange={e => update('operatør', e.target.value)} placeholder="Navn Navnesen" style={inputStyle} />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>TELEFON</label>
          <input type="tel" value={settings.firmaTelefon || ''} onChange={e => update('firmaTelefon', e.target.value)} placeholder="901 62 400" style={inputStyle} />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>EPOST</label>
          <input type="email" value={settings.firmaEpost || ''} onChange={e => update('firmaEpost', e.target.value)} placeholder="post@firma.no" style={inputStyle} />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>NETTSTED</label>
          <input type="text" value={settings.firmaWebsite || ''} onChange={e => update('firmaWebsite', e.target.value)} placeholder="https://firma.no" style={inputStyle} />
          {saveBtn('firma', () => saveSection(['firmaLogo','firmaNavn','firma','operatør','firmaTelefon','firmaEpost','firmaWebsite']))}
        </div>

        {/* Analysis settings */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('ANALYSE-INNSTILLINGER')}
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>FRAME-INTERVALL</label>
          <select
            value={settings.frameInterval || '3'}
            onChange={e => update('frameInterval', e.target.value)}
            style={selectStyle}
          >
            <option value="2">2 sekunder</option>
            <option value="3">3 sekunder (standard)</option>
            <option value="5">5 sekunder</option>
            <option value="10">10 sekunder</option>
          </select>
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            Lavere intervall = flere frames = mer detaljert analyse, men tregere og dyrere
          </div>
          {saveBtn('frameInterval', () => saveSection(['frameInterval']))}
        </div>

        {/* Backup / Restore */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('SIKKERHETSKOPIERING')}
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            Oppdrag, datasett og bilder lagres lokalt i nettleseren. Backup inkluderer
            refererte rapportbilder, men ikke API-nøkler, videofiler eller pågående,
            uferdige vurderingskøer.
            Lokallagring bruker nå <strong>{getStorageUsageKb()} KB</strong>.
            Eksporter jevnlig for å unngå tap ved sletting av nettleserdata.
            Import erstatter oppdrag, datasett og innstillinger som finnes i filen.
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
            <button
              onClick={async () => {
                setBackupBusy(true)
                try { await exportAllData(); setBackupMsg('✓ Backup lastet ned') }
                catch (error) { setBackupMsg(`✕ Kunne ikke eksportere: ${error.message}`) }
                finally { setBackupBusy(false) }
              }}
              disabled={backupBusy}
              style={{ padding: '12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 8, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ Eksporter backup
            </button>
            <button
              onClick={() => importRef.current?.click()}
              disabled={backupBusy}
              style={{ padding: '12px', border: `1.5px solid ${T.successBorder}`, borderRadius: 8, background: T.successLight, color: T.success, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↑ Importer backup
            </button>
          </div>
          <input ref={importRef} type="file" accept=".json" style={{ display: 'none' }}
            onChange={e => {
              const file = e.target.files[0]
              if (!file) return
              setBackupBusy(true)
              const reader = new FileReader()
              reader.onload = async ev => {
                try {
                  const result = await importAllData(ev.target.result)
                  setSettings(getSettings())
                  setBackupMsg(`✓ Importert: ${result.jobs} oppdrag, ${result.dataset} datasett-oppføringer, ${result.images} bilder`)
                  setTimeout(() => setBackupMsg(''), 4000)
                } catch (error) {
                  setBackupMsg(`✕ Import feilet: ${error.message}`)
                } finally { setBackupBusy(false) }
              }
              reader.onerror = () => { setBackupMsg('✕ Kunne ikke lese backupfilen'); setBackupBusy(false) }
              reader.readAsText(file)
              e.target.value = ''
            }} />
          {backupMsg && (
            <div style={{ fontSize: 12, color: backupMsg.startsWith('✓') ? T.success : T.danger, fontWeight: 600 }}>{backupMsg}</div>
          )}
        </div>

        {/* YOLO Model persistence */}
        {settings.yoloServerUrl && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
            {sectionHead('YOLO-MODELL (SIKKERHETSKOPI)')}
            <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
              Serveren mister den trente modellen ved omstart (Render.com freeplan).
              Last ned <code>best.pt</code> etter trening og last den opp igjen ved behov.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 10 }}>
              <button
                onClick={async () => {
                  try {
                    const url = (settings.yoloServerUrl || '').replace(/\/$/, '')
                    const res = await fetch(`${url}/model`)
                    if (!res.ok) { setModelMsg('✕ Ingen trent modell på serveren ennå'); setTimeout(() => setModelMsg(''), 3000); return }
                    const blob = await res.blob()
                    const a = document.createElement('a')
                    a.href = URL.createObjectURL(blob)
                    a.download = 'best.pt'
                    a.click()
                    URL.revokeObjectURL(a.href)
                    setModelMsg('✓ best.pt lastet ned')
                    setTimeout(() => setModelMsg(''), 3000)
                  } catch { setModelMsg('✕ Kunne ikke koble til server'); setTimeout(() => setModelMsg(''), 3000) }
                }}
                style={{ padding: '12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 8, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                ↓ Last ned best.pt
              </button>
              <button
                onClick={() => modelRef.current?.click()}
                style={{ padding: '12px', border: '1.5px solid #DDD6FE', borderRadius: 8, background: '#F5F3FF', color: '#7C3AED', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                ↑ Last opp best.pt
              </button>
            </div>
            <input ref={modelRef} type="file" accept=".pt" style={{ display: 'none' }}
              onChange={async e => {
                const file = e.target.files[0]
                if (!file) return
                try {
                  const url = (settings.yoloServerUrl || '').replace(/\/$/, '')
                  const form = new FormData()
                  form.append('file', file)
                  const res = await fetch(`${url}/model`, { method: 'POST', body: form })
                  const data = await res.json()
                  if (data.error) { setModelMsg(`✕ ${data.error}`); return }
                  setModelMsg(`✓ Modell lastet opp (${data.size_mb} MB) — server bruker ny modell`)
                  setTimeout(() => setModelMsg(''), 4000)
                } catch { setModelMsg('✕ Opplasting feilet') }
                e.target.value = ''
              }} />
            {modelMsg && (
              <div style={{ fontSize: 12, color: modelMsg.startsWith('✓') ? T.success : T.danger, fontWeight: 600 }}>{modelMsg}</div>
            )}
          </div>
        )}

        {/* About */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', boxShadow: T.shadow }}>
          {sectionHead('OM APPEN')}
          {[
            ['Versjon', '1.0.0', T.textPrimary],
            ['Standard', 'RIN T25:2012 · EN 13508-2', T.accent],
            ['AI-motor', settings.aiProvider === 'gemini' ? 'Gemini (Google)' : settings.aiProvider === 'yolo' ? 'YOLOv8 (server)' : 'Claude (Anthropic)', '#7C3AED'],
            ['Bygget med', 'React + Capacitor', T.textMuted],
          ].map(([label, value, color], i, arr) => (
            <div key={label} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: i < arr.length - 1 ? `1px solid ${T.borderLight}` : 'none' }}>
              <span style={{ fontSize: 13, color: T.textMuted }}>{label}</span>
              <span style={{ fontSize: 13, fontWeight: 700, color }}>{value}</span>
            </div>
          ))}
        </div>
      </div>
      <BottomNav />
    </div>
  )
}
