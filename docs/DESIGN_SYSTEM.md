# SiriusOS — Midnight Design System

## 1. Visual Philosophy

SiriusOS adopts the **Midnight** visual identity paired with a **flat, typography-driven, content-first architecture** ("Less UI. More workspace."): minimal, restrained, spacious, and distraction-free. Excessive gradients, neon glow, glassmorphism, decorative marketing banners, and unnecessary enclosing card rectangles are intentionally excluded.

- Most content sits directly on `--bg-app` (`#101113` dark / `#FAFAFC` light). Modals, popovers and the command palette use elevated surfaces. Bordered cards group items on boards and in galleries.
- **Hierarchy via Typography & Negative Space:** Open sections (`PageHeader`, `ContentSection`), hairline horizontal dividers (`SectionDivider`, `--border-subtle`), compact inline metrics (`InlineMetric`), and hover/focus progressive disclosure (`ContextualActions`, `ItemRow`) organize information cleanly without visual box clutter.

## 2. Semantic Color Tokens

The [application tokens](../src/styles/tokens.css) define both themes. The [favicon](../public/favicon.svg) uses its own surface and border colors.

### Midnight Dark (`:root.dark`)
| Token | Hex / Value | Purpose |
|---|---|---|
| `--bg-app` | `#101113` | Root continuous application canvas |
| `--bg-surface` | `#141518` | Quiet navigation sidebar & subtle grouped views |
| `--bg-subtle` | `rgba(255, 255, 255, 0.02)` | Table headers, secondary containers, inline inputs |
| `--bg-elevated` | `#202226` | Modals, dialogs, dropdowns, active popovers |
| `--bg-hover` | `rgba(255, 255, 255, 0.04)` | Interactive hover rows & buttons |
| `--bg-active` | `rgba(255, 255, 255, 0.07)` | Active sidebar route & selected tabs |
| `--border-primary` | `#25272C` | Explicit form & control borders |
| `--border-subtle` | `rgba(255, 255, 255, 0.065)` | Hairline horizontal/vertical content dividers |
| `--text-primary` | `#EDEEF0` | High-contrast body & headings |
| `--text-secondary` | `#A1A1AA` | Metadata & secondary labels |
| `--text-muted` | `#71717A` | Tertiary annotations & timestamps |
| `--accent-primary` | `#818CF8` | Restrained indigo accent (active bars, key CTAs) |
| `--accent-hover` | `#A5B4FC` | Accent hover state |
| `--text-on-accent` | `#0F1014` | WCAG AA accessible text on `#818CF8` solid buttons |
| `--status-success` | `#34D399` | Completed / healthy status |
| `--status-warning` | `#FBBF24` | Attention / medium warning |
| `--status-error` | `#F87171` | Destructive / error state |
| `--status-info` | `#60A5FA` | Informational / unread status |

### Coordinated Light Theme (`:root.light`)
The light theme uses an off-white canvas (`#FAFAFC`), a pale sidebar (`#F4F5F8`), white overlays and dark text (`#111318`). Hover and active states use black at 4% and 7% opacity. Subtle dividers use 6% black. Primary buttons use white text on indigo (`#4F46E5`).

## 3. Reusable Flat Workspace Primitives (`src/components/ui/WorkspacePrimitives.tsx`)

- **`PageHeader`:** Crisp title, restrained metadata/actions, free of slogans or decorative headers.
- **`ContentSection` & `SectionDivider`:** Open vertical sections with uppercase tracking-wide titles, counts, and hairline rules.
- **`InlineMetric`:** Borderless inline label + monospace count pairs.
- **`ItemRow` & `ContextualActions`:** Hover-tinted hairline list rows with progressive disclosure overflow actions (hover/focus reveal on desktop, accessible on mobile).
- **`MinimalEmptyState`:** Borderless quiet typography + direct primary action CTA.
- **`CompactNavigationGroup`:** Collapsible sidebar navigation groups persisted in `WorkspacePreferences`.

## 4. Typography, Navigation & Spacing

- **Primary UI Font:** Locally bundled `@fontsource/inter`.
- **Technical / Code / Numeric Font:** Locally bundled `@fontsource/jetbrains-mono`.
- **Layout Geometry:** `44px` minimalist top bar (`--topbar-height`), user-resizable desktop sidebar (`200px–320px`, default `236px` persisted in `sidebarWidth`), and generous main canvas padding.
- **Spacing Scale:** `4px` base increment with configurable density (`compact`, `default`, `comfortable`) and text scale (`sm`, `md`, `lg`).
- **Motion:** Centralized duration/easing/spring system (`src/styles/motion.ts` & CSS motion tokens) supporting `'full'`, `'reduced'`, and `'off'` levels plus OS `prefers-reduced-motion` detection (`src/hooks/useEffectiveMotion.ts`).

