import { MemoryRouter } from 'react-router-dom';
import { BottomNav } from 'video-report-tool';

const frame = { position: 'relative', height: 96, background: '#F0F4F8' };

export const HomeActive = () => (
  <MemoryRouter initialEntries={['/']}>
    <div style={frame}>
      <BottomNav />
    </div>
  </MemoryRouter>
);

export const DatasetActive = () => (
  <MemoryRouter initialEntries={['/dataset']}>
    <div style={frame}>
      <BottomNav />
    </div>
  </MemoryRouter>
);
