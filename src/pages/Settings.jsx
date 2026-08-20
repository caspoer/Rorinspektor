import { useState } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { useAuth } from '../lib/auth-context.js'
import { getSettings, saveSettings } from '../lib/storage.js'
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
  const { user, logout } = useAuth()
  const [settings, setSettings] = useState(() => getSettings())
  const [saved, setSaved] = useState({})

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

        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('BRUKER OG TILGANG')}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ color: T.textPrimary, fontSize: 14, fontWeight: 700 }}>{user?.fullName}</div>
              <div style={{ color: T.textMuted, fontSize: 12.5, marginTop: 3 }}>{user?.email} · {user?.role}</div>
            </div>
            <button onClick={logout} style={{ flexShrink: 0, padding: '9px 14px', borderRadius: 7, background: T.dangerLight, border: `1px solid ${T.dangerBorder}`, color: T.danger, fontSize: 12.5, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              Logg ut
            </button>
          </div>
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
            <option value="claude">Claude (Anthropic) — claude-sonnet-4-5</option>
            <option value="gemini">Gemini (Google) — gemini-2.0-flash</option>
            <option value="yolo">YOLOv8 (egen server)</option>
            <option value="vlm">Lokal VLM (finjustert Qwen2.5-VL)</option>
          </select>
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: (settings.aiProvider === 'yolo' || settings.aiProvider === 'vlm') ? 10 : 14 }}>
            {settings.aiProvider === 'yolo'
              ? 'Bruker din egen YOLOv8-server for rask lokal analyse.'
              : settings.aiProvider === 'vlm'
              ? 'Bruker din egen finjusterte modell — kjenner igjen avvik og skriver rapporttekst, alt lokalt.'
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
          {settings.aiProvider === 'vlm' && (
            <>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>VLM SERVER URL</label>
              <input
                type="url"
                value={settings.vlmServerUrl || ''}
                onChange={e => update('vlmServerUrl', e.target.value)}
                placeholder="http://localhost:8001"
                style={inputStyle}
              />
              <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
                Kjør vlm_server/main.py lokalt (samme maskin som trente modellen).
              </div>
            </>
          )}
          {saveBtn('aiProvider', () => saveSection(['aiProvider', 'yoloServerUrl', 'vlmServerUrl']))}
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

        {/* About */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', boxShadow: T.shadow }}>
          {sectionHead('OM APPEN')}
          {[
            ['Versjon', '1.0.0', T.textPrimary],
            ['Standard', 'RIN T25:2012 · EN 13508-2', T.accent],
            ['AI-motor', settings.aiProvider === 'gemini' ? 'Gemini (Google)' : settings.aiProvider === 'yolo' ? 'YOLOv8 (server)' : settings.aiProvider === 'vlm' ? 'Lokal VLM (Qwen2.5-VL)' : 'Claude (Anthropic)', '#7C3AED'],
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
