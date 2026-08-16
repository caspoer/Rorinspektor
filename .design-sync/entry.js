// design-sync library entry — the app has no build producing named exports
// (its 5 shared components are plain default-exported .jsx, no dist/.d.ts),
// so this barrel gives the converter's synth-entry mode named bindings it
// can attach to window.<globalName>. Kept beside the config it's wired from
// (cfg.componentSrcMap + the --entry flag) so a re-sync stays reproducible.
export { default as BBoxDrawer } from '../src/components/BBoxDrawer.jsx';
export { default as BottomNav } from '../src/components/BottomNav.jsx';
export { default as Header } from '../src/components/Header.jsx';
export { default as Icon } from '../src/components/Icon.jsx';
export { default as Settings } from '../src/components/Settings.jsx';
// Style tokens — no CSS custom properties exist in this app (styling is
// 100% inline `style={{}}` reading from this JS object), so this is the only
// way the design agent gets real token values: window.RorinspektorDS.T.
export { T } from '../src/theme.js';
