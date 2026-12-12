# SiriusOS — Frontend Integration Contract (Phase 2.3 -> Phase 2.5 Handoff)

## 1. Current Integration State

- **Frontend Persistence Decoupling Preserved:** In strict accordance with Phase 2.3 scope boundaries, `src/` continues operating against browser IndexedDB (`MockWorkspaceService`), while `src/features/auth/` authenticates against PostgreSQL `/api/v1/auth/*`. Zero runtime workspace data paths were switched to `/api/v1` domain endpoints yet (deferred to Phase 2.5 approval).
- **Verified TypeScript Contract Alignment:** Automated verification ([test_openapi_ts_compatibility.py](../../backend/tests/test_openapi_ts_compatibility.py)) parses `src/types/domain.ts` and `src/types/settings.ts` directly against [openapi.v1.json](./openapi.v1.json), confirming `camelCase` DTO compatibility across all `30` domain and preference interfaces.

## 2. Documented Schema Mapping & Intentional Deltas

| TypeScript Interface | OpenAPI Schema | Intentional Mapping / Deferred Delta |
|---|---|---|
| `WorkspacePreferences` | `WorkspacePreferencesRead` | Exact key match, including explicit `@alias="interactive3d"`; adds optimistic `version`. |
| `InboxItem` | `InboxRead` | Backend unifies `notes` / capture body text under `content` (relational column `content`); omits client-only `isDemo`. |
| Attachment | AttachmentRead | [Server adapter](../../src/services/fileStorage.ts) uses fileObjectId and version. The workspace still reads local blobs. |
| `WorkspaceSnapshot` | `BoundedSnapshotResponse` | Aligns all 16 collection keys plus `schemaVersion`; adds `bounded`, `maxPerCollection` (`<= 200`), and `truncatedCollections[]`. |
| `Collection`, `Resource`, `Note`, `Task`, `Project`, `Goal`, `CalendarEvent`, `LearningTrack`, `CustomDatabase` | `*Read` DTOs | Include server-enforced `version` (`ETag`), derived `progressPct` / task counts / skill metrics, and omit `isDemo`. |

## 3. Client Protocol Conventions for Future Phase 2.5 Wiring

1. **Credentials & CSRF:** Send `credentials: "include"` so the `HttpOnly` session cookie accompanies requests; attach the in-memory `X-CSRF-Token` header on all `POST`/`PUT`/`PATCH`/`DELETE` mutations and `Content-Type: application/json` whenever sending a JSON body.
2. **Optimistic Concurrency:** Capture the `ETag` response header (e.g., `"3"`) or `.version` integer from reads/writes and pass `If-Match: "<version>"` (receiving `412` on stale overwrite) or `expectedVersion` (receiving `409`) on updates.
3. **Retry-Safe Mutations:** Generate a fresh client UUIDv4 for `Idempotency-Key` on retried `POST` operations (`/resources`, `/inbox/{id}/convert`, `/tasks/recurrence-check`, `/focus/sessions`, `/learning/sessions`, `/revisions/{id}/attempts`, `/scratchpad/convert`, `/imports/*`).

## 4. Windows Local Development Execution Guide (No Secrets)

```powershell
# 1. Start local development PostgreSQL cluster (port 5435)
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\infrastructure\manage_local_pg.ps1 -Action start -Mode dev

# 2. Verify schema at latest Alembic revision (0004)
cd C:\SiriusOS\backend
.venv\Scripts\alembic.exe -x target=dev current

# 3. Start SiriusOS FastAPI backend locally on loopback port 8000
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# 4. Run frontend dev server (optional, Vite proxies /api -> 127.0.0.1:8000)
cd C:\SiriusOS
npm run dev
```

_Credentials remain externalized inside `siriusos.env` (untracked) and `AppSecuritySettings` environment variables; never place database credentials or bootstrap tokens into source files or command history._

## Phase 2.3.1 Frontend Integration & Client Hardening

- **Precondition Protocol (`428` / `412` / `409` / `422`):** Versioned `PATCH`, `PUT`, `DELETE`, and restore endpoints return `ETag` headers and require either `If-Match: "<version>"` or `expectedVersion` (not contradictory values); omitting both yields HTTP `428` (`PreconditionRequiredError`).
- **Fail-Safe Logout & Cross-Tab Sync ([useAuthStore.ts](file:///C:/SiriusOS/src/stores/useAuthStore.ts), [Router.tsx](file:///C:/SiriusOS/src/app/Router.tsx), [LoginPage.tsx](file:///C:/SiriusOS/src/features/auth/LoginPage.tsx)):** `logout()` locks local state immediately, invokes `useFocusStore.getState().reset()`, retries CSRF fetch once on revocation failure, sets `logoutRevocationPending` with background `retryServerLogout()` recovery, clears expiry timers cleanly, and synchronizes session/lock transitions via `BroadcastChannel('siriusos.auth')` without broadcasting secrets.
- **PDF Viewer Hardening ([PdfViewerModal.tsx](file:///C:/SiriusOS/src/features/library/PdfViewerModal.tsx)):** Sets `enableXfa: false`, `useWorkerFetch: false`, and `maxImageSize: 16 * 1024 * 1024` alongside strict local `ArrayBuffer` loading while preserving client-side rendering (`pdfjs-dist@5.7.284`, where `isEvalSupported` was removed upstream).
- **Rich Text & Custom DB Semantics:** `<details open><summary>`, constrained `<img>` tags, and safe MathML subtrees round-trip consistently through backend [html_sanitizer.py](file:///C:/SiriusOS/backend/app/domains/html_sanitizer.py) and frontend [sanitize.ts](file:///C:/SiriusOS/src/utils/sanitize.ts); `CustomDatabaseProperty` updates preserve intentionally cleared `options: []` via `options is not None`.

The file-storage HTTP client imports six DTOs generated from the exported OpenAPI schema. Run `python scripts/generate_storage_types.py --check` at the repository root to detect drift, or run the generator without the flag after an intentional schema change. The workspace provider continues to use IndexedDB.
