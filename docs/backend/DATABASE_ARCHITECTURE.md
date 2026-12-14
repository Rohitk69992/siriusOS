# SiriusOS — PostgreSQL Database Architecture (Phase 2.1)

## Phase 2.8 integration

Integration uses the existing 0006 schema. The import log records the deterministic source run, reconciliation fingerprint and authority receipt. A changed owner, database identity or vault invalidates the receipt. See [local operations](LOCAL_FULL_STACK_OPERATIONS.md).

## Phase 2.4 update

Revision 0006 adds reservation and quarantine records and extends file object lifecycle tracking. The 57 mapped tables contain metadata. Binary bytes live outside PostgreSQL. See [storage architecture](FILE_STORAGE_ARCHITECTURE.md).

## Earlier design record

## 1. Architecture Summary

SiriusOS Phase 2.1 replaces client-only prototype storage (`IndexedDB` JSON snapshot + binary `blobs` store) with a strictly normalized, self-managed **PostgreSQL 18.4** relational persistence foundation under `backend/`.

Key architectural properties:
- **Zero Pre-Seeded Data:** Initialized databases contain all 52 domain tables and `alembic_version`, with `0` domain rows and no default owner account or demonstration content.
- **Native PostgreSQL Typing:** Uses `UUID` primary keys (`gen_random_uuid()`), `TIMESTAMPTZ` timestamps (`UTC`), `DATE`/`TIME` for date-only planning and event slots, `NUMERIC(5,2)` for fractional progress, `BOOLEAN` flags, `TSVECTOR` generated FTS search vectors, and constrained `JSONB` for extensible UI preferences and recurrence/view structures.
- **Cross-Module Referential Integrity:** Combines strict foreign keys, typed M:N junctions, and a composite unique `workspace_entities(id, entity_type)` registry so polymorphic links (Graph `entity_relations`, `calendar_events`, `pinned_items`, `inbox_items`, and Custom Database `relation` cells) have true database-level foreign-key validation.
- **Database-Enforced Invariants:** Check constraints, partial unique indexes, composite foreign keys, and PL/pgSQL triggers enforce invariants independently of application code.

---

## 2. Subsystem Decomposition (52 Domain Tables)

| Domain Subsystem | Table Count | Tables |
|---|---|---|
| **Identity & Security Foundation** | 4 | `owners`, `owner_sessions`, `login_attempts`, `security_events` |
| **Workspace Core, Audit & Polymorphic Graph** | 9 | `workspace_entities`, `workspace_preferences`, `pinned_items`, `review_reflections`, `saved_custom_views`, `activity_records`, `workspace_import_logs`, `workspace_backup_metadata`, `entity_relations` |
| **Knowledge Vault & Inbox** | 5 | `collections`, `tags`, `resources`, `resource_tags`, `inbox_items` |
| **Notes & Wiki Knowledge** | 4 | `notes`, `note_revisions`, `note_links`, `note_tags` |
| **Digital Library & Physical Storage** | 3 | `file_objects`, `attachments`, `attachment_tags` |
| **Execution (Projects & Tasks)** | 8 | `projects`, `project_milestones`, `project_logs`, `project_experiments`, `tasks`, `task_subtasks`, `task_dependencies`, `task_tags` |
| **Learning OS & Spaced Repetition** | 8 | `learning_tracks`, `learning_track_prerequisites`, `learning_modules`, `learning_topics`, `learning_activities`, `learning_practice_questions`, `learning_revision_attempts`, `learning_sessions` |
| **Planning & Focus** | 6 | `goals`, `goal_milestones`, `goal_projects`, `goal_learning_tracks`, `calendar_events`, `focus_sessions` |
| **Custom Databases (Metadata + Typed EAV)** | 5 | `custom_databases`, `custom_database_properties`, `custom_database_views`, `custom_database_records`, `custom_database_record_values` |

*Plus Alembic metadata table `alembic_version`.*

---

## 3. Database Integrity & Automation Mechanisms

