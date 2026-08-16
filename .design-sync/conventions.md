## Wrapping and setup

No theme provider — there is no context/wrapper component to install. Colors, fonts, and shadows come from a single plain JS object, `T`, exported alongside the components on the bundle global: `window.RorinspektorDS.T`. Read its properties directly; there is nothing to "install."

`Header` and `BottomNav` call `useNavigate`/`useLocation` from `react-router-dom`, so **any composition using them must be inside a Router** (`BrowserRouter` in the real app, `MemoryRouter` in isolated previews/tests). Without one they throw immediately — this is the only hard wrapping requirement in this library.

`BBoxDrawer` and `Settings` are self-contained full-screen overlays (`position:fixed; inset:0`, own dim backdrop, own centered card) — render them directly, no portal or modal-root setup needed. Just be aware they render as full-viewport overlays, so a container box that isn't itself the visual boundary (e.g. only 0 intrinsic height) can leave the overlay effectively invisible in constrained embeds; give the page/frame around them real height.

## The styling idiom

**No CSS classes anywhere in this library — every component styles itself with inline `style={{...}}` objects.** There is no utility-class system (despite Tailwind being installed in the host app, none of these components use it) and no CSS-in-JS/styled-components layer. To build in this system's idiom:

- Read colors/fonts/shadows from `T` (`window.RorinspektorDS.T`), never hardcode a hex value that already has a token.
- Compose new layout glue the same way the components do: a plain `style={{ display: 'flex', ... }}` object, not a class name.

Real token names from `T` (the actual export — verified against the shipped bundle):

| Purpose | Tokens |
|---|---|
| Surfaces | `bg`, `card`, `input`, `dark`, `darkCard` |
| Borders | `border`, `borderLight`, `inputBorder`, `darkBorder`, `accentBorder`, `dangerBorder`, `successBorder`, `warningBorder`, `accentWarmBorder` |
| Text | `textPrimary`, `textBody`, `textMuted`, `textLabel`, `darkText`, `darkMuted` |
| Brand/status | `accent`, `accentDark`, `accentLight`, `accentWarm`, `accentWarmLight`, `success`, `successLight`, `danger`, `dangerLight`, `warning`, `warningLight` |
| Type | `font` (IBM Plex Mono stack — labels, nav, data-heavy UI), `fontSans` (system sans — body copy) |
| Elevation | `shadow`, `shadowMd` |

`dark`/`darkBorder`/`darkText`/`darkMuted`/`darkCard` are the app-chrome palette (Header, BottomNav) — kept deliberately dark for brand identity even though the rest of the app is light. Don't mix a light-surface component's tokens into chrome, or vice versa.

## Where the truth lives

- `window.RorinspektorDS.T` — the full token object, shipped verbatim from the app's source (`src/theme.js`). Read it before styling anything new; there is no separate tokens file to open.
- `styles.css` — global reset only (box-sizing, focus rings, scrollbar) plus the `_ds_bundle.css` import closure; no component classes live here because there are none.
- Each component's own `.d.ts` / `.prompt.md` in `components/general/<Name>/` — the prop contract and usage notes per component.

## One idiomatic build snippet

```jsx
import { BrowserRouter } from 'react-router-dom';
import { Header, BottomNav, Icon, T } from 'video-report-tool'; // T = window.RorinspektorDS.T at runtime

function AppShell({ children }) {
  return (
    <BrowserRouter>
      <div style={{ background: T.bg, minHeight: '100vh', fontFamily: T.fontSans }}>
        <Header />
        <main style={{ padding: 16, paddingBottom: 80 }}>{children}</main>
        <BottomNav />
      </div>
    </BrowserRouter>
  );
}
```

New glue markup (the `<main>` here) follows the same idiom as the shipped components: inline `style`, tokens from `T`, no class names.
