import { Icon } from 'video-report-tool';

const ALL_NAMES = [
  'home', 'plus', 'dataset', 'settings', 'folder', 'camera',
  'document', 'inbox', 'target', 'more', 'trash', 'check',
];

const row: React.CSSProperties = {
  display: 'flex', flexWrap: 'wrap', gap: 20, alignItems: 'flex-start',
  padding: 16, fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
};
const cell: React.CSSProperties = {
  display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6,
  width: 64, color: '#0F172A',
};
const label: React.CSSProperties = { fontSize: 10, color: '#64748B', textAlign: 'center' };

export const AllIcons = () => (
  <div style={row}>
    {ALL_NAMES.map((name) => (
      <div key={name} style={cell}>
        <Icon name={name} size={22} />
        <span style={label}>{name}</span>
      </div>
    ))}
  </div>
);

export const Sizes = () => (
  <div style={{ ...row, alignItems: 'center' }}>
    {[14, 20, 28, 40].map((size) => (
      <div key={size} style={cell}>
        <Icon name="camera" size={size} />
        <span style={label}>{size}px</span>
      </div>
    ))}
  </div>
);

export const ColorAndStroke = () => (
  <div style={{ ...row, alignItems: 'center' }}>
    <div style={cell}>
      <Icon name="target" size={28} color="#0F172A" />
      <span style={label}>default</span>
    </div>
    <div style={cell}>
      <Icon name="target" size={28} color="#2563EB" strokeWidth={2.4} />
      <span style={label}>accent, bold stroke</span>
    </div>
    <div style={cell}>
      <Icon name="trash" size={28} color="#A32A1F" />
      <span style={label}>danger</span>
    </div>
  </div>
);
