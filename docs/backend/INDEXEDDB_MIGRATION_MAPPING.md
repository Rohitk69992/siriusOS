# SiriusOS — IndexedDB / ZIP Backup to PostgreSQL Migration Mapping

## Phase 2.5 source field inventory

The table lists persisted TypeScript properties and their owning destination. Scalar names convert from camelCase to snake_case. BaseEntity adds id, createdAt, updatedAt, archivedAt and deletedAt. A true isDemo flag blocks import for review. The archive preserves raw source values. The graph planner maps nested collections, association lists and field aliases before insertion. This inventory describes mapping intent. The [verification report](MIGRATION_TESTING_REPORT.md) identifies the cases exercised.

| Source | Owning table | Fields |
|---|---|---|
| InboxItem | inbox_items | BaseEntity, kind, title, content, url, sourcePlatform, status, attachmentId, convertedTo |
| Resource | resources | BaseEntity, title, url, normalizedUrl, contentType, sourcePlatform, description, personalNotes, keyTakeaways, reasonForSaving, collectionId, tagIds, priority, status, estimatedMinutes, lastOpenedAt, favorite, pinned, relatedNoteIds, relatedTaskIds, relatedProjectIds, relatedTopicIds, attachmentIds |
| Collection | collections | BaseEntity, name, description, icon, color, parentId, favorite, sortOrder |
| Tag | tags | id, name, color, createdAt, updatedAt, isDemo |
| NoteRevision | note_revisions | id, timestamp, summary, title, contentHtml |
| Note | notes | BaseEntity, title, contentHtml, plainText, parentId, sortOrder, icon, collectionId, tagIds, linkedNoteIds, linkedResourceIds, linkedProjectIds, linkedTopicIds, attachmentIds, revisions, favorite, pinned, lastOpenedAt |
| Attachment | attachments | BaseEntity, name, originalName, mimeType, sizeBytes, fileKind, contentHash, collectionId, tagIds, lastReadPage, totalPages, readingProgressPct, extractedTextSnippet, favorite, lastOpenedAt |
| Subtask | task_subtasks | id, title, completed |
| Task | tasks | BaseEntity, title, description, status, priority, dueDate, scheduledDate, completedAt, estimatedMinutes, actualMinutes, subtasks, dependencyIds, projectId, goalId, learningTopicId, resourceIds, noteIds, tagIds, recurrence, pinnedToday, sortOrder |
| ProjectLogEntry | project_logs | id, timestamp, title, content |
| ProjectExperiment | project_experiments | id, title, hypothesis, outcome, status, createdAt |
| Project | projects | BaseEntity, name, category, description, objective, status, startDate, targetDate, progressMode, manualProgressPct, milestones, resourceIds, noteIds, attachmentIds, logs, experiments, favorite, pinned |
| LearningActivity | learning_activities | id, title, kind, completed, resourceId, noteId, estimatedMinutes |
| PracticeQuestion | learning_practice_questions | id, prompt, answer, difficulty |
| RevisionAttempt | learning_revision_attempts | id, timestamp, confidence, notes, nextDate |
| LearningTopic | learning_topics | id, trackId, moduleId, title, description, completed, competencyLevel, resourceIds, noteIds, activities, nextRevisionDate, revisionIntervalDays, lastRevisedAt, recallConfidence, practiceQuestions, revisionHistory |
| LearningModule | learning_modules | id, title, description, sortOrder, topics |
| LearningTrack | learning_tracks | BaseEntity, name, description, objective, targetDate, prerequisiteTrackIds, modules, resourceIds, noteIds, favorite |
| LearningSession | learning_sessions | id, trackId, topicId, startTime, endTime, durationMinutes, objective, summary, understood, doubts, nextAction, createdAt, updatedAt, isDemo |
| Goal | goals | BaseEntity, title, description, horizon, status, parentGoalId, targetDate, progressMode, manualProgressPct, milestones, projectIds, trackIds |
| CalendarEvent | calendar_events | BaseEntity, title, description, date, startTime, endTime, allDay, category, linkedEntity |
| FocusSession | focus_sessions | id, title, focusDurationMinutes, breakDurationMinutes, startedAt, endedAt, elapsedSeconds, status, taskId, topicId, notes, createdAt, isDemo |
| DatabaseProperty | custom_database_properties | id, name, type, options, relationTarget, width |
| DatabaseRecord | custom_database_records | id, values, createdAt, updatedAt |
| DatabaseViewConfig | custom_database_views | id, name, type, groupByPropertyId, sortByPropertyId, sortDir, filterText |
| CustomDatabase | custom_databases | BaseEntity, name, description, icon, properties, records, views, favorite |
| ActivityRecord | activity_records | id, action, entityType, entityId, entityTitle, timestamp, details, isDemo |
| SavedCustomView | saved_custom_views | id, module, name, filters, sortBy, sortDir, viewMode |
| WorkspacePreferences | workspace_preferences | ownerName, theme, density, textScale, reducedMotion, motionPreference, ambientEffects, interactive3d, performanceMode, sidebarCollapsed, sidebarCompact, sidebarWidth, collapsedSidebarGroups, defaultResourceView, defaultCollectionId, timezone, dateFormat, dashboardWidgets, utilityRailCollapsed, utilityRailWidth, utilityRailWidgets, quickScratchpad, quickScratchpadUpdatedAt, pinnedItemRefs, shortcuts, revisionIntervalsDays, reviewReflections, updatedAt |
| ReviewEntry | review_reflections | periodKey, periodType, observations, nextPriorities, updatedAt |

