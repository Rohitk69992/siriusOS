# SiriusOS — Frontend Architecture

## 1. Layered Dependency Direction

SiriusOS strictly isolates UI components from storage implementation details so Phase 2 FastAPI + PostgreSQL integration requires swapping only the service implementation:

```
UI Components (src/features/*, src/components/*)
        ↓
Feature Hooks & TanStack Query Layer (src/hooks/useWorkspaceData.ts)
        ↓
Typed Service Interface (src/services/contracts/workspaceService.ts)
        ↓
Mock Service Implementation (src/services/mock/mockWorkspaceService.ts)
        ↓
IndexedDB Storage & Binary Blob Layer (src/storage/db.ts, backupArchive.ts)
```

## 2. State Management Responsibilities

- **TanStack Query (`@tanstack/react-query`)**: Authoritative cache for `WorkspaceSnapshot` and `WorkspacePreferences` backed by IndexedDB via `workspaceService`. Mutations serialize writes through an internal async queue (`enqueueWrite`) to avoid race conditions.
- **Zustand (`src/stores/*`)**:
  - `useAuthStore`: Simulated route unlock/lock state (`sessionStorage`).
  - `useUIStore`: Global Command Palette, Quick Capture modal, Right Inspector selection, active module filters, toast notifications, save status indicator, and recently opened records.
  - `useFocusStore`: Timestamp-based focus timer state persisted across reloads (`localStorage`).

## 3. Code Splitting & Lazy Loading

- Route components are lazy-loaded via `React.lazy` in `src/app/Router.tsx`.
- Heavy libraries (`@tiptap/*` + `lowlight`, `pdfjs-dist`, `recharts`, `jszip`, `katex`) are isolated into dedicated manual Vite chunks and/or lazy-loaded components (`NoteEditor`, `PdfViewerModal`) so initial login and home routes remain fast.
