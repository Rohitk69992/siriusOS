# SiriusOS — IndexedDB / ZIP Backup to PostgreSQL Migration Mapping

## Phase 2.4 update

Future imports must resolve local blobs to verified digests, map logical IDs separately and preserve tags, collection and progress. Never infer an import from a matching filename. [Current boundary](FILE_STORAGE_ARCHITECTURE.md).

## Earlier design record

This specification prepares Phase 2.2+ data migration from Phase 1 client-side storage (`siriusos-db` IndexedDB `workspace` + `blobs` stores or exported `.zip` backup archives) into PostgreSQL without data loss or structural breakage.

## 1. Migration Execution Rules (Future Phase 2.2 Importer)
1. **Single Transaction:** Execute snapshot ingestion inside one `transaction_scope(...)` unit of work per archive/snapshot.
2. **Idempotent Key Preservation:** Preserve client UUIDs verbatim for all entities (`id`). Skip prototype-only `isDemo` flags cleanly.
3. **Top-Down Topological Order:**
   1. Register canonical `(id, entity_type)` pairs in `workspace_entities`.
   2. Upsert `tags` (`lower(trim(name))`), then `collections` (parents before children or deferred parent update).
   3. Insert `file_objects` + `attachments` + `attachment_tags`.
   4. Insert `resources` + `resource_tags`, `inbox_items`.
   5. Insert `notes` (parents before children) + `note_revisions` + `note_links` + `note_tags`.
   6. Insert `projects` (`milestones`, `logs`, `experiments`).
   7. Insert `learning_tracks` -> `learning_track_prerequisites` -> `learning_modules` -> `learning_topics` (`activities`, `practice_questions`, `revision_attempts`) -> `learning_sessions`.
   8. Insert `goals` (`milestones`, `goal_projects`, `goal_learning_tracks`).
   9. Insert `tasks` (`subtasks`, `task_dependencies`, `task_tags`), `calendar_events`, `focus_sessions`.
   10. Insert `custom_databases` -> `custom_database_properties` (`property_key` maps template strings like `'p-title'`) -> `custom_database_views` (`view_key`) -> `custom_database_records` -> `custom_database_record_values` (dispatch cell JSON/primitive by declared `property_type` into matching typed column).
   11. Normalize legacy array references (`relatedResourceIds[]`, `relatedNoteIds[]`, `relatedTaskIds[]`, `linkedProjectId`s) into deduplicated `entity_relations` edges.
   12. Sync `workspace_preferences`, `pinned_items`, `review_reflections`, `saved_custom_views`, `activity_records`, and log the import in `workspace_import_logs` / `workspace_backup_metadata`.

## 2. Prototype Metadata Dropped Intentionally
- `WorkspaceMetaRecord.initialized`, `demoCleanupVersion` (frontend IndexedDB flags).
- `Resource.isDemo` (no demo entities ever enter PostgreSQL).
- Transient `localStorage` active timer countdown state and `sessionStorage` Phase 1 unlock flag.
