import { useState } from 'react'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import { getSettings, saveSettings } from '../lib/storage.js'
import { T } from '../theme.js'

function maskApiKey(key) {
  if (!key || key.length < 12) return key
  return `sk-ant-...${key.slice(-4)}`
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

        {/* API Key */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('API-NØKKEL')}
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>ANTHROPIC API-NØKKEL</label>
          <input
            type="password"
            value={settings.apiKey || ''}
            onChange={e => update('apiKey', e.target.value)}
            placeholder={settings.apiKey ? maskApiKey(settings.apiKey) : 'sk-ant-...'}
            style={inputStyle}
          />
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            Hent nøkkel på console.anthropic.com · Lagres kun lokalt på din enhet
          </div>
          {saveBtn('apiKey', () => saveSection(['apiKey']))}
        </div>

        {/* Default job info */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '18px', marginBottom: 16, boxShadow: T.shadow }}>
          {sectionHead('STANDARD JOBBINFO')}
          <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>
            Forhåndsutfyller feltene i Ny Jobb-skjemaet
          </div>
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>FIRMA (UTFØRER)</label>
          <input
            type="text"
            value={settings.firma || ''}
            onChange={e => update('firma', e.target.value)}
            placeholder="Rørentreprenør AS"
            style={inputStyle}
          />
          <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>OPERATØR</label>
          <input
            type="text"
            value={settings.operatør || ''}
            onChange={e => update('operatør', e.target.value)}
            placeholder="Navn Navnesen"
            style={inputStyle}
          />
          {saveBtn('firma', () => saveSection(['firma', 'operatør']))}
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
            ['AI-motor', 'Claude (Anthropic)', '#7C3AED'],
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
