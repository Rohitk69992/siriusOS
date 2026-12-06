# SiriusOS — Proposed Future Backend API Contracts (Phase 2)

> **Status:** Proposed contract specification only. No backend endpoints exist in Phase 1.

When Phase 2 (FastAPI + PostgreSQL + Object Storage) is approved, `MockWorkspaceService` can be swapped for `ApiWorkspaceService` implementing `WorkspaceServiceContract` (`src/types/services.ts`):

## 1. Authentication & Sessions
- `POST /api/v1/auth/unlock` — Verify owner password via Argon2id, issue HTTP-only signed session cookie.
- `POST /api/v1/auth/logout` — Revoke current session.
- `GET /api/v1/auth/sessions` — List active devices and login history.
- `POST /api/v1/auth/password` — Rotate owner password.

## 2. Workspace Sync & Bootstrap
- `GET /api/v1/workspace/snapshot` — Fetch hydrated snapshot for authenticated owner.
- `PATCH /api/v1/preferences` — Persist `WorkspacePreferences`.
- `POST /api/v1/backup/export` / `POST /api/v1/backup/restore` — Server-side ZIP backup import/export matching Manifest Format v1.

## 3. Core CRUD Endpoints (UUID-keyed)
- `/api/v1/inbox`, `/api/v1/resources`, `/api/v1/collections`, `/api/v1/tags`
- `/api/v1/notes` (with revision snapshots under `/api/v1/notes/{id}/revisions`)
- `/api/v1/attachments` (multipart upload to S3-compatible / local volume + `GET /api/v1/attachments/{id}/content`)
- `/api/v1/tasks`, `/api/v1/projects`, `/api/v1/goals`, `/api/v1/calendar-events`
- `/api/v1/learning/tracks`, `/api/v1/learning/sessions`, `/api/v1/focus-sessions`
- `/api/v1/databases`
- `/api/v1/trash/restore`, `/api/v1/trash/empty`

## 4. Future URL Metadata Enrichment
- `POST /api/v1/resources/metadata` — Server-side safe fetch (SSRF-guarded) replacing Phase 1 `fetchSimulatedLinkMetadata`.
