import { MemoryRouter } from 'react-router-dom';
import { Header } from 'video-report-tool';

export const Default = () => (
  <MemoryRouter initialEntries={['/']}>
    <Header />
  </MemoryRouter>
);

export const WithBackButton = () => (
  <MemoryRouter initialEntries={['/dataset']}>
    <Header back />
  </MemoryRouter>
);