Milestone arrays map to project_milestones or goal_milestones. RecurrenceConfig is stored in recurrence_config. DashboardWidgetConfig and UtilityWidgetConfig remain ordered JSON arrays. Review reflections retain the period key. Pinned references use their array position. Note links, tag joins, prerequisites and task dependencies use dedicated tables. Other cross-module references use entity_relations. Database property and view keys retain their source strings alongside deterministic UUIDs. Raw cell values use the existing typed cell validator.

Historical design notes follow.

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
## Mapping dispositions for the current importer

This section supersedes the historical design record. The inventory above uses direct preservation for scalar columns unless a transformation below applies. A missing optional field retains its absence in the archive. PostgreSQL uses nullable columns or schema defaults. Undefined paths and browser initialization metadata are recovery-only. Session state and live timers are transient.

- UUID columns preserve identity. Custom property and view IDs use UUIDv5 scoped by the database UUID and the original collection/key pair. The original property_key and view_key remain in the destination. No other non-UUID entity ID is remapped.
- Timestamp values preserve instants and require offsets. Calendar date maps to event_date. Local start and end times remain wall-clock values. The workspace timezone stays in preferences. Activity, log, revision and attempt timestamps map to occurred_at, logged_at, revision_timestamp and attempted_at.
- Rich text and embedded math must survive sanitization unchanged. Search vectors, generated database versions, physical storage keys and surrogate join IDs are derived. Skills are represented by learning topics and competencyLevel. There is no separate skills store.
- Children receive their owning foreign key and, where applicable, a missing sort order from their array index. Polymorphic convertedTo and linkedEntity references split into type and UUID. Set-like links use join rows. Array ordering is retained only where the destination models an order.
- Property type, options and width become property_type, options_json and width_px. View type and grouping/sorting IDs map to view_type and property keys. Null and blank-cleared (`""`) custom cell values (`text`, `long_text`, `number`, `date`, `select`, `url`, `status`, `relation`, `file`), as well as omitted `relationTarget` (`notes` -> `note`, `resources` -> `resource`, `tasks` -> `task`, `projects` -> `project`, or UUID entity resolution), map cleanly without emitting spurious typed rows. Preferences `interactive3d` maps to `interactive_3d`, and omitted `motionPreference` derives `'reduced'` vs `'full'` from `reducedMotion`.
- Schema 0, 1, and early-2 absent domain arrays, `pinnedItemRefs`, `reviewReflections`, and `undefined.json`-recorded JS `undefined` fields fall back to explicit schema defaults or nullable values after checksum validation. Unknown fields, incompatible required fields, demo data, noncanonical tags, and unsupported identifiers block relational import. Independent reconciliation in `migration_reconcile.py` cross-checks all 45 workspace tables, physical object bytes, unrecognized source keys, and raw typed cell slots directly from archive JSON without importing planner or validation helpers.
