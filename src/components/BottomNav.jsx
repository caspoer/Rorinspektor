import { useNavigate, useLocation } from 'react-router-dom'

const tabs = [
  { path: '/', icon: '🏠', label: 'HJEM' },
  { path: '/new', icon: '➕', label: 'NY JOBB' },
  { path: '/dataset', icon: '🧠', label: 'DATASETT' },
  { path: '/settings', icon: '⚙', label: 'INNSTILLINGER' },
]

function isActive(tab, pathname) {
  if (tab.path === '/') return pathname === '/'
  if (tab.path === '/new') return pathname === '/new' || pathname.startsWith('/analyze/') || pathname.startsWith('/review/') || pathname.startsWith('/report/')
  return pathname === tab.path || pathname.startsWith(tab.path + '/')
}

export default function BottomNav() {
  const navigate = useNavigate()
  const location = useLocation()

  return (
    <div style={{
      position: 'fixed', bottom: 0, left: 0, right: 0, zIndex: 100,
      background: '#0D1220', borderTop: '1px solid #1E2A3A',
      display: 'flex', height: 64,
      fontFamily: "'IBM Plex Mono','Courier New',monospace",
    }}>
      {tabs.map(tab => {
        const active = isActive(tab, location.pathname)
        return (
          <button
            key={tab.path}
            onClick={() => navigate(tab.path)}
            style={{
              flex: 1, display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 3,
              background: 'none', border: 'none', cursor: 'pointer',
              padding: '6px 4px', position: 'relative',
              color: active ? '#3B82F6' : '#475569',
              transition: 'color 0.15s',
            }}
          >
            {active && (
              <div style={{
                position: 'absolute', top: 0, left: '50%', transform: 'translateX(-50%)',
                width: 20, height: 3, borderRadius: '0 0 3px 3px',
                background: '#3B82F6',
              }} />
            )}
            <span style={{ fontSize: 20, lineHeight: 1 }}>{tab.icon}</span>
            <span style={{
              fontSize: 9, fontWeight: 700, letterSpacing: '0.08em',
              lineHeight: 1,
            }}>
              {tab.label}
            </span>
          </button>
        )
      })}
    </div>
  )
}
