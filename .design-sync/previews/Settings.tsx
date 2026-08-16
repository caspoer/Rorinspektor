import { Settings } from 'video-report-tool';

// cardMode:single (cfg.overrides.Settings) — full-screen overlay, one story.
// The 100vh spacer forces the single-story wrapper to a real height so the
// fixed+centered modal doesn't collapse to a 0-height flex box and render
// half above the top edge — see the longer note in BBoxDrawer.tsx.
export const Default = () => (
  <>
    <div style={{ height: '100vh' }} />
    <Settings onClose={() => {}} />
  </>
);
