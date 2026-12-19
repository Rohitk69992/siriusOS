# <img src="public/favicon.svg" width="32" height="32" alt=""> SiriusOS

**SiriusOS Celestial** is a private, single-owner workspace for knowledge, learning and projects.

The production build uses same-origin HTTPS, FastAPI, PostgreSQL 18 and a private file vault. The [Linux deployment and recovery runbook](docs/PRODUCTION.md) covers synthetic verification, releases and the three owner decisions before cloud use. No live domain or personal cloud workspace has been activated.

The default development build retains the legacy browser provider. Keep frozen browser profiles closed. Use a fresh profile for [isolated development](docs/backend/LOCAL_FULL_STACK_OPERATIONS.md).

[Preview](#workspace-preview) · [Get started](#getting-started) · [Workflows](#using-siriusos) · [Architecture](#architecture) · [Backups](#data-and-backups) · [Testing](#testing) · [Docs](#engineering-docs) · [Roadmap](#roadmap)

## Workspace preview

![Midnight Home showing today's observing tasks, recent notes and resources, with the calendar, agenda and focus timer docked on the right](docs/assets/screenshots/home.png)

These Chromium screenshots show a fictional winter sky project created through the local workspace service in an isolated browser profile. A new workspace starts empty.

<details>
<summary>Knowledge Vault · Organize reading by collection, tag and status</summary>

![Eight astronomy resources in the Vault, with nested collections, saved views and filters](docs/assets/screenshots/vault.png)

</details>

<details>
<summary>Notes · Connect a field guide to an observation log</summary>

![Finding Orion open in the rich-text editor, with a nested page, two internal links and backlinks from notes and a task](docs/assets/screenshots/notes.png)

</details>

<details>
<summary>Knowledge Graph · Trace the connections around one note</summary>

![The local neighborhood of Finding Orion showing six connections to other notes, a resource and a task](docs/assets/screenshots/graph.png)

</details>

## Getting started

For production use the [deployment runbook](docs/PRODUCTION.md). The instructions below describe local development.

Use **Node.js 24** with **npm**. A clean install passed with Node.js 24.16.0 and npm 12.0.1. For Node.js 22, the dependencies in the [v3 lockfile](package-lock.json) require at least 22.13.0. Only Node.js 24 was tested here.

Use a modern browser with IndexedDB and web storage enabled. The browser suite targets Chromium. WebGL is optional.

```bash
git clone https://github.com/Rohitk69992/siriusOS.git
cd siriusOS
npm ci
npm run dev
```

Start the [local backend](docs/backend/FILE_STORAGE_OPERATIONS.md) and open [localhost:5173](http://localhost:5173/). Use the [owner setup procedure](docs/backend/OWNER_ADMINISTRATION.md) for a new installation.

If Vite chooses another port, use the URL it prints. An existing workspace may [appear empty on a different port](#data-and-backups).

## Using SiriusOS

**Capture → Organize → Learn → Execute → Review**

1. **Capture a source.** Open Quick Capture with `Ctrl+Shift+K`. Choose **Vault URL** to save a link or **Inbox** to sort it later. Use `Ctrl+K` to search and navigate. Both shortcuts accept `Cmd` on macOS.
2. **Connect two notes.** Create an observation log in **Notes**, then open another page and type `[[` to link the log. Open the log to see its backlinks, or select it in **Knowledge Graph** and enable **Local Neighborhood**.
3. **Plan the work.** Create a project, assign a task to it and set a due date. In **Tasks → Kanban Board**, drag the card or use its stage selector. Home reflects the updated task counts.
4. **Review learning.** Add a track, module and topic in **Learning OS**. Mark completion and rate competency separately. Record recall confidence in **Revision Centre** to schedule the next review.

### Core capabilities

| Area | What you can do |
| --- | --- |
| Knowledge Vault | Annotate links, flag favorites, nest collections and save filtered list, table, gallery or board views. |
| Notes and databases | Write nested pages with code, equations, tables and checklists. Keep structured records in custom databases with editable fields. |
| Digital Library | Upload originals, preview images and text, search PDF text, resume at the last page and download the original file. |
| Projects and time | Track milestones, dependencies and recurring tasks. Use the calendar and run a focus timer from Home or Focus Sessions. |
| Learning and insights | Log study sessions, compare topic competency from L0 to L5, track goals and save weekly or monthly reflections alongside activity metrics. |
| Workspace tools | Customize Home, convert scratchpad text into a note, pin items and recover soft-deleted records from Trash. |

### Celestial design

Celestial uses Inter for reading, JetBrains Mono for code and counters, and indigo for selection and primary actions. Home measures the space left by navigation and the inspector. At 900 px of **workspace width** the utility rail docks beside the main column. Below that, it stacks underneath.

In Settings, choose a dark, light or system theme and adjust density, text scale and motion. The UI respects reduced-motion preferences. Performance mode disables ambient effects and interactive 3D. The graph can fall back to SVG.

## Architecture

[React Router](src/app/Router.tsx) loads feature pages inside a shared [application shell](src/components/layout/AppShell.tsx). The shell owns navigation, keyboard shortcuts, global dialogs and the inspector. Each feature supplies the page and its actions.

```mermaid
flowchart TD
    UI["AppShell and feature pages"] --> Q["TanStack Query hooks"]
    UI --> Z["Zustand stores<br/>UI, session and timer"]
    Q --> A["Server provider via Caddy and FastAPI"]
    A --> PG[("PostgreSQL 18")]
    A --> V["Private vault"]
    Q -->|legacy only| S["MockWorkspaceService<br/>implements WorkspaceServiceContract"]
    S --> DB[("IndexedDB · siriusos-db")]
    DB --> W["workspace<br/>Records and preferences"]
    DB --> B["blobs<br/>Files by attachment ID"]
```

- [Workspace hooks](src/hooks/useWorkspaceData.ts) cache the snapshot and preferences separately. A successful workspace mutation invalidates the snapshot so other views can refresh.
- The [local service](src/services/mock/mockWorkspaceService.ts) implements a [typed contract](src/types/services.ts) and queues snapshot writes within one instance. Some features call it directly. Storage diagnostics also use browser APIs.
- Stable IDs connect records across modules. The [graph builder](src/utils/graph.ts) derives edges and backlinks from those references and skips deleted records. Renaming a note preserves its links.

### Technology stack

| Responsibility | Implementation |
| --- | --- |
| UI and routing | React 19, strict TypeScript and React Router 7 for lazy-loaded pages |
| Build and styling | Vite 8 targets ES2022. Tailwind CSS 4 and [CSS tokens](src/styles/tokens.css) define the visual system. |
| Shared controls | Radix UI primitives for dialogs, menus and tabs, Lucide icons and dnd-kit for Kanban |
| State and storage | TanStack Query for workspace data, Zustand for interaction state, `idb` for IndexedDB and JSZip for archives |
| Editing | Tiptap with lowlight for code, KaTeX for equations and DOMPurify for HTML sanitization |
| Reading and insights | PDF.js with a worker for document rendering and text extraction, Recharts for workspace metrics |
| Motion and graphics | Motion for React transitions, Three.js for the login scene and optional 3D graph |
| Verification | Vitest, Testing Library, jsdom, fake-indexeddb and Playwright Chromium |

## Data and backups

**Server mode** uses versioned writes, owner sessions and encrypted PostgreSQL plus vault recovery sets. Keep the key separate and verify restoration before cutover. Follow the [recovery procedure](docs/PRODUCTION.md). Browser ZIP archives cannot replace a server recovery set.

### Legacy browser storage

Git tracks the application source. **Cloning, pulling or pushing does not transfer your workspace.** IndexedDB belongs to a browser profile and origin (scheme, host and port). Switching from development to preview, or from `localhost` to `127.0.0.1`, opens separate storage. Return to the original URL and profile to find your records.

The [`siriusos-db` database](src/storage/db.ts) is at version 1. Its `workspace` store holds the schema v2 snapshot, preferences and initialization metadata. The `blobs` store holds uploaded bytes separately, up to **50 MiB per file**. [Migrations](src/storage/migrations.ts) fill missing fields on read and restore. The theme hint and running timer use `localStorage`.

| Goal | Action |
| --- | --- |
| Bring in material | **Storage & Backup → Import & Export** previews URL lists, CSV and bookmark HTML. Markdown and resource JSON import on file selection. |
| Share selected material | Export Vault results as CSV or Markdown, use the browser print dialog, or export a single note as Markdown. |
| Move or recover a workspace | Under **Backup & Restore (.zip)**, choose **Download Full Backup (.zip)**. ZIP v1 includes a manifest, workspace, preferences and available file bytes. Metadata JSON alone cannot restore a workspace. |

> [!WARNING]
> Clearing site data or browser eviction can erase the workspace. Keep independent copies of irreplaceable files and **back up the destination before restoring**. The default **Replace** mode overwrites records and files. **Merge** skips existing IDs and duplicate resource URLs, but incoming preferences can overwrite the scratchpad and reflections. See the [recovery guide](docs/PROTOTYPE_STORAGE.md).

## Repository structure

```text
siriusOS/
├── docs/                 Engineering guides and README assets
├── public/               Application favicon
├── src/
│   ├── main.tsx          React entry point
│   ├── app/              Providers, router and error boundaries
│   ├── components/       Shell, shared panels and UI primitives
│   ├── features/         Workspace pages and feature-specific components
│   ├── hooks/            Data access, shortcuts, themes and motion
    services/mock/    Local workspace and URL metadata
│   ├── storage/          IndexedDB, migrations, legacy cleanup and ZIP archives
│   ├── stores/           Zustand interaction, timer and unlock state
│   ├── styles/           Global CSS, tokens and motion settings
│   ├── test/             Vitest setup and sample PDF fixture
│   ├── types/            Domain models, preferences and service contracts
│   └── utils/            Search, graph, dates, validation and file exchange
├── tests/e2e/            Chromium workflows
├── vite.config.ts        Build target, aliases and vendor chunks
├── vitest.config.ts      Component and unit test environment
└── playwright.config.ts  Browser project and isolated Vite server
```

## Developer commands

All seven scripts are defined in [package.json](package.json).

| Command | Purpose |
| --- | --- |
| `npm run dev` | Start Vite on port 5173 by default. |
| `npm run typecheck` | Run `tsc -b` across the app and tooling configurations. |
| `npm test` | Run the Vitest suite once. |
| `npm run test:watch` | Run Vitest in watch mode. |
| Browser tests | Use the [isolated Playwright runner](docs/backend/FILE_STORAGE_OPERATIONS.md) to provision the test owner and backend. |
| `npm run build` | Type-check and build the frontend into `dist/`. |
| `npm run preview` | Serve the existing build at [localhost:4173](http://localhost:4173/) by default. |

## Testing

If Chromium is missing, run `npx playwright install chromium` after `npm ci`. The [browser suite](tests/e2e/siriusos.spec.ts) uses disposable contexts. Its recovery test clears its own test workspace.

| Evidence | Scope |
| --- | --- |
| Unit and component tests | Validation, migration, backup, search, graph links, recurrence, dashboard widgets and motion controls |
| Chromium workflows | Demo lock, resource recovery, note backlinks, PDF rendering, project tasks, ZIP replacement, responsive layouts and graph controls |
| Additional Chromium spot checks | Study sessions, revision scheduling, inline database edits, weekly review persistence, duplicate files and ZIP merge |

Other capabilities, including equation editing, calendar views and Office file handling, were reviewed in source only. The repository has no lint or coverage script and no tracked GitHub Actions workflow. See the [testing report](docs/TESTING_REPORT.md) for results and gaps.

## Engineering docs

| Guide | What it covers |
| --- | --- |
| [Product requirements](docs/PRODUCT_REQUIREMENTS.md) | Intended scope and owner workflows |
| [Frontend architecture](docs/FRONTEND_ARCHITECTURE.md) | State, writes, loading and integration boundaries |
| [Design system](docs/DESIGN_SYSTEM.md) | Midnight tokens, typography, motion and layout |
| [Routes and modules](docs/ROUTES_AND_MODULES.md) | Paths, route guard and tab shortcuts |
| [Data models](docs/DATA_MODELS.md) | Entities and their relationships |
| [Prototype storage](docs/PROTOTYPE_STORAGE.md) | Local keys, import formats, backup and restore |
| [Future API contracts](docs/FUTURE_API_CONTRACTS.md) | Proposed endpoints for a later backend |
| [Testing report](docs/TESTING_REPORT.md) and [review checklist](docs/FRONTEND_REVIEW_CHECKLIST.md) | Automated checks and product review |
| [Known limitations](docs/KNOWN_LIMITATIONS.md) | Prototype constraints and deferred capabilities |
| [Changelog](docs/CHANGELOG.md) | Frontend milestones and design changes |

## Security and privacy

The [session store](src/stores/useAuthStore.ts) distinguishes local locking from server revocation. A lock leaves IndexedDB and downloaded files on the device. Confirm pending logout when connectivity returns.

Treat JSON exports and ZIP backups as private. JSON can contain full note text. ZIPs can include files in Trash. Archives are unencrypted, and restore checks structure and listed files without authenticating the archive. Only restore trusted backups.

## Known limitations

- Legacy storage depends on browser quota. There is no cross-device sync, and simultaneous edits across tabs can overwrite one another.
- Weekly Review shares one saved reflection across all weeks in a calendar month. Save separate notes if you need a weekly history.
- URL previews infer metadata locally. Calendar sync is unavailable. Recurring tasks are evaluated when the workspace opens or reloads.
- PDF search needs a text layer. There is no OCR. The Library stores Office files and shows metadata, but opening them requires a download.

## Roadmap

| Milestone | Status | Scope |
| --- | --- | --- |
| 1 · Frontend | Implemented | Workspace modules and browser storage |
| 2 · Backend | Implemented | Owner authentication, relational persistence, private vault, migration and recovery |
| 3 · Celestial | Implemented | Responsive shell, themes, motion and server workspace |
| 4 · Deployment | Synthetic verification | Linux containers, HTTPS, backups and recovery. Live operations await approval. |
| 5 · Intelligence | Optional | Semantic search, retrieval and study assistance |

## License and maintainership

Maintained by [Rohitk69992](https://github.com/Rohitk69992). This repository contains no license file or declared open-source license.

[Final engineering closure through Phase 2.4](docs/backend/PHASE_2_4_FINAL_CLOSURE.md)

[Phase 2.5 migration engineering status](docs/backend/PHASE_2_5_REVIEW.md) covers the isolated IndexedDB export and PostgreSQL rehearsal.

[Phase 2.7 backup and disaster recovery architecture](docs/backend/BACKUP_ARCHITECTURE.md) and the [operations and DR runbook](docs/backend/BACKUP_OPERATIONS_AND_DR_RUNBOOK.md) cover consistent PostgreSQL + File Vault backups, authenticated encryption, retention, scheduling, and isolated restoration.
