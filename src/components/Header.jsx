import { useNavigate } from 'react-router-dom'
import { T } from '../theme.js'

const S = {
  wrap: {
    borderBottom: `1px solid ${T.darkBorder}`,
    padding: '14px 20px',
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
    background: T.dark,
    position: 'sticky', top: 0, zIndex: 100,
  },
  logo: {
    width: 32, height: 32, borderRadius: 8,
    background: 'linear-gradient(135deg, #4548B8, #2D2F82)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 16,
    color: '#E4E5F9',
    flexShrink: 0,
  },
  title: { fontSize: 13, fontWeight: 700, letterSpacing: '0.15em', color: T.darkText },
  sub: { fontSize: 9, color: T.darkMuted, letterSpacing: '0.1em', marginTop: 1 },
  btn: {
    padding: '7px 14px', border: '1px solid', borderRadius: 6,
    background: 'transparent', fontFamily: 'inherit',
    fontSize: 10, fontWeight: 700, letterSpacing: '0.08em', cursor: 'pointer',
  },
}

export default function Header({ back }) {
  const navigate = useNavigate()

  return (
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

      {back && (
        <button onClick={() => navigate(-1)} style={{ ...S.btn, borderColor: T.darkBorder, color: T.darkMuted }}>
          ← Tilbake
        </button>
      )}
    </div>
  )
}
