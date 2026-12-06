# SiriusOS — Private Personal Knowledge and Productivity Operating System

**Phase 1 — Frontend Engineering Deliverable**  
Visual Identity: **Midnight** | Target User: Single owner | Local-First Browser Prototype

---

## Overview

SiriusOS centralizes personal knowledge capture, structured reference curation, connected note-taking, document management, project execution, task management, skill mastery, spaced revision, and reflection inside a unified keyboard-driven workspace built around the core workflow:

> **Capture → Organize → Learn → Execute → Review**

Phase 1 delivers the complete frontend application backed by typed mock services and browser-local IndexedDB persistence (including binary file storage and portable `.zip` backups). No backend server, external database, or external AI service is implemented in this phase.

---

## Prerequisites

- **Node.js** `20+` (verified on `v24.16.0`)
- **npm** `10+` (verified on `12.0.1`)
- Modern Chromium, Firefox, or Edge browser with IndexedDB enabled

---

## Installation & Startup

```bash
# Install dependencies
npm install

# Start the development server (default http://localhost:5173)
npm run dev
```

For consistent browser storage accessibility across sessions, always launch SiriusOS on the same origin (`http://localhost:5173`).

---

## Demonstration Login

Phase 1 includes a **simulated owner route guard** solely to evaluate the intended unlock/lock flow:

- **Demo Passcode:** `sirius-demo`
- Do **not** enter a real personal password.
- Simulated route guarding uses `sessionStorage` and does **not** encrypt local IndexedDB records.

---

## Implemented Modules

| Category | Modules |
|---|---|
| **Workspace** | Home Command Centre, Inbox, Today, Favorites, Recent Activity |
| **Knowledge** | Knowledge Vault (List/Table/Gallery/Board + Nested Collections), Notes & Documents (Tiptap + KaTeX + Code Blocks + `[[Wiki-Links]]` + Backlinks), Digital Library (IndexedDB Blobs + PDF.js Viewer), Knowledge Graph, Custom Databases |
| **Execution** | Tasks (List/Today/Upcoming/Overdue/Backlog/Recurring/Kanban), Dedicated Project Workspaces (9 tabs), Calendar (Month/Week/Day), Focus Sessions (Timestamp-accurate) |
| **Learning & Growth** | Learning OS (Tracks → Modules → Topics → Activities + Competency L0–L5), Revision Centre, Skills Matrix, Goals & Roadmaps |
| **Insights** | Analytics (Recharts derived strictly from stored records), Weekly & Monthly Reviews |
| **System** | Settings (Midnight Dark / Light / System, Density, Scale, Shortcuts, Phase 2 Security Preview), Storage & Backup (Import/Export + Portable `.zip` Backup/Restore), Centralized Trash |

---

## Local Storage, Import, Export & Backup

- **Structured Records & Preferences:** Persisted in IndexedDB (`siriusos-db` -> `workspace` store) using versioned schemas (`schemaVersion: 2`).
- **Uploaded Files (PDFs, Images, Markdown, Attachments):** Stored as binary `ArrayBuffer` payloads inside IndexedDB (`siriusos-db` -> `blobs` store, 50 MB max per file in Phase 1). No Base64 bloat in `localStorage`.
- **Initial Workspace State:** SiriusOS initializes completely empty on first launch with zero pre-populated tasks, links, notes, projects, collections, or learning tracks. If legacy demonstration data exists from an earlier prototype run, a safe one-time cleanup removes only verified seeded items while preserving all owner-created records and uploaded files.
- **Workspace Management:** Under **System → Storage & Backup**, inspect IndexedDB diagnostics, clear the workspace after explicit confirmation, or manage imports/exports and backups.
- **Imports:** Multi-URL lists, CSV resource lists, Browser Bookmark HTML exports, Markdown notes (`.md`), and resource JSON exports—all with non-destructive validation previews and duplicate detection.
- **Exports & Portable Backups:**
  - Resources to CSV, Markdown, or Printable PDF list.
  - Notes to Markdown (`.md`).
  - Metadata-only JSON export (explicitly labeled as excluding binaries).
  - Complete **`.zip` Backup Archive** containing `manifest.json`, `workspace.json`, `preferences.json`, and all binary files under `files/`, validated prior to restore.

---

## Test & Build Commands

```bash
# TypeScript type-checking
npm run typecheck

# Unit and component tests (Vitest + React Testing Library + fake-indexeddb)
npm test

# End-to-end browser tests (Playwright Chromium)
npm run test:e2e

# Production frontend build
npm run build
```

---

## Known Limitations (Phase 1)

- Local browser storage is tied to browser profile and origin (`localhost:5173`); clearing site data or quota eviction removes stored prototype data.
- Password lock screen is a simulated frontend preview (`sirius-demo`); real Argon2id verification and server sessions await Phase 2.
- URL metadata enrichment performs local domain/URL inference rather than live third-party page scraping.
- Scanned PDFs without text layers render visually via PDF.js, while OCR is deferred to a future phase.
- Semantic search, AI recommendations, and external calendar sync are deferred.

See [docs/KNOWN_LIMITATIONS.md](./docs/KNOWN_LIMITATIONS.md) and [docs/TESTING_REPORT.md](./docs/TESTING_REPORT.md) for complete details.
