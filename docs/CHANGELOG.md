# Changelog

## [0.4.0] — Adaptive Hybrid Dashboard Refinement (2026-12-06)

### Changed
- **Adaptive Hybrid Home Architecture:** Removed the shell container cap on `/` (`src/components/layout/AppShell.tsx`) and refactored `HomePage.tsx` around `AdaptiveDashboardLayout.tsx` using a `ResizeObserver` over the actual available workspace width (`900px` dock threshold).
- **Primary Workspace (`PrimaryWorkspace.tsx`, `InlineMetrics.tsx`):** Expanded the main Home column (`~70–75%` width when docked, `100%` when rail collapsed), added 5 clickable inline statistics (`Inbox`, `Resources`, `Notes`, `Pending Tasks`, `Due Revisions`), deduplicated Today's Priorities creation into a single inline creator, included Learning Topics and Resources in Continue Where You Left Off with full-filename tooltips, and added live Progress & Activity rows while hiding empty secondary metrics.
- **Right Utility Rail (`UtilityRail.tsx` & Widgets):** Added a collapsible, drag-resizable (`272px–380px`, default `312px`) right command rail featuring `CompactCalendar`, `UpcomingAgenda`, shared `FocusWidget` (`useFocusStore` + circular SVG progress ring), autosaving `ScratchpadWidget` (with Note and Resource conversion), `PinnedItemsWidget` (Notes, Resources, Projects, Collections, Learning Tracks, Goals with ordering and unpinning), optional `RecentFilesWidget`, and unified customization in `DashboardCustomization.tsx`.
- **Storage & Migration (`src/types/settings.ts`, `src/storage/migrations.ts`):** Extended `WorkspacePreferences` cleanly with `utilityRailCollapsed`, `utilityRailWidth`, `utilityRailWidgets`, `quickScratchpad`, and `quickScratchpadUpdatedAt` while migrating existing preferences safely without removing user data.

## [0.3.0] — Midnight Immersive Experience (2026-12-06)

### Added
- **Motion Design System:** Centralized motion tokens (`src/styles/motion.ts` and `src/styles/tokens.css`), `MotionConfig` bridge (`src/app/Providers.tsx`), and `useEffectiveMotion` (`src/hooks/useEffectiveMotion.ts`) supporting OS `prefers-reduced-motion`, tab visibility pausing, and explicit `full` / `reduced` / `off` user modes.
- **Sirius Celestial Identity:** Added interactive WebGL orbital sphere + particle scene (`SiriusOrbitalWebGL.tsx`) with adaptive 2D `<canvas>` fallback (`SiriusOrbitalCanvasFallback.tsx`) on `/login`, plus lightweight `SiriusCelestialMark` SVG emblem in `Sidebar` and `HomePage`.
- **Interactive 3D Knowledge Graph:** Added lazy-loaded Three.js + `OrbitControls` `3D` mode (`KnowledgeGraph3DCanvas.tsx`) with `2D`/`3D` view switching in `KnowledgeGraphPage.tsx`, node raycasting, neighbor highlighting, projected HTML labels, camera `Focus Selected`, search/type filtering, GPU cleanup, and automatic fallback when WebGL is disabled or unavailable.
- **Motion & Performance Preferences:** Added **Motion Level** (`Full Motion`, `Reduced Motion`, `Motion Off`) and toggles for **Ambient celestial & spotlight effects**, **Interactive 3D scenes**, and **Performance mode** in `SettingsPage` (`MotionPreference` persisted in IndexedDB and migrated cleanly in `src/storage/migrations.ts`).
- **Application Micro-Interactions:** Added shared `layoutId` active navigation bar and width transitions in `Sidebar`, animated `RightInspector` and mobile drawer (`AppShell`), animated `Dialog`, `CommandPalette`, `ToastViewport`, `CompactNavigationGroup`, `Button` micro-press feedback, animated Kanban `TaskKanbanBoard` layout moves, upload progress indicator in `DigitalLibraryPage`, inbox triage animations in `InboxPage`, and isolated `vendor-three` / `vendor-motion` Vite chunks (`vite.config.ts`).

