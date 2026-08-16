import { useNavigate, useLocation } from 'react-router-dom'
import Icon from './Icon.jsx'
import { T } from '../theme.js'

const tabs = [
  { path: '/', icon: 'home', label: 'HJEM' },
  { path: '/new', icon: 'plus', label: 'NY JOBB' },
  { path: '/dataset', icon: 'dataset', label: 'DATASETT' },
  { path: '/settings', icon: 'settings', label: 'INNSTILLINGER' },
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
      background: T.dark, borderTop: `1px solid ${T.darkBorder}`,
      display: 'flex', height: 64,
      fontFamily: T.font,
    }}>
      {tabs.map(tab => {
        const active = isActive(tab, location.pathname)
        return (
          <button
            key={tab.path}
            onClick={() => navigate(tab.path)}
            style={{
              flex: 1, display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 4,
              background: 'none', border: 'none', cursor: 'pointer',
              padding: '6px 4px', position: 'relative',
              color: active ? '#8386E0' : T.darkMuted,
              transition: 'color 0.15s',
            }}
          >
            {active && (
              <div style={{
                position: 'absolute', top: 0, left: '50%', transform: 'translateX(-50%)',
                width: 20, height: 2.5, borderRadius: '0 0 3px 3px',
                background: '#8386E0',
              }} />
            )}
            <Icon name={tab.icon} size={19} strokeWidth={active ? 2 : 1.6} />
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
