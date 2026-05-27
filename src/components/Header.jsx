import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import Settings from './Settings.jsx'

const S = {
  wrap: {
    borderBottom: '1px solid #1E2A3A',
    padding: '14px 20px',
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
    background: '#0D1220',
    position: 'sticky', top: 0, zIndex: 100,
  },
  logo: {
    width: 32, height: 32, borderRadius: 8,
    background: 'linear-gradient(135deg, #0EA5E9, #3B82F6)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 16,
    flexShrink: 0,
  },
  title: { fontSize: 13, fontWeight: 700, letterSpacing: '0.15em', color: '#F1F5F9' },
  sub: { fontSize: 9, color: '#475569', letterSpacing: '0.1em', marginTop: 1 },
  btn: {
    padding: '7px 14px', border: '1px solid', borderRadius: 6,
    background: 'transparent', fontFamily: 'inherit',
    fontSize: 10, fontWeight: 700, letterSpacing: '0.08em', cursor: 'pointer',
  },
}

export default function Header({ back }) {
  const navigate = useNavigate()
  const location = useLocation()
  const [showSettings, setShowSettings] = useState(false)

  return (
    <>
    {showSettings && <Settings onClose={() => setShowSettings(false)} />}
    <div style={S.wrap}>
      <button
        onClick={() => navigate('/')}
        style={{ display: 'flex', alignItems: 'center', gap: 10, background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}
      >
        <div style={S.logo}>⬡</div>
        <div>
          <div style={S.title}>RØRINSPEKTØR</div>
          <div style={S.sub}>AI-ASSISTERT · RIN T25:2012</div>
        </div>
      </button>

      <div style={{ display: 'flex', gap: 8 }}>
        {back && (
          <button onClick={() => navigate(-1)} style={{ ...S.btn, borderColor: '#1E2A3A', color: '#64748B' }}>
            ← Tilbake
          </button>
        )}
        {location.pathname !== '/dataset' && (
          <button
            onClick={() => navigate('/dataset')}
            style={{ ...S.btn, borderColor: '#3B1F6A', color: '#8B5CF6' }}
          >
            🧠 DATASETT
          </button>
        )}
        {location.pathname !== '/' && (
          <button
            onClick={() => navigate('/')}
            style={{ ...S.btn, borderColor: '#1E3A5F', color: '#60A5FA' }}
          >
            🏠 HJEM
          </button>
        )}
        <button
          onClick={() => setShowSettings(true)}
          style={{ ...S.btn, borderColor: '#1E2A3A', color: '#475569', fontSize: 14 }}
          title="Innstillinger"
        >
          ⚙
        </button>
      </div>
    </div>
    </>
  )
}
