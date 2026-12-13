# SiriusOS — Indexing & Query Performance Strategy (Phase 2.1)

Documents all PostgreSQL indexes verified in `public` schema, categorized by access pattern.

| Table | Index Name | Columns / Expressions | Type / Clause | Primary Query Pattern |
|---|---|---|---|---|
| `activity_records` | `ix_activity_records_occurred_at_desc` | `occurred_at` | BTREE | Dashboard Recent Activity timeline |
| `attachments` | `ix_attachments_active_updated` | `updated_at` | BTREE WHERE `(deleted_at IS NULL)` | Indexed lookup on `attachments` |
| `attachments` | `ix_attachments_content_hash` | `content_hash` | BTREE | Indexed lookup on `attachments` |
| `auth_rate_limit_buckets` | `ix_auth_rate_limit_buckets_updated_at` | `updated_at` | BTREE | Indexed lookup on `auth_rate_limit_buckets` |
| `calendar_events` | `ix_calendar_events_active_date` | `event_date` | BTREE WHERE `(deleted_at IS NULL)` | Monthly / weekly / today calendar agenda lookups |
| `collections` | `ix_collections_parent_active` | `parent_id` | BTREE WHERE `(deleted_at IS NULL)` | Indexed lookup on `collections` |
| `custom_database_properties` | `ix_custom_database_properties_db_order` | `database_id, sort_order` | BTREE | Indexed lookup on `custom_database_properties` |
| `custom_database_properties` | `uq_db_prop_id_db` | `id, database_id` | BTREE UNIQUE | Indexed lookup on `custom_database_properties` |
| `custom_database_properties` | `uq_db_prop_key` | `database_id, property_key` | BTREE UNIQUE | Indexed lookup on `custom_database_properties` |
| `custom_database_record_values` | `ix_db_values_property` | `property_id` | BTREE | Columnar filter & aggregation across Custom Database cells |
| `custom_database_record_values` | `uq_db_cell_record_property` | `record_id, property_id` | BTREE UNIQUE | Indexed lookup on `custom_database_record_values` |
| `custom_database_records` | `ix_custom_database_records_db_order` | `database_id, sort_order` | BTREE | Indexed lookup on `custom_database_records` |
| `custom_database_records` | `uq_db_record_id_db` | `id, database_id` | BTREE UNIQUE | Indexed lookup on `custom_database_records` |
| `custom_database_views` | `ix_custom_database_views_db_order` | `database_id, sort_order` | BTREE | Indexed lookup on `custom_database_views` |
| `custom_database_views` | `uq_db_view_key` | `database_id, view_key` | BTREE UNIQUE | Indexed lookup on `custom_database_views` |
| `entity_relations` | `ix_entity_relations_target` | `target_id, target_type` | BTREE | Knowledge Graph reverse backlinks (`target -> source`) |
| `entity_relations` | `uq_entity_relations_edge` | `source_id, source_type, target_id, target_type, relation_kind` | BTREE UNIQUE | Indexed lookup on `entity_relations` |
| `file_objects` | `uq_file_objects_hash_size` | `content_hash, byte_size` | BTREE UNIQUE | Indexed lookup on `file_objects` |
| `file_objects` | `uq_file_objects_storage_key` | `storage_key` | BTREE UNIQUE | Indexed lookup on `file_objects` |
| `focus_sessions` | `ix_focus_sessions_ended_at_desc` | `ended_at` | BTREE | Indexed lookup on `focus_sessions` |
| `goal_milestones` | `ix_goal_milestones_goal` | `goal_id, sort_order` | BTREE | Indexed lookup on `goal_milestones` |
| `goals` | `ix_goals_parent_active` | `parent_goal_id` | BTREE WHERE `(deleted_at IS NULL)` | Indexed lookup on `goals` |
| `inbox_items` | `ix_inbox_items_active_status` | `status` | BTREE WHERE `(deleted_at IS NULL)` | Pending Capture Inbox triage feed |
| `learning_activities` | `ix_learning_activities_topic` | `topic_id, sort_order` | BTREE | Indexed lookup on `learning_activities` |
| `learning_modules` | `ix_learning_modules_track_order` | `track_id, sort_order` | BTREE | Indexed lookup on `learning_modules` |
| `learning_modules` | `uq_learning_modules_id_track` | `id, track_id` | BTREE UNIQUE | Indexed lookup on `learning_modules` |
| `learning_practice_questions` | `ix_learning_practice_questions_topic` | `topic_id, sort_order` | BTREE | Indexed lookup on `learning_practice_questions` |
| `learning_revision_attempts` | `ix_learning_revision_attempts_topic_ts` | `topic_id, attempted_at` | BTREE | Indexed lookup on `learning_revision_attempts` |
| `learning_sessions` | `ix_learning_sessions_start_desc` | `start_time` | BTREE | Indexed lookup on `learning_sessions` |
| `learning_topics` | `ix_learning_topics_module_order` | `module_id, sort_order` | BTREE | Indexed lookup on `learning_topics` |
| `learning_topics` | `ix_learning_topics_next_revision` | `next_revision_date` | BTREE | Spaced-repetition due queue & overdue notifications |
| `login_attempts` | `ix_login_attempts_attempted_at_desc` | `attempted_at` | BTREE | Indexed lookup on `login_attempts` |
| `login_attempts` | `ix_login_attempts_ip_attempted_at` | `ip_address, attempted_at` | BTREE | Indexed lookup on `login_attempts` |
| `note_links` | `ix_note_links_target_note_id` | `target_note_id` | BTREE | Note bi-directional backlinks panel |
| `note_revisions` | `ix_note_revisions_note_ts_desc` | `note_id, revision_timestamp` | BTREE | Indexed lookup on `note_revisions` |
| `notes` | `ix_notes_parent_sort` | `parent_id, sort_order` | BTREE WHERE `(deleted_at IS NULL)` | Hierarchical note tree & sidebar ordering |
| `notes` | `ix_notes_search_vector_gin` | `search_vector` | GIN | Full-text note search (`@@ plainto_tsquery`) |
| `owner_sessions` | `ix_owner_sessions_expires_at` | `expires_at` | BTREE | Indexed lookup on `owner_sessions` |
| `owner_sessions` | `ix_owner_sessions_owner_active` | `owner_id` | BTREE WHERE `(revoked_at IS NULL)` | Active unrevoked owner session lookup |
| `owner_sessions` | `uq_owner_sessions_token_hash` | `token_hash` | BTREE UNIQUE | Indexed lookup on `owner_sessions` |
| `owners` | `uq_owners_is_singleton` | `is_singleton` | BTREE UNIQUE | Indexed lookup on `owners` |
| `owners` | `uq_owners_username` | `username` | BTREE UNIQUE | Indexed lookup on `owners` |
| `pinned_items` | `ix_pinned_items_sort_order` | `sort_order` | BTREE | Indexed lookup on `pinned_items` |
| `pinned_items` | `uq_pinned_items_entity` | `entity_type, entity_id` | BTREE UNIQUE | Indexed lookup on `pinned_items` |
| `project_experiments` | `ix_project_experiments_project` | `project_id` | BTREE | Indexed lookup on `project_experiments` |
| `project_logs` | `ix_project_logs_project_ts` | `project_id, logged_at` | BTREE | Indexed lookup on `project_logs` |
| `project_milestones` | `ix_project_milestones_project` | `project_id, sort_order` | BTREE | Indexed lookup on `project_milestones` |
| `projects` | `ix_projects_status_active` | `status` | BTREE WHERE `(deleted_at IS NULL)` | Indexed lookup on `projects` |
| `resources` | `ix_resources_active_updated_at` | `updated_at` | BTREE WHERE `(deleted_at IS NULL)` | Knowledge Vault recent active resources feed |
| `resources` | `ix_resources_collection_active` | `collection_id` | BTREE WHERE `(deleted_at IS NULL)` | Knowledge Vault folder filtering |
| `resources` | `uq_resources_active_normalized_url` | `normalized_url` | BTREE UNIQUE WHERE `(deleted_at IS NULL)` | Active URL deduplication ignoring soft-deleted items |
| `review_reflections` | `uq_review_reflections_period_key` | `period_key` | BTREE UNIQUE | Indexed lookup on `review_reflections` |
| `security_events` | `ix_security_events_event_type_ts` | `event_type, occurred_at` | BTREE | Indexed lookup on `security_events` |
| `security_events` | `ix_security_events_occurred_at_desc` | `occurred_at` | BTREE | Indexed lookup on `security_events` |
| `tags` | `uq_tags_canonical_name` | `lower(btrim(name))` | BTREE UNIQUE | Case-insensitive trimmed tag lookup & uniqueness |
| `task_dependencies` | `ix_task_dependencies_depends_on` | `depends_on_task_id` | BTREE | Reverse task blocker lookup |
| `task_subtasks` | `ix_task_subtasks_task_order` | `task_id, sort_order` | BTREE | Indexed lookup on `task_subtasks` |
| `tasks` | `ix_tasks_active_status_due` | `status, due_date` | BTREE WHERE `(deleted_at IS NULL)` | Task Kanban board & deadline urgency filtering |
| `tasks` | `ix_tasks_project_active` | `project_id` | BTREE WHERE `(deleted_at IS NULL)` | Indexed lookup on `tasks` |
| `tasks` | `ix_tasks_scheduled_active` | `scheduled_date` | BTREE WHERE `(deleted_at IS NULL)` | Today / Daily Planner scheduled task queries |
| `workspace_entities` | `uq_workspace_entities_id_type` | `id, entity_type` | BTREE UNIQUE | Indexed lookup on `workspace_entities` |
| `workspace_preferences` | `uq_workspace_preferences_singleton_key` | `singleton_key` | BTREE UNIQUE | Indexed lookup on `workspace_preferences` |

For the current revision 0006 catalog, plan comparisons and decisions see the [Phase 2.6 index audit](POSTGRESQL_INDEXING_STRATEGY.md).
