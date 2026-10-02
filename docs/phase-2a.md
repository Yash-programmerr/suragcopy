# Phase 2A — Design System & App Shell

Phase 1 delivered the Next.js/FastAPI foundation. Phase 2A replaces the
placeholder UI with SURAG's design system and application shell: no AI,
map, or analysis functionality is implemented — this phase is the
surface those features will be built into.

## 1. Visual direction

SURAG reads as an instrument, not a marketing site. The base is a
blue-green graphite ("night ocean from orbit"), not neutral black; one
accent (atmospheric-limb blue) carries all interactive meaning; amber
and red are reserved for genuine status. Space/geospatial language is
structural — coordinate readouts, contour fields, scene footprints,
graticules, a satellite ground track — never decorative (no starfields,
no glow, no glassmorphism). The one moment of motion boldness is the
Overview hero (`SceneIndex`); everything else stays quiet until the
user acts.

## 2. Design tokens — `src/design/tokens.ts`

Single source of truth for color, type scale, radii, shadows and
layout constants. `tailwind.config.ts` reads this file and emits every
color as an RGB-channel CSS variable (`--c-<name>`), so Tailwind's
opacity modifiers work (`bg-accent/15`) and a future light theme only
needs to redefine variables, not touch components. `src/lib/cn.ts`
extends `tailwind-merge` with the custom scale so conflicting classes
resolve correctly instead of silently dropping.

**Color** — surfaces (`canvas` → `surface` → `raised` → `well`),
text (`ink` → `ink4`), one `accent`, semantic `ok`/`warn`/`danger`/`info`,
a `data.before`/`after`/`gain`/`loss` set, a 5-step sequential `data.ramp`
for scores, and a `map.*` group for the placeholder basemap.

**Typography** — Instrument Sans Variable for UI and display; JetBrains
Mono Variable *only* for coordinates, IDs and telemetry (`.coord`,
`.num` utilities in `globals.css`). Scale runs `display → title →
heading → subhead → body-lg → body → label → meta → micro`, each with
tuned line-height/tracking/weight — see `/system` for a live specimen.

**Motion** — `src/design/motion.ts`. Physical easing (fast out, soft
landing, no bounce), short distances, `prefers-reduced-motion`
respected globally via `MotionConfig reducedMotion="user"` plus a CSS
fallback. One page-enter transition, one overlay transition, one
edge-anchored panel transition — reused everywhere rather than
one-off animations per component.

## 3. App shell

64px icon rail (expands to 224px, *overlaying* the workspace so a
future map never resizes/re-renders) + a 52px context header
(breadcrumbs, ⌘K command palette, UTC clock, live backend status,
overflow menu) + full-height workspace. Phone breakpoint swaps the
rail for a 5-item bottom tab bar. `Workspace` is the reusable slot
layout (`canvas` + floating `left`/`right`/`toolbar`/`hud`/`legend`/
`dock` regions) every map-centred screen — currently `/analyze` — is
built from; the canvas is a sibling of the overlays, not a parent, so
swapping the `MapSurface` placeholder for a real map later is a
one-file change.

## 4. Component inventory

`components/ui/` — Button, IconButton, Input/Field, SearchInput,
Select, Badge, StatusIndicator, Card, Panel (+Header/Body/Footer),
SectionHeader, Tabs, Tooltip, Dialog, DropdownMenu, Breadcrumb, Kbd,
Divider, Skeleton, LoadingState, EmptyState, ErrorState, Toast.

`components/shell/` — AppShell, Rail, NavItem, TopBar, MobileTabBar,
CommandPalette, Workspace, Providers, PageContainer/PageHeader,
PlaceholderPage.

`components/geo/` — MapSurface (placeholder canvas + contract),
ContourField (deterministic SVG terrain), CoordinateReadout, ScaleBar,
CornerMarks (AOI/evidence frame), SceneIndex (Overview hero).

`components/data/` — Readout (labelled metric), ConfidenceMeter (score
bar using the sequential ramp, never red/green).

All are cataloged live at **`/system`**.

## 5. Routes implemented

`/` Overview · `/analyze` (workspace shell + toolbar/panels/timeline,
no real search) · `/investigations` · `/results` · `/saved` (shared
`PlaceholderPage` pattern) · `/settings` (Connection tab wired to the
Phase 1 health endpoint via `useBackendHealth`; Preferences tab is
static) · `/system` (design-system reference). `/dashboard` redirects
to `/settings` (Phase 1's health check moved there).

## 6. How to run

See root `README.md` §§4–8. Summary: `cd frontend && npm install &&
npm run dev` (port 3000); backend `cd backend && uvicorn app.main:app
--reload` (port 8000). The frontend runs and renders fully with the
backend stopped — Settings shows a proper `ErrorState`.

## 7. Testing performed

- `tsc --noEmit` — clean
- `next lint` — clean
- `next build` — all 8 routes compile and prerender
- Manual verification via headless Chrome across desktop (1440),
  tablet (820) and mobile (390) viewports: Overview, Analyze,
  Investigations, Saved, Results, Settings, System
- Interaction states: rail expand/collapse, ⌘K palette open + ranked
  search + Enter-to-navigate, dialog open/close, toast, tooltip,
  keyboard focus ring (skip link → logo → nav), `prefers-reduced-motion`
  (hero renders complete, no stuck mid-animation state)
- Accessibility sweep across all 7 routes: exactly one `<h1>` per
  page, zero icon-only buttons without an accessible name, header/nav/
  main landmarks present
- Zero browser console errors/warnings across all captures
- No regressions to the Phase 1 backend (health endpoint still 200s
  independently of the frontend)

## 8. Known limitations

- `MapSurface` is a static SVG placeholder (contour field + graticule
  + pointer→lon/lat), not a real map — by design for this phase
- Preferences in Settings are not persisted (no accounts yet)
- Command palette only navigates; it doesn't yet search imagery/
  locations
- No automated frontend tests (matches the Phase 1 limitation; still
  deferred)

## 9. Phase 2B (not started)

Real interactive map (replacing `MapSurface`), AOI drawing, imagery
search wired to a backend, change-detection results and before/after
evidence review, provenance and export, saved/investigation
persistence.