## [0.2.0] — Premium Minimalist UI/UX Refinement (2026-12-06)

### Changed
- Transitioned the entire frontend from card-centric dashboard boxes to a flat, typography-driven, content-first personal workspace while retaining the Midnight Dark and Light themes and all persisted features.
- Added flat layout primitives (`PageHeader`, `ContentSection`, `SectionDivider`, `InlineMetric`, `ItemRow`, `MinimalEmptyState`, `ContextualActions`, `CompactNavigationGroup`) in `src/components/ui/WorkspacePrimitives.tsx` and flattened the default `EmptyState` styling (`src/components/ui/Feedback.tsx`).
- Refined `Sidebar.tsx`, `TopBar.tsx`, `AppShell.tsx`, and `RightInspector.tsx`: `44px` compact top bar without noisy status pills during idle state, subtle left-bar active indicators, collapsible persisted navigation groups, and resizable desktop sidebar width (`200px–320px`).
- Redesigned Home, Today, Favorites, Recent Activity, and Inbox into open editorial sections with an inline metric strip, integrated quick task creation, and hover/focus contextual overflow actions.
- Flattened Knowledge Vault, Resource Detail, Backlinks Panel, Notes & Tiptap Editor (document-first prose canvas without enclosing frame), Digital Library (file-browser rows), Knowledge Graph rail, and Custom Databases table/toolbars.
- Flattened Execution (Tasks, Projects, Project Workspace tabs, Calendar grid & agenda rail, Goals, distraction-free Focus timer), Learning OS, Revision Centre, Skills Matrix, Analytics, Weekly/Monthly Reviews, Settings, Storage & Backup, Trash, and Not Found fallback while keeping Cards strictly for Kanban boards, Galleries, and modal overlays.

## [0.1.1] — Empty Workspace & Safe Demo Removal (2026-12-06)

### Changed
- Disabled automatic demonstration data seeding on fresh IndexedDB initialization; SiriusOS now boots into a clean empty workspace with zero pre-populated user records.
- Added safe one-time demo cleanup (`src/storage/demoCleanup.ts`) keyed by verified fixture IDs and `isDemo` provenance metadata, removing legacy demo records/blobs and scrubbing orphaned links while preserving all user-created content and uploaded files.
- Removed pre-populated rows from optional custom database schema templates (`src/features/databases/DatabaseTemplates.ts`) and removed interest-assuming learning track starter presets (`src/features/learning/LearningOSPage.tsx`).
- Updated Home greeting to stay neutral when `ownerName` is not configured and refined empty states with direct creation actions across all modules.

## [0.1.0] — Phase 1 Frontend Engineering Milestone (2026-12-06)

### Added
- Initialized SiriusOS React 19 + TypeScript + Vite + Tailwind CSS v4 frontend architecture.
- Implemented **Midnight** dark design system (`#101113` background, `#18191C` surfaces, `#818CF8` indigo accent) and coordinated Light theme with locally bundled `Inter` and `JetBrains Mono` fonts.
- Built IndexedDB storage (`siriusos-db`) with schema migrations (`v0/v1 -> v2`), separate binary `blobs` store, SHA-256 file deduplication, and full `.zip` backup/restore with manifest validation.
- Implemented all Phase 1 modules: Owner Access Preview (`/login`), Home Command Centre, Inbox, Today, Favorites, Recent Activity, Knowledge Vault & Collections, Notes & Tiptap Editor (`/` commands, `[[wiki-links]]`, KaTeX, Code Blocks, Backlinks), Knowledge Graph, Digital Library & PDF.js Viewer, Custom Databases & Templates, Tasks & Kanban, 9-tab Project Workspaces, Calendar, Focus Sessions, Learning OS, Revision Centre, Skills Matrix, Goals & Roadmaps, Analytics, Weekly/Monthly Reviews, Settings, Storage & Import/Export, and Centralized Trash.
- Verified with Vitest unit/component test suite, Playwright Chromium E2E test suite, TypeScript strict check, and Vite production build.
