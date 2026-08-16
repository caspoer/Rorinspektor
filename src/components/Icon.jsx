// Minimal stroke-based icon set (currentColor) — replaces emoji glyphs across the app chrome.
const base = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
}

const paths = {
  home: <path d="M4 11.5 12 4l8 7.5M6 10v9h12v-9" />,
  plus: <path d="M12 5v14M5 12h14" />,
  dataset: (
    <>
      <ellipse cx="12" cy="6" rx="7" ry="2.6" />
      <path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6M5 12v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-6" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 13.5a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V19.5a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.1-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H4.5a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.1 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34H10a1.7 1.7 0 0 0 1-1.55V4.5a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V10c.14.42.47.77 1 1H19.5a2 2 0 1 1 0 4h-.09c-.53.23-.86.58-1 1Z" />
    </>
  ),
  folder: <path d="M4 7.2c0-.66.54-1.2 1.2-1.2h4.2l1.8 2h7.6c.66 0 1.2.54 1.2 1.2v9.6c0 .66-.54 1.2-1.2 1.2H5.2c-.66 0-1.2-.54-1.2-1.2Z" />,
  camera: (
    <>
      <path d="M4 8.5c0-.83.67-1.5 1.5-1.5h1.2l1-1.6h8.6l1 1.6h1.2c.83 0 1.5.67 1.5 1.5v9c0 .83-.67 1.5-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5Z" />
      <circle cx="12" cy="13" r="3.4" />
    </>
  ),
  document: (
    <>
      <path d="M7 3.5h7l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-16a1 1 0 0 1 1-1Z" />
      <path d="M14 3.5V8h4M9 12.5h6M9 15.8h6M9 9.2h2.5" />
    </>
  ),
  inbox: (
    <>
      <path d="M4 12.5h4.2l1.5 2.3h4.6l1.5-2.3H20" />
      <path d="M4 12.5 6.3 5.6A1.5 1.5 0 0 1 7.7 4.5h8.6a1.5 1.5 0 0 1 1.4 1.1l2.3 6.9v5.3a1.7 1.7 0 0 1-1.7 1.7H5.7A1.7 1.7 0 0 1 4 17.8Z" />
    </>
  ),
  target: (
    <>
      <circle cx="12" cy="12" r="7.5" />
      <circle cx="12" cy="12" r="3.4" />
      <circle cx="12" cy="12" r="0.6" fill="currentColor" stroke="none" />
    </>
  ),
  more: (
    <>
      <circle cx="12" cy="5.5" r="1.15" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.15" fill="currentColor" stroke="none" />
      <circle cx="12" cy="18.5" r="1.15" fill="currentColor" stroke="none" />
    </>
  ),
  trash: <path d="M5 7h14M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M7.5 7l.8 12.1A1.5 1.5 0 0 0 9.8 20.5h4.4a1.5 1.5 0 0 0 1.5-1.4L16.5 7M10.2 10.5v6M13.8 10.5v6" />,
  check: <path d="M5 12.5 9.5 17 19 6.5" />,
}

export default function Icon({ name, size = 20, color, strokeWidth, style }) {
  const body = paths[name]
  if (!body) return null
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24"
      style={{ color, flexShrink: 0, display: 'block', ...style }}
      {...base}
      strokeWidth={strokeWidth || base.strokeWidth}
    >
      {body}
    </svg>
  )
}
