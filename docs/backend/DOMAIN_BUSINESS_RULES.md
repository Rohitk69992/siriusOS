# SiriusOS — Domain Business Rules & Algorithms (Phase 2.3)

## 1. Knowledge Vault, URL Deduplication & Inbox

- **URL Normalization & Deduplication ([shared.py](../../backend/app/domains/shared.py)):**
  - Rejects `javascript:`, `data:`, `vbscript:`, `file:`, and `about:` schemes (`422`); automatically upgrades bare domains (`example.com/path` -> `https://example.com/path`).
  - Strips `www.`, tracking query parameters (`utm_*`, `fbclid`, `gclid`, `mc_cid`, `mc_eid`, `igshid`), and YouTube `si` tracking params; folds `youtu.be/<id>` to `https://youtube.com/watch?v=<id>`.
  - Enforces case-safe active uniqueness via PostgreSQL partial unique index `uq_resources_active_normalized_url` (`WHERE deleted_at IS NULL`) guarded by advisory lock `resource:urls`.
  - Soft-deleted duplicate URLs do NOT block new saves; restoring a trashed Resource fails with `409 Conflict` (`restore_url_conflict`) if an active Resource already owns the normalized URL.
- **Deterministic Classification (`/resources/classify-url`):** Infers `sourcePlatform` (`youtube`, `github`, `arxiv`, `linkedin`, `medium`, `substack`, `docs`, `web`), `contentType`, and `suggestedTitle` locally without external network requests.
- **Inbox Transactional Conversion ([knowledge_service.py](../../backend/app/domains/knowledge_service.py)):** Atomically converts an `unprocessed` `InboxItem` into a `resource`, `note`, or `task`, setting `status = 'processed'`, `convertedEntityType`, and `convertedEntityId`. Concurrent double conversions are serialized via `inbox:convert:<id>` yielding `201` for the winner and `409 Conflict` for the duplicate.

## 2. Notes, Revisions & Knowledge Graph

- **Non-Destructive Revision History ([notes_service.py](../../backend/app/domains/notes_service.py)):** Before restoring a historical `NoteRevision`, the service persists an automatic safety snapshot (`"Before restoring revision..."`) of the current note state, preserves `id`, updates sanitized `contentHtml` + `plainText`, recomputes wiki-links (`data-note-id`), and lets PostgreSQL update `search_vector` + bump `version`.
- **Hierarchy Cycle Prevention:** Collections, Notes, and Goals check ancestor reachability under advisory hierarchy locks prior to flushing parent links (`422` on cycle).
- **Knowledge Graph ([graph_service.py](../../backend/app/domains/graph_service.py)):** Aggregates active structural links (`NoteLink`, `Task -> Project/Goal/LearningTopic`) and manual `EntityRelation` edges across `note`, `resource`, `project`, `task`, `goal`, `learning_topic`, and `attachment`, bounded by `depth` (`1..3`) and `limit` (`<= 500`).

## 3. Tasks, Recurrence, Projects, Goals & Unified Agenda

- **Task Recurrence ([recurrence_service.py](../../backend/app/domains/recurrence_service.py)):** Matches `src/utils/recurrence.ts` (`evaluateRecurringTasks`):
  - Only recurring templates with `status = 'done'` generate subsequent occurrences (`daily`, `weekly` with `daysOfWeek` Sunday=0..Saturday=6 mapping, `monthly` with end-of-month clamping).
  - Bounded catch-up (`<= 31` iterations per template per check) up to `referenceDate` (default owner timezone today) and `endDate`.
  - Deduplicates against existing `(title, dueDate/scheduledDate)` and updates `recurrence.lastGeneratedDate` atomically under advisory lock `recurrence:tasks`.
- **Progress Modes ([execution_service.py](../../backend/app/domains/execution_service.py), [planning_service.py](../../backend/app/domains/planning_service.py)):**
  - Projects support `tasks` (completed/total active tasks), `milestones`, and `manual` (`0..100` clamped).
  - Goals support `tasks` (tasks linked directly via `goalId` OR via linked `projectIds`, falling back to linked project averages when no direct tasks exist), `milestones`, and `manual`.
- **Calendar & Unified Agenda:** Calendar events enforce `endTime >= startTime` on a single calendar day. `GET /api/v1/calendar/agenda` aggregates 6 active sources across at most 93 days: `calendar_event`, `task`, `project_milestone`, `project_deadline`, `goal_deadline`, and `revision`.

## 4. Learning OS, Revision Centre & Custom Databases

- **Learning Hierarchy Preserving Revision History ([learning_service.py](../../backend/app/domains/learning_service.py)):** Replacing nested `modules` via `PATCH /learning/tracks/{id}` updates existing topics in place (even across module moves), preserving `learning_revision_attempts` and `learning_sessions`, while purging removed topic IDs from `workspace_entities`. Prerequisite DAG updates serialize via `dag:learning_track_prereqs`.
- **Spaced Repetition Engine (`POST /revisions/{topicId}/attempts`):** Uses owner `WorkspacePreferences.revisionIntervalsDays` (default `[1, 3, 7, 14, 30]`):
  - `confidence >= 4`: advances to the smallest interval strictly greater than `currentInterval` (capped at max interval).
  - `confidence == 3`: repeats `currentInterval`.
  - `confidence <= 2`: resets to `intervals[0]`.
  - Appends `LearningRevisionAttempt`, updates `nextRevisionDate`, and logs activity atomically.
- **Custom Databases ([database_service.py](../../backend/app/domains/database_service.py)):** Enforces strict typed cell mapping across all 11 types (`text`, `long_text`, `number`, `date`, `checkbox`, `select`, `multi_select`, `url`, `status`, `relation`, `file`) matching `sirius_validate_custom_db_cell_value()`. Schema property type conversions default to `conversionPolicy="strict"` (`409 Conflict` if any existing cell would lose data); `conversionPolicy="clear_incompatible"` safely clears incompatible rows and converts compatible values (`number -> text`, `date -> text`, `checkbox -> text`, `url -> text`) atomically under parent `custom_databases` `FOR UPDATE` lock.

## 5. Workspace Lifecycle, Trash, Search & Imports/Exports

- **Global Search ([insights_service.py](../../backend/app/domains/insights_service.py)):** Combines PostgreSQL GIN FTS (`to_tsvector('english', ...)` / `plainto_tsquery`) + `ILIKE` across all active non-deleted tables (including `CustomDatabaseRecordValue.value_text`), omitting soft-deleted entities and stripping raw HTML from snippets.
- **Trash & Permanent Purge ([lifecycle_service.py](../../backend/app/domains/lifecycle_service.py)):** Restore validates active URL conflicts (`409`) and clears dangling trashed parent FKs (`adjustedFields`). Permanent deletion requires `deleted_at IS NOT NULL`, purges child `learning_topic` registry rows before removing a `learning_track` (leaving zero orphan `workspace_entities`), refuses `attachment` purge with `409` (`attachment_binary_cleanup_deferred`), and `POST /trash/empty` skips attachments while reporting `skippedAttachmentsCount`.
