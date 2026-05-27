import { useState } from 'react'
import { getSettings, saveSettings } from '../lib/storage.js'

export default function Settings({ onClose }) {
  const [apiKey, setApiKey] = useState(() => getSettings().apiKey || '')
  const [saved, setSaved] = useState(false)

  const save = () => {
    saveSettings({ ...getSettings(), apiKey: apiKey.trim() })
    setSaved(true)
    setTimeout(() => { setSaved(false); onClose() }, 800)
  }

  return (
    <div style={{
      position: 'fixed', inset: 0, background: '#00000080', zIndex: 200,
      display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
    }} onClick={onClose}>
      <div
        style={{ background: '#0D1220', border: '1px solid #1E2A3A', borderRadius: 14, padding: '24px', width: '100%', maxWidth: 460 }}
        onClick={e => e.stopPropagation()}
      >
        <div style={{ fontSize: 15, fontWeight: 700, color: '#F1F5F9', marginBottom: 4 }}>Innstillinger</div>
        <div style={{ fontSize: 10, color: '#475569', marginBottom: 20 }}>Lagres lokalt på enheten</div>

        <div style={{ marginBottom: 20 }}>
          <label style={{ fontSize: 10, color: '#64748B', letterSpacing: '0.1em', display: 'block', marginBottom: 6 }}>
            ANTHROPIC API-NØKKEL
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={e => setApiKey(e.target.value)}
            placeholder="sk-ant-..."
            autoFocus
            style={{
              width: '100%', padding: '12px 14px', boxSizing: 'border-box',
              background: '#111827', border: '1px solid #1E2A3A', borderRadius: 8,
              color: '#F1F5F9', fontSize: 13, fontFamily: "'IBM Plex Mono','Courier New',monospace",
              outline: 'none',
            }}
          />
          <div style={{ fontSize: 10, color: '#334155', marginTop: 6 }}>
            Hent nøkkel på console.anthropic.com
          </div>
        </div>

        <div style={{ display: 'flex', gap: 10 }}>
          <button
            onClick={onClose}
            style={{ flex: 1, padding: '14px', border: '1px solid #1E2A3A', borderRadius: 10, background: 'transparent', color: '#64748B', fontFamily: 'inherit', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}
          >
            Avbryt
          </button>
          <button
            onClick={save}
            style={{ flex: 2, padding: '14px', border: 'none', borderRadius: 10, background: saved ? '#065F46' : 'linear-gradient(135deg,#1D4ED8,#3B82F6)', color: '#fff', fontFamily: 'inherit', fontSize: 13, fontWeight: 700, cursor: 'pointer', transition: 'background 0.3s' }}
          >
            {saved ? '✓ Lagret' : 'Lagre'}
          </button>
        </div>
      </div>
    </div>
  )
}
