# SiriusOS — Concurrency, Locking & Idempotency Strategy

## Phase 2.8 integration

The provider serializes writes, uses If-Match on versioned changes and retries a keyed network failure at most once with the original operation key. A 412 stops queued edits to that record until a reload. Preserve drafts for comparison.

## 1. Concurrency Control Model

Because PostgreSQL runs `READ COMMITTED` by default and PL/pgSQL cycle/validation triggers query sibling rows without implicit `FOR SHARE` / `FOR UPDATE`, concurrent requests could experience write skew without explicit serialization. SiriusOS combines three layers inside `transaction_scope` ([shared.py](../../backend/app/domains/shared.py)):

1. **Deterministic Advisory Transaction Locks (`pg_advisory_xact_lock(hashtext(:key))`):**
   - `resource:urls` — serializes active normalized URL deduplication on resource creation, update, Trash restoration, and bulk imports.
   - `hierarchy:collections`, `hierarchy:notes`, `hierarchy:goals` — serializes tree cycle detection before trigger execution.
   - `dag:tasks`, `dag:learning_track_prereqs` — serializes DFS reachability checks before inserting edges.
   - `recurrence:tasks` — serializes `POST /api/v1/tasks/recurrence-check` so concurrent catch-up checks never generate duplicate task occurrences.
   - `pinned:items` — serializes `PinnedItem` mutations and underlying `.pinned` flag sync.
   - `prefs:singleton` — serializes lazy creation/mutation of the singleton `workspace_preferences` row.
   - `inbox:convert:<inbox_id>` — serializes Inbox conversion so concurrent double-clicks allow at most one conversion (`201` vs `409`).
   - `idemp:<scope_key>:<idempotency_key>` — serializes idempotent replays before business execution.

2. **Row-Level `SELECT ... FOR UPDATE` Locks:**
   - Every `PATCH` / `DELETE` / restore / child sub-resource mutation acquires `FOR UPDATE` on the primary entity row first.
   - All Custom Database property, view, record, and single-cell mutations lock the parent `custom_databases` row `FOR UPDATE`, preventing a concurrent property type change from racing a typed cell insert against the `sirius_validate_custom_db_cell_value()` trigger.

3. **Optimistic Concurrency (`ETag` / `If-Match` / `expectedVersion`):**
   - Mutable entities (`collections`, `resources`, `inbox_items`, `notes`, `attachments`, `tasks`, `projects`, `goals`, `calendar_events`, `learning_tracks`, `custom_databases`, `workspace_preferences`) increment `version` atomically via `sirius_set_updated_at_and_version()`.
   - `If-Match` mismatches fail with `412 Precondition Failed`; JSON `expectedVersion` mismatches fail with `409 Conflict`. Both include `ETag: "<current>"` and `currentVersion` for safe refresh-and-retry.

```mermaid
sequenceDiagram
    participant C1 as Client Request A
    participant C2 as Client Request B
    participant API as FastAPI + Domain Service
    participant PG as PostgreSQL (READ COMMITTED)

    C1->>API: PATCH /api/v1/notes/{id} (If-Match: "1")
    C2->>API: PATCH /api/v1/notes/{id} (If-Match: "1")
    API->>PG: BEGIN + SELECT notes FOR UPDATE (A acquires lock)
    API->>PG: BEGIN + SELECT notes FOR UPDATE (B waits)
    Note over API,PG: A verifies version == 1, updates note -> trigger sets version = 2
    PG-->>C1: 200 OK (ETag: "2") + COMMIT
    Note over API,PG: B unblocks, reads version == 2 != If-Match "1"
    PG-->>C2: 412 Precondition Failed (ETag: "2") + ROLLBACK
```

## 2. Database-Backed Idempotency (`api_idempotency_keys`)

- **TTL & Scope:** Configured for **24 hours** (`idempotency_ttl_hours = 24`), scoped strictly per `(scope_key, idempotency_key)` with a canonical SHA-256 `request_hash`.
- **Supported Operations:**
  - `POST /api/v1/resources`
  - `POST /api/v1/inbox/{id}/convert`
  - `POST /api/v1/graph/relations`
  - `POST /api/v1/tasks/recurrence-check`
  - `POST /api/v1/focus/sessions`
  - `POST /api/v1/learning/sessions`
  - `POST /api/v1/revisions/{topicId}/attempts`
  - `POST /api/v1/scratchpad/convert`
  - `POST /api/v1/imports/resources`
  - `POST /api/v1/imports/notes`
- **Replay & Mismatch Semantics:**
  - Matching `request_hash` within TTL replays the persisted JSON response (`200`/`201`) with `X-Idempotent-Replay: true` without re-executing mutations.
  - Conflicting `request_hash` for an active key raises `409 Conflict` (`domain_conflict`).
  - Expired rows are cleaned automatically by `cleanup_security_data` (`audit.py`) and replaced on reuse.

## Phase 2.3.1 Concurrency Hardening Additions

- **Fail-Closed Preconditions (`428` / `422` / `412` / `409`):** Versioned mutations require an optimistic concurrency validator via `check_version_precondition(..., required=True)` (`shared.py`): missing preconditions return HTTP `428` (`PreconditionRequiredError`), mismatched `If-Match` vs. `expectedVersion` returns `422`, stale `If-Match` returns `412`, and stale `expectedVersion` returns `409` (`create_note_revision` intentionally keeps `required=False` when optional).
- **Conditional `DELETE` & Record-Level Coverage:** `CustomDatabaseRecord`, `LearningModule`, `LearningTopic` (backed by Alembic `0005` `version` columns and `trg_*_touch` triggers), and `RevisionSchedule` now participate in optimistic concurrency + `ETag` emission, alongside conditional `DELETE` `If-Match` checks across entity and child resource endpoints.
- **Child-Only Atomic Bumps & Trash Races:** `ensure_version_bumped(db, row, baseline_version=...)` performs `flush + refresh` so child/tag/relation updates still guarantee an exact `+1` parent version increment. Trash restore returns `409 already_restored` when already active and detaches references to still-trashed parents on `attachment`/`inbox`/`task` restores.

## Versioned child and Trash operations

Use the parent ETag for its nested properties, views, project entries and learning items. Revision attempts use the topic version. Use the Trash entry version for restore and purge. The server checks the precondition inside the transaction after locking the row. A successful idempotent replay can return its stored result.
