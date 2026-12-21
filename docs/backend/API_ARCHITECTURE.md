# SiriusOS — Phase 2.3 Backend REST API Architecture

## 1. Architectural Layering

SiriusOS implements a clean, single-owner modular FastAPI + SQLAlchemy 2.0 + PostgreSQL 18.4 backend designed for strict transactional consistency, fail-closed security boundaries, and frontend contract parity without sacrificing simplicity.

```mermaid
flowchart TB
    Client["Client (Browser / API Consumer)"]
    subgraph ASGI["FastAPI ASGI Layer (main.py)"]
        CORS["CORS Middleware"]
        SecMw["Security Headers + Body Size Cap Middleware"]
        ExH["RFC 9457 Exception Handlers"]
    end
    subgraph Routing["API Routing & Guards (api/v1/)"]
        Public["Public Auth/Health Allowlist (6 endpoints)"]
        OwnerDep["require_api_owner (Cookie Session Auth)"]
        MutDep["require_api_mutation (Origin + X-CSRF-Token + application/json)"]
        Routers["Domain Routers (18 router modules)"]
    end
    subgraph Domain["Domain Services & Helpers (domains/)"]
        Shared["shared.py (URL norm, locks, idempotency, entity registry)"]
        Sanitizer["html_sanitizer.py (34-tag XSS sanitizer + plainText)"]
        Rel["relationships.py (Tags, EntityRelations, NoteLinks, Pins)"]
        Services["Domain Services (knowledge, notes, graph, library, execution, recurrence, planning, learning, database, workspace, insights, lifecycle)"]
    end
    subgraph DB["PostgreSQL 18.4 Layer (siriusos_app DML Role)"]
        ORM["SQLAlchemy 2.0 Synchronous Session (AnyIO threadpool)"]
        PG["55 Physical Tables, GIN FTS, Partial Unique Indexes, PL/pgSQL Triggers"]
    end

    Client --> CORS --> SecMw --> Routing
    Routing --> ExH
    Public --> Services
    OwnerDep --> MutDep --> Routers --> Services
    Services --> Shared
    Services --> Sanitizer
    Services --> Rel
    Services --> ORM --> PG
```

## 2. Synchronous Threadpool Execution & Transaction Boundaries

- **Session Driver:** PostgreSQL connections use synchronous `psycopg` (`postgresql+psycopg://...`) via `siriusos_app` (least-privilege DML-only role, blocked from `CREATE`, `ALTER`, `DROP`, and `TRUNCATE`).
- **Threadpool Isolation:** All `/api/v1` endpoints are written as synchronous `def` handlers so FastAPI dispatches them via AnyIO's worker threadpool rather than blocking the ASGI event loop.
- **Single Transaction per Operation:** Every domain operation runs inside `transaction_scope(session_factory)` ([session.py](../../backend/app/database/session.py)):
  - Commits cleanly on return, flushing ORM state, triggers, activity logs, and idempotency keys atomically.
  - Rolls back cleanly on any unhandled exception or validation error (`DomainValidationError`, `DomainConflictError`, `VersionConflictError`, `IntegrityError`), guaranteeing zero partial mutations or orphaned `workspace_entities` rows.

## 3. Code & Module Organization

| Layer | Module Paths | Responsibility |
|---|---|---|
| Application Entry | `backend/app/main.py` | ASGI factory, middleware stack, CORS, body size ceilings, structured logging, error handlers, mounting auth & `api_v1_router`. |
| Configuration & Exceptions | `backend/app/core/config.py`, `exceptions.py`, `logging.py` | Typed settings (`Environment` fail-closed rules), RFC 9457 JSON builder, API & security structured loggers. |
| Auth Subsystem (2.2 / 2.2.1) | `backend/app/auth/*`, `backend/app/cli/owner_admin.py` | Argon2id verification, opaque SHA-256 sessions, HMAC CSRF, persistent rate limits, bootstrap token initialization. |
| Pydantic Contracts | `backend/app/schemas/{common,knowledge,notes_library,execution,planning,learning_databases,workspace_lifecycle}.py` | Strict `extra="forbid"` request validation, `camelCase` aliasing via `CamelModel` / `CamelResponseModel`, explicit `interactive3d` alias. |
| Domain Services | `backend/app/domains/*.py` | Business workflows, advisory locks, cycle/DAG prevention, spaced repetition, typed custom DB cells, sanitized FTS search, Trash/Import/Export lifecycle. |
| REST Routers | `backend/app/api/v1/*.py`, `router.py`, `deps.py` | OpenAPI endpoints, `ETag` formatting, `If-Match` parsing, `Idempotency-Key` header extraction, bounded pagination. |
| Schema & Migrations | `backend/app/models/*.py`, `backend/alembic/versions/0001..0004` | 55 domain tables, partial URL unique index, GIN `search_vector`, 5 PL/pgSQL functions & triggers. |

## 4. Phase Boundaries & Deferred Capabilities

- **Deferred to Phase 2.4 (Binary Object Storage & External Scraping):**
  - `POST /api/v1/attachments/upload` and `GET /api/v1/attachments/{id}/content` intentionally fail closed with HTTP `501 Not Implemented` (`DeferredFeatureError`).
  - `DELETE /api/v1/trash/attachment/{id}` refuses with `409 Conflict` (`attachment_binary_cleanup_deferred`), and `POST /api/v1/trash/empty` skips trashed attachments while reporting `skippedAttachmentsCount`.
  - No unrequested external HTTP fetching or SSRF HTML scraping occurs (`classify-url` is strictly deterministic locally).
- **Deferred to Phase 2.5 (Frontend IndexedDB Migration):**
  - Frontend `src/` stays decoupled on `MockWorkspaceService` / IndexedDB (`POST /api/v1/migration/indexeddb` returns `501`).
- **Deferred to Phase 2.7 (Encrypted ZIP Backups):**
  - `POST /api/v1/backup/export` and `POST /api/v1/backup/restore` return `501`.
  - `/exports/resources` and `/exports/notes` explicitly return metadata-only exports (`isFullBackup: false`, `X-Export-Scope: metadata-only`).
  - Destructive `resetWorkspace()` has no API endpoint by design.
