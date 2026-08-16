# design-sync notes — video-report-tool

This app has no component-library build: it's a Vite app (`vite build` produces
`dist/index.html`, not an importable bundle), no TypeScript, no Storybook. The
sync therefore runs entirely in "package shape, synth-entry" mode against
`src/components/*.jsx` (5 components: BBoxDrawer, BottomNav, Header, Icon,
Settings). Re-syncs should re-read this file before doing anything.

## Setup gotchas

- **`node_modules/video-report-tool` junction required.** esbuild resolves
  the bare `'video-report-tool'` import used inside `.design-sync/previews/*.tsx`
  (and `cfg.entry`'s own package.json walk-up) via `--node-modules`. Since this
  app isn't installed as its own dependency, that path doesn't exist by
  default. Created once via (Windows):
  `New-Item -ItemType Junction -Path node_modules\video-report-tool -Target .`
  It's not tracked by git (junctions don't survive `git clone`/`checkout`) —
  **recreate it on every fresh clone** before running the build.
- **`.design-sync/entry.js` is a hand-written barrel**, not converter-generated.
  All 5 components are plain `export default function X()` — synth-entry's
  auto-generated entry uses `export * from '<file>'`, which never re-exports
  a default. `.design-sync/entry.js` re-exports each with a name instead
  (`export { default as Icon } from '../src/components/Icon.jsx'`), plus `T`
  from `src/theme.js` (see Tokens below). **If a component is added, removed,
  or renamed in `src/components/`, update both `.design-sync/entry.js` AND
  `cfg.componentSrcMap` — discovery won't pick up an unlisted component.**
- **`cfg.cssEntry` points at `.design-sync/reset.css`, not `src/index.css`.**
  The real stylesheet's first line is `@import "tailwindcss";`, which esbuild
  can't resolve (Tailwind v4's package exports don't offer a condition
  esbuild's default CSS resolution matches) — `[CSS_IMPORT_MISSING]` at
  validate. None of the 5 synced components use Tailwind utility classes
  (all inline `style={{}}`, confirmed via `grep className src/components/*.jsx`
  → no matches), so `.design-sync/reset.css` is a trimmed copy of
  `src/index.css` with just the `@import` line removed — same resets, same
  visual result for these components. **If a synced component starts using
  Tailwind classes, this goes stale** — revisit (either give the app a real
  Tailwind build step producing compiled CSS, or extend the CSS with the
  specific utility classes needed).
- **No `cfg.provider`.** Header and BottomNav need `react-router-dom` context
  (`useNavigate`/`useLocation`), but a global `cfg.provider: MemoryRouter`
  would double-wrap with any component-local Router — react-router v6 throws
  on nested `<Router>`s. Each preview that needs one wraps itself
  (`<MemoryRouter initialEntries={[...]}>`) instead — see
  `.design-sync/previews/Header.tsx` and `BottomNav.tsx`.
- **Fixed-position overlay previews need a `100vh` spacer.** BBoxDrawer and
  Settings render `position:fixed; inset:0` with the modal centered via flex.
  `cfg.overrides.<Name>.cardMode: "single"` wraps the single-story render in
  a `transform`-only container with no intrinsic height — a `position:fixed`
  flex-centered child of a 0-height containing block renders roughly half
  above the visible area (title/subtitle cut off, buttons fully visible —
  confirmed by direct inspection of the raw per-story screenshot before the
  fix). Fix: render `<div style={{ height: '100vh' }} />` as the first child
  in the preview export, before the actual component — a normal-flow
  sibling with an explicit height forces the wrapper to real height. See the
  comment in `.design-sync/previews/BBoxDrawer.tsx` for the full mechanism.
  **Any future overlay component (`position:fixed` + `inset:0`) needs the
  same spacer treatment.**
- **Tokens ship as `window.RorinspektorDS.T`, not `tokens/*.css`.** The app
  has zero CSS custom properties — every color/font/shadow is inline
  `style={{}}` reading from the plain JS object `T` in `src/theme.js`.
  `cfg.tokensGlob`/`tokensPkg` only copy CSS files, so they don't apply here.
  `.design-sync/entry.js` re-exports `T` directly so it lands on the runtime
  bundle global instead. `.design-sync/conventions.md` documents this for the
  design agent — every token name listed there was verified present in the
  bundled JS (`grep` for a token hex value in `_ds_bundle.js`) before shipping.
- **Playwright + Chromium installed into `.ds-sync/`** (gitignored, ~200MB)
  for the render check. Reinstall on a fresh clone / after `.ds-sync/` is
  recreated: `cd .ds-sync && npm i playwright && npx playwright install chromium`.

## Known render warns

None currently — validate exits clean with 0 warnings on the final build.

## Re-sync risks

- The `node_modules/video-report-tool` junction and `.ds-sync/` (staged
  scripts + playwright) are both untracked/gitignored — every fresh checkout
  needs both recreated before the converter will run (see Setup gotchas).
- `.design-sync/entry.js` is a manually maintained export list. It will
  silently go stale (a new component simply won't appear in the DS) if
  someone adds a component to `src/components/` without updating it — there's
  no automated re-export step for this repo.
- `.design-sync/reset.css`'s no-Tailwind assumption was verified true only as
  of this sync (2026-08-16). If Tailwind utility classes get added to any of
  the 5 synced components, the shipped styling will silently stop matching
  the real app until this is revisited.
- All 5 components were authored solo in one pass (no subagent fan-out needed
  given the small scope) and all graded `good` on the first pass after the
  overlay spacer fix — nothing deferred, no floor cards remaining.
