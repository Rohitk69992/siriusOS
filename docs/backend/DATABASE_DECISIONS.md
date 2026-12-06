# SiriusOS — PostgreSQL Database Architecture Decisions (Phase 2.1)

This document records the core relational architecture decisions derived from auditing the SiriusOS Phase 1 frontend (`src/types/`, `src/storage/`, `src/services/mock/`).

## ADR-01: Dedicated Local Self-Managed PostgreSQL 18.4 Cluster
- **Context:** The workstation has pre-existing PostgreSQL 14 (`5432`) and PostgreSQL 18 (`5433`) system services alongside native PostgreSQL 18.4 binaries (`initdb`, `pg_ctl`, `psql`, `pg_dump`), and no Docker Engine CLI.
- **Decision:** Run dedicated user-owned PostgreSQL 18.4 instances bound exclusively to `127.0.0.1` (`listen_addresses = '127.0.0.1'`) on non-conflicting local ports (default `5435` for dev, `5436` for isolated tests) using `scram-sha-256` authentication, plus an optional `infrastructure/docker-compose.yml` for containerized Linux/team portability.
- **Consequences:** Existing OS PostgreSQL services and databases remain untouched; tests destroy/reset only the isolated test cluster cleanly.

## ADR-02: Native PostgreSQL `UUID` Keys + Key Mapping for Legacy String IDs
- **Context:** All `generateId()` workspace records use RFC 4122 UUID strings. However, `DatabaseTemplates.ts` and `DatabasesPage.tsx` assign short string identifiers (`'p-title'`, `'col-name'`, `'v-table'`) to `DatabaseProperty.id` and `DatabaseViewConfig.id`, and bulk import activity logs write `'import'` to `ActivityRecord.entityId`.
- **Decision:** All primary tables use native PostgreSQL `UUID` primary keys. `custom_database_properties` and `custom_database_views` add `property_key` / `view_key` (`TEXT`, unique per database) to preserve string template keys without breaking UUID typing; `activity_records.entity_id` uses `TEXT`.
- **Trade-offs:** Preserves UUIDs during ZIP migration verbatim while accommodating template property keys cleanly.

## ADR-03: Hybrid Cross-Module Referential Integrity (`workspace_entities` Registry + Typed Junctions)
- **Context:** SiriusOS links entities both strictly within modules (tasks to projects/goals/topics, parent/child collections, notes, goals) and polymorphically across modules (`CalendarEvent.linkedEntity`, `PinnedItem`, `InboxItem.convertedTo`, `CustomDatabase` `relation` cells, cross-module associations).
- **Decision:**
  1. Direct foreign keys & typed junction tables for intra-domain or hierarchical relations (`note_links`, `task_dependencies`, `goal_projects`, `goal_learning_tracks`, `learning_track_prerequisites`, tag junctions).
  2. A lightweight `workspace_entities(id, entity_type)` composite-unique registry keyed identically to each domain entity's `(id, entity_type)` so polymorphic foreign keys (`calendar_events`, `pinned_items`, `inbox_items`, `entity_relations`, `custom_database_record_values`) have **true PostgreSQL foreign-key enforcement** preventing dangling targets.
- **Rejected Alternative:** Unconstrained `(target_type, target_id)` columns without foreign keys (risks dangling references) or creating 14+ identical pair junction tables across every entity combination.

## ADR-04: Rich Note Body Representation (`content_html`, `content_json`, `plain_text`, `tsvector`)
- **Context:** Phase 1 `NoteEditor.tsx` persists sanitized HTML (`contentHtml`) with Tiptap attributes (`data-note-id`, `data-wiki-link`, `data-latex`, tables, details) plus derived `plainText`.
- **Decision:** Persist `content_html TEXT NOT NULL` alongside nullable `content_json JSONB` (for forward-compatible ProseMirror JSON adoption), derived `plain_text TEXT`, and a stored generated column `search_vector TSVECTOR` indexed via GIN.

## ADR-05: Custom Databases via Metadata + Composite-Scoped Typed EAV
- **Context:** Owners create dynamic schemas (`11` property types including relations and files) across Table, Gallery, and Board views without writing SQL.
- **Decision:** Model `custom_databases`, `custom_database_properties`, `custom_database_views`, `custom_database_records`, and `custom_database_record_values`. Composite foreign keys `(record_id, database_id)` and `(property_id, database_id)` enforce that values only connect records and properties from the same database; a `BEFORE INSERT OR UPDATE` trigger rejects mismatched value slots against declared `property_type`.
- **Rejected Alternative:** Dynamically executing `CREATE TABLE` per user database (migration/permission hazard) or unconstrained single-column JSONB records (no relational integrity on `relation` or `file` links).

## ADR-06: Single-Owner Constraint Strategy & Singleton Preferences
- **Context:** SiriusOS serves a single owner; authentication UI exists only as a Phase 1 mock gate.
- **Decision:** Enforce at most one active owner via `owners.is_singleton BOOLEAN CHECK (is_singleton = TRUE) UNIQUE` and a matching `workspace_preferences` singleton row. Domain tables omit redundant per-row `owner_id` multi-tenancy columns while keeping `owner_sessions`, `login_attempts`, and `security_events` ready for Phase 2.2 authentication. Zero default owner account or password is created at initialization.

## ADR-07: Constrained JSONB Usage & Optimistic Concurrency
- **Decision:** Restrict `JSONB` strictly to structural documents and flexible settings (`content_json`, `recurrence_config`, `saved_custom_views.filters`, `custom_database_properties.options_json`, `custom_database_record_values.value_json`, widget/shortcut maps on `workspace_preferences`, `security_events.details`). Mutable workspace tables include an integer `version` column (`>= 1`) and `updated_at` timestamp trigger to support future optimistic concurrency control (`IF version = expected_version`).

## ADR-08: Synchronous SQLAlchemy 2.x + `psycopg` v3 Pool Architecture
- **Context:** SQLAlchemy 2.x with `psycopg` (v3 binary/C driver) supports both synchronous engines (`postgresql+psycopg://`) cleanly in CLI tools, Alembic, and Pytest, and trivially supports async (`psycopg` shares one driver dependency across sync and `postgresql+psycopg_async://` when FastAPI async endpoints are added later if desired).
- **Decision:** Use one SQLAlchemy 2.x engine factory (`postgresql+psycopg://`) configured from validated environment variables (`SIRIUSOS_DB_*`), paired with explicit transaction helpers (`transaction_scope`) so multi-table writes (such as registering `workspace_entities` + domain rows or `file_objects` + `attachments`) commit or roll back atomically.

## ADR-09: Soft Deletion, Archival & `ON DELETE` Policy
- **Decision:** `deleted_at TIMESTAMPTZ` models recoverable Trash; `archived_at TIMESTAMPTZ` models archival separately (matching React filters). Normal user deletion updates `deleted_at` without cascading hard deletes. Structural children (`task_subtasks`, `note_revisions`, `learning_modules`, `learning_topics`, `project_milestones`, `custom_database_record_values`) use `ON DELETE CASCADE` on physical purge; cross-references (`tasks.project_id`, `resources.collection_id`, parent hierarchy links, `calendar_events` links) use `ON DELETE SET NULL`; `attachments.file_object_id` uses `ON DELETE RESTRICT` so physical storage metadata cannot be orphaned silently. Active resource URL uniqueness is enforced via partial index `WHERE deleted_at IS NULL`.
