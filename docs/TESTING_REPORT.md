# SiriusOS verification and testing

## Documentation verification · 6 December 2026

Checked application revision `9121826` on Windows with Node.js 24.16.0 and npm 12.0.1. The installation check used copies of the package manifest and lockfile in an empty directory. The remaining commands ran from the repository root.

| Command | Result |
| --- | --- |
| `npm ci --no-audit --no-fund --prefer-offline --fetch-retries=1` | Clean installation succeeded with the committed lockfile. |
| `npm run typecheck` | Passed. |
| `npm test` | 40 passed across 11 files. jsdom reported unimplemented canvas contexts and scrolling. |
| `npm run test:e2e -- --output=.docs-verify/test-results` | All 9 Chromium workflows passed. No tests failed or were skipped in either suite. The output directory isolated this run from previous reports. |
| `npm run build` | Passed. Vite warned that the editor and Three.js chunks each exceed 500 kB minified. |
| `npm run dev -- --strictPort` and `npm run preview -- --strictPort` | A fresh Chromium context reached Home through the demo unlock on ports 5173 and 4173 respectively. |

Additional one-off Chromium checks exercised Quick Capture and search shortcuts, topic completion and competency, session logging, recall scheduling, database cell persistence and weekly reflections. A separate local service check verified duplicate uploads and ZIP merge. Two limitations surfaced during these checks. [Weekly reflections share a monthly key](KNOWN_LIMITATIONS.md), and [merge applies incoming preferences](PROTOTYPE_STORAGE.md).

These spot checks are outside the committed automated suites. This run did not exercise other browser engines, real storage eviction or interrupted restores. The Kanban browser test uses the stage selector. The graph test accepts either WebGL rendering or the 2D fallback.

---

The following sections preserve the earlier **Adaptive Hybrid Dashboard** test report. Its timings, bundle sizes and viewport measurements belong to that run.

## 1. TypeScript & Production Build Verification

| Check | Command | Outcome | Observed Details |
|---|---|---|---|
| TypeScript Strict Check | `npm run typecheck` (`tsc -b`) | **PASS** | 0 errors across `src/` and node config |
| Production Frontend Build | `npm run build` (`tsc -b && vite build`) | **PASS** | Built `dist/` in **1.24s** (3,277 modules transformed) |

### Key Production Chunks
- **Core Entry (`index-*.js`):** `344.27 kB` (`102.79 kB` gzip)
- **Global Styles (`index-*.css`):** `119.71 kB` (`34.94 kB` gzip)
- **Home Route (`HomePage-*.js`):** `53.39 kB` (`13.25 kB` gzip)
- **Motion Library (`vendor-motion-*.js`):** `152.56 kB` (`53.03 kB` gzip)
- **Lazy 3D Chunk (`vendor-three-*.js`):** `560.54 kB` (`138.35 kB` gzip — `SiriusOrbitalWebGL`: `4.22 kB` / `KnowledgeGraph3DCanvas`: `9.36 kB`)

## 2. Unit & Component Tests (`npm test` — Vitest 4.1.12 + jsdom + fake-indexeddb)

**Result:** **11 / 11 test files passed · 40 / 40 tests passed** (Duration: `9.40s`).

| Test File | Scope | Passed |
|---|---|---|
| `src/utils/__tests__/url.test.ts` | Safe URL validation, conservative query-preserving normalization, platform detection, multi-URL extraction | 4 / 4 |
| `src/utils/__tests__/dates.test.ts` | Date-only parsing, calendar day/month math, overdue detection, month grid | 3 / 3 |
| `src/utils/__tests__/recurrence.test.ts` | Daily/weekly/monthly next occurrence, deterministic task generation | 2 / 2 |
| `src/utils/__tests__/progress.test.ts` | Project task/milestone/manual progress, goal progress, topic completion vs competency | 3 / 3 |
| `src/utils/__tests__/validationAndGraph.test.ts` | Cycle prevention, shortcut conflicts, UUID-stable backlinks & graph integrity | 4 / 4 |
| `src/utils/__tests__/sanitizeAndImport.test.ts` | DOMPurify XSS sanitization, CSV/URL/Bookmark/Markdown import validation & dedupe | 2 / 2 |
| `src/utils/__tests__/searchAndPerformance.test.ts` | Token highlighting & ranking + 3,600-record search latency benchmark (`< 300ms`) | 2 / 2 |
| `src/storage/__tests__/storageAndBackup.test.ts` | Empty initialization, one-time safe demo cleanup preserving user records/files, migrations, `.zip` backup & restore | 7 / 7 |
| `src/components/__tests__/components.test.tsx` | Route guard, empty Home counters, URL validation, task inline completion, theme persistence, `CommandPalette`, PDF upload | 8 / 8 |
| `src/components/__tests__/immersive.test.tsx` | Motion Level (`Motion Off` / `Full Motion`), Performance Mode persistence, 2D/3D Graph switcher & non-WebGL fallback | 2 / 2 |
| `src/components/__tests__/hybridDashboard.test.tsx` | All 5 inline Home metrics, default Utility Rail widgets without demo pins, autosaving Scratchpad & Note conversion without auto-clearing, shared Focus timer integration, pin/reorder/unpin user items, Recent Files toggle & rail collapse persistence | 3 / 3 |

