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


## Route-specific reads

Server queries use route scope and discard inactive snapshots immediately. The shell requests an overview with a 40-row collection window, aggregate counts, recent and pinned candidates and track outlines. Selectors can expand collections and tags. A 42-day revision aggregate supplies the calendar with bounded selected-day and upcoming previews. Dashboard totals come from server counts. A preview length cannot stand in for a total.

| Surface | Read boundary |
| --- | --- |
| Notes | Search and page summaries in groups of 40. Fetch the selected body and backlinks separately. Wiki suggestions use a bounded search. |
| Vault | Search, filters and counts run on the server. Fetch 40 rows per page and open individual details. Explicit exports traverse matching pages. |
| Learning | Keep module order and aggregate progress in the outline. Read 25 topics for the active module or track-wide search. Deep links resolve an individual topic. Check the track version and patch individual entities. |
| Databases | List summaries with row counts. Read 40 records for the selected database. Diff visible records only. A schema edit can return a full database. |
| Compatibility views | Dashboard expands tasks, projects, attachment metadata, events, goals, focus sessions and tracks as needed. Today, revision, skills, tasks, calendar, focus and project detail can still assemble entire topic sets. Project detail can load all notes. Storage and import/export duplicate detection expands resources. |

See dependencies and topicConsumers in src/services/serverWorkspace.ts for exact scope. The full export path retains 200-row snapshot windows with follow-up reads. The client limits parallel requests to six, invalidates after mutations and cancels on session changes. Multi-request reads can span commits. The page walker rejects changed totals or repeated identities. These checks cannot detect every equal-size change. Memory still scales with selector inputs and explicitly exported data.

## Writes and disconnection

The server provider serializes writes. Origin, CSRF and version checks remain mandatory where applicable. Notes retain drafts in memory on failed saves. Session expiry allows the same owner five minutes to recover text without automatic resubmission. Explicit logout clears drafts. Compare the current server record before discarding a stale draft. Copy wanted edits before reloading a conflicted view and reapply them to the current version. There is no automatic merge.

POST imports/batch accepts one kind and 1–100 items. Validation, inserts and the replay receipt share one transaction. Duplicate resource URLs are skipped and identified by zero-based index. Identical batches share a content-derived key within the server retention window, including intentional identical note imports. A replay reports the original result. Split larger inputs explicitly. Each accepted batch commits independently.

Keyed creates allow one immediate network replay. Matching uncertain JSON submissions reuse the key in memory for up to 55 minutes. Check server state before retrying an unkeyed action or leaving the session. Reload, tab loss and expiry can lose this protection. Do not assume an interrupted write failed. There is no durable offline queue or automatic IndexedDB fallback.
