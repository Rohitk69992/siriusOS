# Local full-stack integration

Phase 2.8 engineering uses isolated data. The default remains the browser profile until a separately approved migration and activation. See the [operations guide](LOCAL_FULL_STACK_OPERATIONS.md) and [verification record](PHASE_2_8_REVIEW.md).

## Authority and request flow

```mermaid
flowchart LR
    UI[React workspace] --> Facade[Workspace service]
    Facade -->|legacy| Browser[Original IndexedDB profile]
    Facade -->|server profiles| Client[Session-bound request client]
    Client --> Proxy[Same-origin Vite proxy]
    Proxy --> API[FastAPI owner and mutation guards]
    API --> PG[(Relational PostgreSQL)]
    API --> Files[Private File Vault]
    Admin[Offline migration CLI] --> PG
    Admin --> Files
    Admin --> Recovery[Verified encrypted recovery set]
```

The Vite configuration validates SIRIUSOS_WORKSPACE_MODE. The facade in src/services/workspace.ts selects one service for the lifetime of the build. An API error never selects the browser service. The proxy stamps the configured profile on API requests, including PDF ranges. The browser sends same-origin cookies. The profile header identifies the intended target and grants no identity or mutation rights.

| Profile | Authority | Protection |
| --- | --- | --- |
| legacy | Original browser profile | Version 1 writer, existing FastAPI authentication. A frozen version 2 source rejects version 1 opens. |
| server-test | Disposable PostgreSQL and test vault | Explicit isolated proxy, loopback, database siriusos_test, port 5436, application role and test environment. |
| server-review | Imported state | Requires a completed import and matching review receipt. The client refuses writes. The server allows read requests and sign-in or logout. |
| server | Activated state | Startup verifies the approved snapshot and activation receipt against database, owner, schema and vault identity. |

An assigned target refuses startup in legacy or server-test mode. Imported source identity is a deterministic run UUID. The workspace import log stores its reconciliation fingerprint in notes and its authority receipt in source_name. A receipt does not replace the owner session. A restored copy at a different location will need independent validation and reassignment before serving. No automatic switchback is provided.

## Frontend and backend traceability

All paths below use /api/v1. Reads also use the workspace snapshot unless indicated. The generated field allowlist removes read-only properties before writes. Generate it with python scripts/generate_workspace_fields.py after exporting OpenAPI. It validates field selection only. The server validates values.

| Surface | Read and write paths | Integration evidence |
| --- | --- | --- |
| Unlock, expiry, lock | auth/status, auth/csrf, auth/unlock, auth/logout | Real Chromium credentials in disposable profiles. Session changes abort requests and clear query, UI and draft state. |
| Notes and links | notes, notes/{id}, nested revision options | Tiptap, wiki links, backlinks and reload. Explicit lock clears unsent text. Expiry allows the same owner five minutes to recover text in this tab after sign-in. Recovery never automatically submits changes. |
| Vault, tags, collections | resources, tags, collections | URL normalization, editing, favorites, trash and restore. Simulated metadata lookup hidden in server mode. |
| Inbox | inbox, inbox/{id}/convert | Atomic conversion on the backend. Existing browser-only conversions remain isolated. |
| Library | attachments/upload, attachments/{id}, content and download subresources | Multipart uploads, authenticated PDF.js reads, progress, downloads and byte comparison. |
| Tasks and projects | tasks, tasks/recurrence-check, projects | Creation, Kanban movement, completion and dashboard counts. Recurrence runs once at startup outside read-only review. |
| Planning | goals, calendar/events, focus/sessions | Browser provider creation and independent snapshot readback. |
| Learning, skills and revision | learning/tracks, learning/tracks/{id}/topics, learning/sessions, revisions/{id}/attempts | Outlines with totals, paged hydration, study session and reload. Skills and queue views derive from server data. |
| Databases | databases and nested records | Browser readback of 11 property types, including zero, false, lists, dates, relations and files. |
| Graph and search | graph, search | Bounded server graph and command palette. Entity navigation uses existing UI routes. |
| Dashboard, analytics, favorites, activity | workspace/snapshot, preferences, activity/events, saved-views | Existing selectors compute views from server records. Dedicated aggregate endpoints are separate from these selectors. |
| Trash | trash, trash/{type}/{id}, restore and empty operations | Server versions used on restore. File cleanup requires separate confirmation. |
| Storage and backups | attachments/storage, backup/status | Read-only diagnostics. Backup creation, recovery, retention and import approval stay outside the UI. |

## Consistency and limits

The shared client supplies CSRF on mutations, If-Match for versioned writes, operation keys on selected creates and request cancellation on session changes. The provider serializes writes and reconciles mutation results into an in-memory snapshot. A stale version stops queued writes for that entity until reload. Save errors and network ambiguity require checking the server before retry. A network failure permits one immediate replay for a keyed operation with the original body, session and key. A new manual submission generates a new key. There is no durable offline write queue. Bulk imports issue individual calls and can partially succeed.

A snapshot asks for up to 200 entries per collection. Truncated collections expand through list endpoints. Large notes and database lists still need detail reads. Learning outlines retain module order, prerequisites and totals. The application displays the outline while 100-topic pages load, verifies cardinality, unique topic IDs and module ownership, then enables editing. Page order is module ID, sort order and topic ID within the track. The existing full track response remains the default API behavior. Cross-page reads do not share a database snapshot. The client still assembles all topics for existing cross-module selectors. This limits startup and memory scalability.
