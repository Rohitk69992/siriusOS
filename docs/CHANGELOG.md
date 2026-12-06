# Changelog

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