## 5. Motion Architecture, Celestial Identity & Lazy 3D

- **Motion Tokens (`src/styles/motion.ts`, `src/styles/tokens.css`, `src/styles/globals.css`):**
  - `MOTION_DURATIONS`: `micro: 0.12s` (`120ms` button press, checkbox spring, chevron toggles), `base: 0.18s` (`180ms` route opacity/shift transition, list row enter/exit, toast stacking), `panel: 0.24s` (`240ms` Command Palette, dialogs, mobile drawer, right inspector).
  - `MOTION_SPRINGS`: `crisp`, `soft`, `navIndicator` (`layoutId` shared sidebar indicator), `checkmark`.
  - `MotionConfig` bridge in `src/app/Providers.tsx` and `[data-motion]`, `[data-ambient]`, `[data-interactive3d]`, `[data-performance]` root dataset attributes synced via `useThemeEffect`.
- **Sirius Celestial Visual Identity:**
  - `SiriusOrbitalWebGL` (`src/features/auth/SiriusOrbitalWebGL.tsx`): Lazy-loaded geodesic orbital sphere, dual orbital rings, and restrained indigo/violet particle field on `/login` with cursor tilt, `IntersectionObserver` + tab visibility pausing, clamped DPR, and GPU disposal.
  - `SiriusOrbitalCanvasFallback` (`src/features/auth/SiriusOrbitalCanvasFallback.tsx`): Lightweight 2D `<canvas>` orbital ring & particle fallback for mobile viewports, Performance Mode, or missing WebGL contexts.
  - `SiriusCelestialMark` (`src/components/shared/SiriusCelestialMark.tsx`): Minimalist inline SVG orbital brand mark in the Sidebar header and optional ambient accent on Home.
- **Interactive 3D Knowledge Graph:**
  - `KnowledgeGraph3DCanvas` (`src/features/knowledge-graph/KnowledgeGraph3DCanvas.tsx`): Lazy-loaded Three.js + `OrbitControls` spatial visualization (`2D` / `3D` view switcher in `KnowledgeGraphPage.tsx`) using genuine stored relationships, projected Inter HTML labels, raycaster hover/selection/double-click navigation, camera lerp `Focus Selected`, on-demand + offscreen-paused rendering, and explicit `vendor-three` Vite chunk isolation (`vite.config.ts`).

## 6. Adaptive Hybrid Home Workspace

- **Container-Aware Shell (`src/components/layout/AppShell.tsx`, `AdaptiveDashboardLayout.tsx`):**
  - Removes the fixed `max-w-4xl` / `1160px` container cap on `/`, allowing the Home workspace to expand dynamically across `1366px`, `1440px`, and `1920px+` displays.
  - [AdaptiveDashboardLayout](../src/features/dashboard/components/AdaptiveDashboardLayout.tsx) observes the workspace container. It docks the rail at widths of at least 900 px and stacks it below the main column at smaller widths. The stored preference ranges from 272 to 380 px and defaults to 312 px. The rendered rail has a 272 px minimum and a cap of 360 px or 30% of the container, whichever is smaller.
- **Primary Workspace & Inline Metrics (`PrimaryWorkspace.tsx`, `InlineMetrics.tsx`):**
  - Personalized header with optional `SiriusCelestialMark`, restrained cursor-responsive ambient wash, `Show / Hide Rail` toggle, `Customize`, and clickable borderless statistics (`Inbox`, `Resources`, `Notes`, `Pending Tasks`, `Due Revisions`).
  - Open sections for Today's Priorities (single inline creation input), Continue Where You Left Off (Notes, PDFs, Learning Topics, Projects, Resources with full-title tooltips), Recently Captured Resources, and Progress & Activity (hiding secondary bars/rows when empty).
- **Collapsible & Resizable Utility Rail (`UtilityRail.tsx` & Widgets):**
  - Borderless vertical utility column featuring persistent `CompactCalendar` (derived agenda across events, tasks, milestones, goals, revisions), `UpcomingAgenda`, shared `FocusWidget` (`useFocusStore` + SVG ring), autosaving `ScratchpadWidget` (convert to Note or Resource without auto-erasing), `PinnedItemsWidget` (Notes, Resources, Projects, Collections, Learning Tracks, Goals with reorder/unpin), and optional `RecentFilesWidget`.
  - Unified customization panel (`DashboardCustomization.tsx`) persists visibility, ordering, section collapse state, rail collapse state, and rail width cleanly in `WorkspacePreferences`.
