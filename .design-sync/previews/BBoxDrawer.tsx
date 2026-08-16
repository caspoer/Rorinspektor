import { BBoxDrawer } from 'video-report-tool';

// Placeholder pipe-interior frame (no real inspection footage ships with the
// design system) — a dark tunnel vignette with a visible seam, close enough
// in composition to what the app actually feeds this component.
const PIPE_FRAME_SVG = `
<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400">
  <defs>
    <radialGradient id="tunnel" cx="50%" cy="50%" r="65%">
      <stop offset="0%" stop-color="#8a8f98"/>
      <stop offset="55%" stop-color="#4b5058"/>
      <stop offset="100%" stop-color="#15171c"/>
    </radialGradient>
  </defs>
  <rect width="640" height="400" fill="#0c0d10"/>
  <ellipse cx="320" cy="200" rx="300" ry="190" fill="url(#tunnel)"/>
  <ellipse cx="320" cy="200" rx="90" ry="60" fill="#1c1e22"/>
  <line x1="20" y1="80" x2="620" y2="80" stroke="#2b2e34" stroke-width="2"/>
  <line x1="20" y1="320" x2="620" y2="320" stroke="#2b2e34" stroke-width="2"/>
</svg>`.trim();
const PIPE_FRAME = `data:image/svg+xml;utf8,${encodeURIComponent(PIPE_FRAME_SVG)}`;

// cardMode:single (cfg.overrides.BBoxDrawer) shows one story — this is the
// fully-composed state: a marked deviation, since an empty draw state alone
// is a weaker default for the product's component picker.
//
// BBoxDrawer's root is `position:fixed; inset:0` with the modal centered via
// flexbox. The card's single-story wrapper only establishes a containing
// block for fixed descendants via `transform` — it has no height of its own,
// so a fixed+centered child collapses to a 0-height flex box and renders
// half off the top edge. The 100vh spacer is a normal-flow sibling that
// forces the wrapper to the full story viewport height so centering has
// real room; it's invisible (the fixed overlay paints over it).
export const MarkingDeviation = () => (
  <>
    <div style={{ height: '100vh' }} />
    <BBoxDrawer
      imageSrc={PIPE_FRAME}
      label="Rotbrudd"
      initialBox={{ cx: 0.62, cy: 0.42, w: 0.22, h: 0.28 }}
      onSave={() => {}}
      onCancel={() => {}}
    />
  </>
);