### 3.1 PostgreSQL Naming Convention
All constraints and indexes follow `POSTGRES_NAMING_CONVENTION` in `backend/app/database/base.py`:
- Primary keys: `pk_%(table_name)s`
- Foreign keys: `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s` (plus explicit composite FK names)
- Unique constraints: `uq_%(table_name)s_%(column_0_N_name)s`
- Check constraints: `ck_%(table_name)s_%(constraint_name)s`
- Indexes: `ix_%(table_name)s_%(column_0_label)s`

### 3.2 PL/pgSQL Trigger Layer (Installed via Alembic Revision `0001`)
1. `sirius_set_updated_at()` (`BEFORE UPDATE`) — maintains `updated_at := now()` on mutable tables without optimistic versioning (`custom_database_records`, `learning_modules`, `learning_sessions`, `learning_topics`, `owners`, `review_reflections`, `saved_custom_views`, `tags`).
2. `sirius_set_updated_at_and_version()` (`BEFORE UPDATE`) — atomically advances `updated_at := now()` and increments optimistic concurrency `version := OLD.version + 1` on `attachments`, `calendar_events`, `collections`, `custom_databases`, `goals`, `inbox_items`, `learning_tracks`, `notes`, `projects`, `resources`, `tasks`, and `workspace_preferences`.
3. `sirius_prevent_hierarchy_cycle(parent_col)` (`BEFORE INSERT OR UPDATE`) — recursive CTE ancestor check (depth bounded to 128) blocking self-parenting and arbitrary multi-hop cycles on `collections(parent_id)`, `notes(parent_id)`, and `goals(parent_goal_id)`.
4. `sirius_prevent_dag_cycle(src_col, dst_col)` (`BEFORE INSERT OR UPDATE`) — recursive path-tracked reachability check blocking dependency cycles on `task_dependencies(task_id, depends_on_task_id)` and `learning_track_prerequisites(track_id, prerequisite_track_id)`.
5. `sirius_validate_custom_db_cell_value()` (`BEFORE INSERT OR UPDATE` on `custom_database_record_values`) — ensures at most one typed value slot is populated and strictly matches the declared `property_type` (`text`, `long_text`, `select`, `status`, `url`, `number`, `date`, `checkbox`, `multi_select`, `relation`, `file`), including `http(s)://` validation for `url`, JSON array validation for `multi_select`, and `relation_target` singular type agreement.

### 3.3 Soft Deletion, Archival & `ON DELETE` Semantics
- Recoverable Trash (`deleted_at TIMESTAMPTZ`) and Archive (`archived_at TIMESTAMPTZ`) mirror SiriusOS frontend visibility filters cleanly.
- Partial unique index `uq_resources_active_normalized_url` guarantees unique `normalized_url` across active/archived resources while permitting re-capture once soft-deleted.
- `attachments.file_object_id` uses `ON DELETE RESTRICT` so physical binary metadata cannot be purged while logical attachments point to it.
- Owned structural sub-entities (`task_subtasks`, `note_revisions`, `learning_modules`, `learning_topics`, `project_milestones`, `goal_milestones`, `custom_database_*`) cascade on physical purge; optional associations use `ON DELETE SET NULL`.

### 3.4 Full-Text Search Foundation
`notes.search_vector` is declared as a PostgreSQL generated stored `TSVECTOR` column combining `title` and `plain_text` (`to_tsvector('english', coalesce(title, '') || ' ' || coalesce(plain_text, ''))`), indexed via GIN (`ix_notes_search_vector_gin`).

### 3.5 Connectivity & Transaction Architecture
`backend/app/database/session.py` configures SQLAlchemy 2.x synchronous connection pools (`create_postgres_engine`, `create_session_factory`) using `psycopg` v3 (`postgresql+psycopg://`), `pool_pre_ping=True`, and `transaction_scope` context-managed commit/rollback boundaries for atomic multi-table operations.

Phase 2.6 retained the schema, transaction boundaries and pool limits. The [performance review](PHASE_2_6_REVIEW.md) explains how page selection, array predicates and aggregate queries reduce application work.

Phase 2.7 builds logical `pg_dump -Fc` capture, role/grant documentation (`metadata/roles.json`), and isolated 57-table reconciliation atop this schema; see [`BACKUP_ARCHITECTURE.md`](BACKUP_ARCHITECTURE.md) and [`BACKUP_FORMAT_AND_SECURITY.md`](BACKUP_FORMAT_AND_SECURITY.md).
