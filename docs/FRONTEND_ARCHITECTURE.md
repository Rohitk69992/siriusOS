# SiriusOS frontend architecture

## From a route to a record

[main.tsx](../src/main.tsx) mounts React in strict mode. [Providers](../src/app/Providers.tsx) supplies the query client, error boundary and motion configuration. [Router](../src/app/Router.tsx) uses browser history, redirects locked routes to `/login` and lazy-loads workspace pages inside [AppShell](../src/components/layout/AppShell.tsx).

The shell owns navigation, global shortcuts, Quick Capture, the command palette and the inspector. Home owns a separate [utility rail](../src/features/dashboard/components/UtilityRail.tsx). Opening the inspector changes the space available to Home, which can move the rail below the main column.

## State and writes

| Responsibility | Implementation |
| --- | --- |
| Workspace reads | [TanStack Query hooks](../src/hooks/useWorkspaceData.ts) cache the snapshot and preferences separately. Their stale times are 30 and 60 seconds respectively. |
| Changes | Feature code supplies a service call to `useWorkspaceMutation`. Success invalidates the snapshot and optionally preferences. `useUpdatePreferences` writes the returned preferences directly to the cache. |
| Interaction state | [Zustand stores](../src/stores/) manage filters, dialogs, the inspector, notifications, the demo unlock flag and the running focus timer. Completed sessions belong to the workspace snapshot. |
| Persistence | [MockWorkspaceService](../src/services/mock/mockWorkspaceService.ts) implements [WorkspaceServiceContract](../src/types/services.ts) against [IndexedDB](../src/storage/db.ts). The local service writes real records and file bytes. |

For example, moving a card in the [task board](../src/features/tasks/TaskKanbanBoard.tsx) calls the parent page's status handler. The service updates the task in a cloned snapshot and writes it back. After query invalidation, the board and Home metrics can read the same change. [Graph utilities](../src/utils/graph.ts) derive relationships from record IDs, so renaming a note preserves its incoming links.

The service queues snapshot mutations and preference writes within one instance. It provides no cross-tab lock. Uploads and restores perform multiple IndexedDB operations, so a failure can leave a partial restore. See [storage and recovery](PROTOTYPE_STORAGE.md).

## Loading and future integration

[Vite](../vite.config.ts) groups dependencies such as Three.js, PDF.js, Tiptap and Recharts into separate chunks. The editor, PDF viewer and 3D graph also have lazy component boundaries. A separate chunk can still be requested early if an eager import needs it.

The contract is a starting point for a future API client. Some callers import the concrete service directly. [Storage & Backup](../src/features/storage/StorageAndDataPage.tsx) also reads browser quota and cleanup diagnostics outside the contract. A server migration would need to address those callers, authentication, file transfer and existing local data. [Proposed API contracts](FUTURE_API_CONTRACTS.md) describe that future work.