## 3. End-to-End Browser Tests (`npm run test:e2e` — Playwright Chromium)

**Result:** **9 / 9 E2E workflows passed** against Vite server (`http://127.0.0.1:4175`, Duration: `51.2s`), with **0 console errors and 0 uncaught page errors**. `Measured initial page loadEventEnd (ms): 321`.

| Workflow | Scope Verified | Outcome |
|---|---|---|
| 1. Clean Empty Workspace & Empty Modules | Zero counters (`0 / 0 completed`), empty states across modules, reload safety, lock guard | **PASS** (5.9s) |
| 2. Resource Workflow | Collection, unsafe URL block, duplicate URL check, edit, favorite, Trash delete/restore | **PASS** (6.4s) |
| 3. Document Workflow | Notes from empty state, code block, `[[wiki-link]]`, live backlinks & reload persistence | **PASS** (6.3s) |
| 4. File & PDF Workflow | Upload 2-page PDF, PDF.js canvas render, page navigation, download & reload persistence | **PASS** (4.9s) |
| 5. Task & Project Workflow | User project & task, Kanban stage move to Done, live dashboard completion metric | **PASS** (4.3s) |
| 6. Backup & Restore Workflow | Export `.zip` backup, clear workspace, restore archive & verify user items + PDFs | **PASS** (4.5s) |
| 7. Responsive & Theme Layouts | Desktop, Tablet, Mobile drawer navigation, Light/Dark theme switch, zero overflow | **PASS** (2.6s) |
| 8. Midnight Immersive Controls & 3D Graph | Login celestial canvas, Settings `Motion Off` / `Performance mode`, linked Notes 2D/3D Graph & Focus Selected | **PASS** (5.8s) |
| 9. Adaptive Hybrid Dashboard | Desktop two-column alignment (`rail.x > primary.x + 200`), calendar month navigation, autosaving Scratchpad & Note conversion, Focus timer Start/Pause, collapsible rail reload persistence, and overflow checks across `1920×1080`, `1366×768`, `1024×768`, `768×1024`, `390×844` | **PASS** (4.9s) |

## 4. Multi-Viewport Layout & Visual Inspection (`vite preview`)

Measured on compiled production build (`dist/` at `http://127.0.0.1:4178`) with **0 console errors** and **0 uncaught page errors**:

| Viewport | Sidebar Width | Primary Width | Utility Rail Width | Mode | Horizontal Overflow |
|---|---|---|---|---|---|
| `1920 × 1080` | `236px` | `1295px` | `312px` | Side-by-side (`docked`) | None (`false`) |
| `1440 × 900` | `236px` | `815px` | `312px` | Side-by-side (`docked`) | None (`false`) |
| `1366 × 768` | `236px` | `741px` | `312px` | Side-by-side (`docked`) | None (`false`) |
| `1024 × 768` | `236px` | `739px` | `739px` | Stacked vertically (`containerWidth < 900px`) | None (`false`) |
| `768 × 1024` | `236px` | `490px` | `490px` | Stacked vertically (`containerWidth < 900px`) | None (`false`) |
| `390 × 844` | Drawer (`0px`) | `362px` | `362px` | Stacked vertically (`containerWidth < 900px`) | None (`false`) |
| `1440 × 900` (Rail Collapsed) | `236px` | `1155px` | `0px` (hidden) | Expanded Primary | None (`false`) |

Visual screenshots were inspected across empty state, populated workspaces, Light and Dark themes, Customize drawer, Rail collapsed state, and `FocusWidget` progress ring alignment.
