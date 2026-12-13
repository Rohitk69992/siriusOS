# Phase 2.6 PostgreSQL index audit

Revision 0006 on the isolated PostgreSQL 18.4 cluster had 129 valid indexes, including 128 B-trees and the notes GIN index. Together they used 10,543,104 bytes after the medium workload. There were 58 primary indexes, 80 unique indexes including primary keys and 78 constraint dependencies. No two definitions had identical access method, table, keys, ordering and predicate after removing the index name.

## Decisions

Keep the existing inventory. An extra index cannot remove the cost of building thousands of application objects. The new page queries use existing keys. The most expensive observed index by size was the unique relationship edge at 1,302,528 bytes. It enforces identity and supports outgoing graph lookups. The reverse direction uses ix_entity_relations_target. The note GIN supports text-vector matching but cannot accelerate arbitrary substrings across every domain.

The common tag matched 3,337 of 5,000 links. Scanning that table and active resources was reasonable. The activity page used the date index for 51 rows, while the exact count visited 25,002 rows. A covering index would still need to count matches. A full ordered composite index for a selective resource filter, a reverse tag index or task project/goal/topic keys warrant retesting if distributions change. The workload did not demonstrate a need for BRIN, more expression or partial indexes, or an extension. New indexes would increase insert, update, WAL and vacuum costs.

## Catalog snapshot

Keys include the method, sort order and partial conditions. PK and U identify primary and other unique keys. C means a constraint references the index. Scans show the change in pg_stat_user_indexes between seeding and the end of profiling, including EXPLAIN runs. Statistics can lag. 107 indexes showed no increment in that window. This does not establish redundancy. Foreign-key enforcement, recovery, maintenance and rare authorization queries have different workloads.

| Table | Index | Definition | Flags | Bytes | Scans |
|---|---|---|---|---:|---:|
| activity_records | ix_activity_records_occurred_at_desc | `btree (occurred_at DESC)` |  | 589824 | 150 |
| activity_records | pk_activity_records | `btree (id)` | PK C | 1097728 | 0 |
| alembic_version | alembic_version_pkc | `btree (version_num)` | PK C | 16384 | 0 |
| api_idempotency_keys | ix_api_idempotency_keys_expires_at | `btree (expires_at)` |  | 8192 | 0 |
| api_idempotency_keys | pk_api_idempotency_keys | `btree (id)` | PK C | 8192 | 0 |
| api_idempotency_keys | uq_api_idempotency_scope_key | `btree (scope_key, idempotency_key)` | U C | 8192 | 0 |
| attachment_tags | pk_attachment_tags | `btree (attachment_id, tag_id)` | PK C | 8192 | 0 |
| attachments | ix_attachments_active_updated | `btree (updated_at DESC) WHERE (deleted_at IS NULL)` |  | 16384 | 21 |
| attachments | ix_attachments_content_hash | `btree (content_hash)` |  | 16384 | 0 |
| attachments | pk_attachments | `btree (id)` | PK C | 16384 | 0 |
| auth_rate_limit_buckets | ix_auth_rate_limit_buckets_updated_at | `btree (updated_at)` |  | 16384 | 0 |
| auth_rate_limit_buckets | pk_auth_rate_limit_buckets | `btree (bucket_key)` | PK C | 16384 | 4 |
| calendar_events | ix_calendar_events_active_date | `btree (event_date) WHERE (deleted_at IS NULL)` |  | 16384 | 0 |
| calendar_events | pk_calendar_events | `btree (id)` | PK C | 16384 | 0 |
| collections | ix_collections_parent_active | `btree (parent_id) WHERE (deleted_at IS NULL)` |  | 16384 | 0 |
| collections | pk_collections | `btree (id)` | PK C | 16384 | 24 |
| custom_database_properties | ix_custom_database_properties_db_order | `btree (database_id, sort_order)` |  | 16384 | 0 |
| custom_database_properties | pk_custom_database_properties | `btree (id)` | PK C | 16384 | 0 |
| custom_database_properties | uq_db_prop_id_db | `btree (id, database_id)` | U C | 16384 | 0 |
| custom_database_properties | uq_db_prop_key | `btree (database_id, property_key)` | U C | 16384 | 0 |
| custom_database_record_values | ix_db_values_property | `btree (property_id)` |  | 49152 | 0 |
| custom_database_record_values | pk_custom_database_record_values | `btree (id)` | PK C | 212992 | 0 |
| custom_database_record_values | uq_db_cell_record_property | `btree (record_id, property_id)` | U C | 270336 | 148 |
| custom_database_records | ix_custom_database_records_db_order | `btree (database_id, sort_order)` |  | 221184 | 58 |
| custom_database_records | pk_custom_database_records | `btree (id)` | PK C | 180224 | 32 |
| custom_database_records | uq_db_record_id_db | `btree (id, database_id)` | U C | 270336 | 0 |
| custom_database_views | ix_custom_database_views_db_order | `btree (database_id, sort_order)` |  | 16384 | 0 |
| custom_database_views | pk_custom_database_views | `btree (id)` | PK C | 16384 | 0 |
| custom_database_views | uq_db_view_key | `btree (database_id, view_key)` | U C | 16384 | 0 |
| custom_databases | pk_custom_databases | `btree (id)` | PK C | 16384 | 0 |
| entity_relations | ix_entity_relations_target | `btree (target_id, target_type)` |  | 352256 | 342 |
| entity_relations | pk_entity_relations | `btree (id)` | PK C | 614400 | 0 |
| entity_relations | uq_entity_relations_edge | `btree (source_id, source_type, target_id, target_type, relation_kind)` | U C | 1302528 | 724 |
| file_objects | ix_file_objects_upload_status | `btree (upload_status)` |  | 16384 | 0 |
| file_objects | pk_file_objects | `btree (id)` | PK C | 16384 | 0 |
| file_objects | uq_file_objects_hash_size | `btree (content_hash, byte_size)` | U C | 16384 | 0 |
| file_objects | uq_file_objects_storage_key | `btree (storage_key)` | U C | 16384 | 0 |
| focus_sessions | ix_focus_sessions_ended_at_desc | `btree (ended_at DESC)` |  | 16384 | 0 |
| focus_sessions | pk_focus_sessions | `btree (id)` | PK C | 16384 | 0 |
| goal_learning_tracks | pk_goal_learning_tracks | `btree (goal_id, track_id)` | PK C | 16384 | 0 |
| goal_milestones | ix_goal_milestones_goal | `btree (goal_id, sort_order)` |  | 8192 | 0 |
| goal_milestones | pk_goal_milestones | `btree (id)` | PK C | 8192 | 0 |
| goal_projects | pk_goal_projects | `btree (goal_id, project_id)` | PK C | 16384 | 0 |
| goals | ix_goals_parent_active | `btree (parent_goal_id) WHERE (deleted_at IS NULL)` |  | 16384 | 0 |
| goals | pk_goals | `btree (id)` | PK C | 16384 | 0 |
| inbox_items | ix_inbox_items_active_status | `btree (status) WHERE (deleted_at IS NULL)` |  | 16384 | 0 |
| inbox_items | pk_inbox_items | `btree (id)` | PK C | 16384 | 0 |
| learning_activities | ix_learning_activities_topic | `btree (topic_id, sort_order)` |  | 8192 | 0 |
| learning_activities | pk_learning_activities | `btree (id)` | PK C | 8192 | 0 |
| learning_modules | ix_learning_modules_track_order | `btree (track_id, sort_order)` |  | 16384 | 0 |
| learning_modules | pk_learning_modules | `btree (id)` | PK C | 16384 | 0 |
| learning_modules | uq_learning_modules_id_track | `btree (id, track_id)` | U C | 16384 | 0 |
| learning_practice_questions | ix_learning_practice_questions_topic | `btree (topic_id, sort_order)` |  | 16384 | 0 |
| learning_practice_questions | pk_learning_practice_questions | `btree (id)` | PK C | 16384 | 0 |
| learning_revision_attempts | ix_learning_revision_attempts_topic_ts | `btree (topic_id, attempted_at DESC)` |  | 16384 | 0 |
| learning_revision_attempts | pk_learning_revision_attempts | `btree (id)` | PK C | 16384 | 0 |
| learning_sessions | ix_learning_sessions_start_desc | `btree (start_time DESC)` |  | 16384 | 0 |
| learning_sessions | pk_learning_sessions | `btree (id)` | PK C | 16384 | 0 |
| learning_topics | ix_learning_topics_module_order | `btree (module_id, sort_order)` |  | 32768 | 0 |
| learning_topics | ix_learning_topics_next_revision | `btree (next_revision_date)` |  | 73728 | 54 |
| learning_topics | pk_learning_topics | `btree (id)` | PK C | 98304 | 182 |
| learning_track_prerequisites | pk_learning_track_prerequisites | `btree (track_id, prerequisite_track_id)` | PK C | 8192 | 0 |
| learning_tracks | pk_learning_tracks | `btree (id)` | PK C | 16384 | 0 |
| login_attempts | ix_login_attempts_attempted_at_desc | `btree (attempted_at DESC)` |  | 16384 | 0 |
| login_attempts | ix_login_attempts_ip_attempted_at | `btree (ip_address, attempted_at DESC)` |  | 16384 | 0 |
| login_attempts | pk_login_attempts | `btree (id)` | PK C | 16384 | 0 |
| note_links | ix_note_links_target_note_id | `btree (target_note_id)` |  | 16384 | 0 |
| note_links | pk_note_links | `btree (source_note_id, target_note_id)` | PK C | 16384 | 0 |
| note_revisions | ix_note_revisions_note_ts_desc | `btree (note_id, revision_timestamp DESC)` |  | 524288 | 32 |
| note_revisions | pk_note_revisions | `btree (id)` | PK C | 425984 | 0 |
| note_tags | pk_note_tags | `btree (note_id, tag_id)` | PK C | 16384 | 0 |
| notes | ix_notes_parent_sort | `btree (parent_id, sort_order) WHERE (deleted_at IS NULL)` |  | 32768 | 0 |
| notes | ix_notes_search_vector_gin | `gin (search_vector)` |  | 245760 | 0 |
| notes | pk_notes | `btree (id)` | PK C | 98304 | 332 |
| owner_bootstrap_tokens | ix_owner_bootstrap_tokens_active | `btree (expires_at) WHERE ((consumed_at IS NULL) AND (revoked_at IS NULL))` |  | 8192 | 0 |
| owner_bootstrap_tokens | pk_owner_bootstrap_tokens | `btree (id)` | PK C | 8192 | 0 |
| owner_bootstrap_tokens | uq_owner_bootstrap_tokens_token_hash | `btree (token_hash)` | U C | 8192 | 0 |
| owner_sessions | ix_owner_sessions_expires_at | `btree (expires_at)` |  | 16384 | 0 |
| owner_sessions | ix_owner_sessions_owner_active | `btree (owner_id) WHERE (revoked_at IS NULL)` |  | 16384 | 0 |
| owner_sessions | pk_owner_sessions | `btree (id)` | PK C | 16384 | 0 |
| owner_sessions | uq_owner_sessions_token_hash | `btree (token_hash)` | U C | 16384 | 0 |
| owners | pk_owners | `btree (id)` | PK C | 16384 | 0 |
| owners | uq_owners_is_singleton | `btree (is_singleton)` | U C | 16384 | 0 |
| owners | uq_owners_username | `btree (username)` | U C | 16384 | 0 |
| pinned_items | ix_pinned_items_sort_order | `btree (sort_order)` |  | 16384 | 0 |
| pinned_items | pk_pinned_items | `btree (id)` | PK C | 16384 | 0 |
| pinned_items | uq_pinned_items_entity | `btree (entity_type, entity_id)` | U C | 16384 | 0 |
| project_experiments | ix_project_experiments_project | `btree (project_id)` |  | 8192 | 0 |
| project_experiments | pk_project_experiments | `btree (id)` | PK C | 8192 | 0 |
| project_logs | ix_project_logs_project_ts | `btree (project_id, logged_at DESC)` |  | 8192 | 0 |
| project_logs | pk_project_logs | `btree (id)` | PK C | 8192 | 0 |
| project_milestones | ix_project_milestones_project | `btree (project_id, sort_order)` |  | 16384 | 0 |
| project_milestones | pk_project_milestones | `btree (id)` | PK C | 16384 | 0 |
| projects | ix_projects_status_active | `btree (status) WHERE (deleted_at IS NULL)` |  | 16384 | 0 |
| projects | pk_projects | `btree (id)` | PK C | 16384 | 107 |
| resource_tags | pk_resource_tags | `btree (resource_id, tag_id)` | PK C | 270336 | 2876 |
| resources | ix_resources_active_updated_at | `btree (updated_at DESC) WHERE (deleted_at IS NULL)` |  | 106496 | 171 |
| resources | ix_resources_collection_active | `btree (collection_id) WHERE (deleted_at IS NULL)` |  | 57344 | 0 |
| resources | pk_resources | `btree (id)` | PK C | 180224 | 70587 |
| resources | uq_resources_active_normalized_url | `btree (normalized_url) WHERE (deleted_at IS NULL)` | U | 417792 | 0 |
| review_reflections | pk_review_reflections | `btree (id)` | PK C | 16384 | 0 |
| review_reflections | uq_review_reflections_period_key | `btree (period_key)` | U C | 16384 | 0 |
| saved_custom_views | pk_saved_custom_views | `btree (id)` | PK C | 16384 | 0 |
| security_events | ix_security_events_event_type_ts | `btree (event_type, occurred_at DESC)` |  | 16384 | 0 |
| security_events | ix_security_events_occurred_at_desc | `btree (occurred_at DESC)` |  | 16384 | 0 |
| security_events | pk_security_events | `btree (id)` | PK C | 16384 | 0 |
| storage_quarantine_records | ix_storage_quarantine_records_active_expires | `btree (expires_at) WHERE (status = 'quarantined'::text)` |  | 8192 | 0 |
| storage_quarantine_records | pk_storage_quarantine_records | `btree (id)` | PK C | 8192 | 0 |
| storage_quarantine_records | uq_storage_quarantine_records_quarantine_key | `btree (quarantine_key)` | U C | 8192 | 0 |
| storage_upload_reservations | ix_storage_upload_reservations_active_expires | `btree (expires_at) WHERE (status = 'active'::text)` |  | 16384 | 0 |
| storage_upload_reservations | pk_storage_upload_reservations | `btree (id)` | PK C | 16384 | 0 |
| storage_upload_reservations | uq_storage_upload_reservations_staging_key | `btree (staging_key)` | U C | 16384 | 0 |
| tags | pk_tags | `btree (id)` | PK C | 32768 | 0 |
| tags | uq_tags_canonical_name | `btree (lower(btrim(name)))` | U | 49152 | 0 |
| task_dependencies | ix_task_dependencies_depends_on | `btree (depends_on_task_id)` |  | 16384 | 0 |
| task_dependencies | pk_task_dependencies | `btree (task_id, depends_on_task_id)` | PK C | 16384 | 0 |
| task_subtasks | ix_task_subtasks_task_order | `btree (task_id, sort_order)` |  | 16384 | 0 |
| task_subtasks | pk_task_subtasks | `btree (id)` | PK C | 16384 | 0 |
| task_tags | pk_task_tags | `btree (task_id, tag_id)` | PK C | 8192 | 0 |
| tasks | ix_tasks_active_status_due | `btree (status, due_date) WHERE (deleted_at IS NULL)` |  | 106496 | 432 |
| tasks | ix_tasks_project_active | `btree (project_id) WHERE (deleted_at IS NULL)` |  | 49152 | 86 |
| tasks | ix_tasks_scheduled_active | `btree (scheduled_date) WHERE (deleted_at IS NULL)` |  | 32768 | 54 |
| tasks | pk_tasks | `btree (id)` | PK C | 98304 | 402 |
| workspace_backup_metadata | pk_workspace_backup_metadata | `btree (id)` | PK C | 8192 | 0 |
| workspace_entities | pk_workspace_entities | `btree (id)` | PK C | 425984 | 0 |
| workspace_entities | uq_workspace_entities_id_type | `btree (id, entity_type)` | U C | 614400 | 71 |
| workspace_import_logs | pk_workspace_import_logs | `btree (id)` | PK C | 8192 | 0 |
| workspace_preferences | pk_workspace_preferences | `btree (id)` | PK C | 16384 | 0 |
| workspace_preferences | uq_workspace_preferences_singleton_key | `btree (singleton_key)` | U C | 16384 | 0 |

## Foreign key review

The following 46 child constraints lack an unconditional valid index with the entire foreign key in the leading positions. This intentionally conservative test flags registry references whose ID alone is already unique, partial indexes and composite keys whose first column is sufficient for selective access. Check plan selectivity and parent delete frequency before proposing any change.

- attachment_tags — `fk_attachment_tags_tag_id_tags`
- attachments — `fk_attachments_collection_id_collections`
- attachments — `fk_attachments_entity_registry`
- attachments — `fk_attachments_file_object_id_file_objects`
- calendar_events — `fk_calendar_events_entity_registry`
- calendar_events — `fk_calendar_events_linked_entity`
- collections — `fk_collections_entity_registry`
- collections — `fk_collections_parent_id_collections`
- custom_database_record_values — `fk_cell_property_same_db`
- custom_database_record_values — `fk_cell_record_same_db`
- custom_database_record_values — `fk_cell_relation_entity`
- custom_database_record_values — `fk_custom_database_record_values_value_attachment_id_at_73ab`
- custom_databases — `fk_custom_databases_entity_registry`
- focus_sessions — `fk_focus_sessions_task_id_tasks`
- focus_sessions — `fk_focus_sessions_topic_id_learning_topics`
- goal_learning_tracks — `fk_goal_learning_tracks_track_id_learning_tracks`
- goal_projects — `fk_goal_projects_project_id_projects`
- goals — `fk_goals_entity_registry`
- goals — `fk_goals_parent_goal_id_goals`
- inbox_items — `fk_inbox_items_attachment_id_attachments`
- inbox_items — `fk_inbox_items_converted_entity`
- inbox_items — `fk_inbox_items_entity_registry`
- learning_activities — `fk_learning_activities_note_id_notes`
- learning_activities — `fk_learning_activities_resource_id_resources`
- learning_sessions — `fk_learning_sessions_topic_id_learning_topics`
- learning_sessions — `fk_learning_sessions_track_id_learning_tracks`
- learning_topics — `fk_learning_topics_entity_registry`
- learning_topics — `fk_learning_topics_module_track`
- learning_track_prerequisites — `fk_learning_track_prerequisites_prerequisite_track_id_l_ffa4`
- learning_tracks — `fk_learning_tracks_entity_registry`
- note_tags — `fk_note_tags_tag_id_tags`
- notes — `fk_notes_collection_id_collections`
- notes — `fk_notes_entity_registry`
- notes — `fk_notes_parent_id_notes`
- owner_sessions — `fk_owner_sessions_owner_id_owners`
- projects — `fk_projects_entity_registry`
- resource_tags — `fk_resource_tags_tag_id_tags`
- resources — `fk_resources_collection_id_collections`
- resources — `fk_resources_entity_registry`
- security_events — `fk_security_events_owner_id_owners`
- task_tags — `fk_task_tags_tag_id_tags`
- tasks — `fk_tasks_entity_registry`
- tasks — `fk_tasks_goal_id_goals`
- tasks — `fk_tasks_learning_topic_id_learning_topics`
- tasks — `fk_tasks_project_id_projects`
- workspace_preferences — `fk_workspace_preferences_default_collection_id_collections`

## Selected plan observations

These are execution-based EXPLAIN ANALYZE BUFFERS samples from read-only SELECT statements after warming. The time is for the whole statement. Estimates, rows and hits refer to the indicated scan node per loop. The profiled statement can differ when an optimization splits a query. Client requests include validation and serialization outside that plan.

| Route | Stage | Table | Scan or index | Estimated | Actual | Filtered | Hits | Reads | Statement ms |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| graph | Before | entity_relations | Seq Scan  | 15004 | 15004 | 0 | 215 | 0 | 1.52 |
| graph | After | entity_relations | Index Scan uq_entity_relations_edge | 3 | 24 | 0 | 13 | 0 | 0.074 |
| focus | Before | entity_relations | Seq Scan  | 15004 | 15004 | 0 | 215 | 0 | 1.269 |
| focus | After | entity_relations | Bitmap Heap Scan  | 9 | 6 | 0 | 7 | 0 | 0.069 |
| focus | After | entity_relations | Bitmap Heap Scan  | 1 | 4 | 2 | 7 | 0 | 0.032 |
| backlinks | Before | entity_relations | Seq Scan  | 15004 | 15004 | 0 | 215 | 0 | 1.25 |
| backlinks | After | entity_relations | Index Scan ix_entity_relations_target | 6 | 6 | 0 | 5 | 0 | 0.025 |
| backlinks | After | entity_relations | Bitmap Heap Scan  | 1 | 4 | 2 | 7 | 0 | 0.035 |
| records | Before | custom_database_records | Seq Scan  | 5001 | 5001 | 0 | 57 | 0 | 2.305 |
| records | After | custom_database_records | Seq Scan  | 5001 | 5001 | 0 | 57 | 0 | 0.626 |
| records | After | custom_database_records | Index Scan ix_custom_database_records_db_order | 5001 | 51 | 0 | 3 | 0 | 0.053 |
| filtered | Before | custom_database_record_values | Seq Scan  | 5001 | 5001 | 0 | 67 | 0 | 0.938 |
| filtered | After | custom_database_record_values | Seq Scan  | 5001 | 5001 | 0 | 67 | 0 | 0.563 |
| filtered | After | custom_database_record_values | Bitmap Heap Scan  | 50 | 50 | 0 | 4 | 0 | 0.058 |
| revisions | Before | learning_topics | Seq Scan  | 2501 | 2501 | 0 | 54 | 0 | 2.674 |
| revisions | After | learning_topics | Seq Scan  | 2501 | 2501 | 0 | 54 | 0 | 1.842 |
| revisions | After | learning_topics | Seq Scan  | 713 | 713 | 1788 | 54 | 0 | 1.34 |
| dashboard | Before | tasks | Seq Scan  | 2311 | 2312 | 190 | 48 | 0 | 0.945 |
| dashboard | Before | tasks | Seq Scan  | 2310 | 2312 | 190 | 48 | 0 | 0.763 |
| dashboard | After | tasks | Seq Scan  | 2311 | 2312 | 190 | 48 | 0 | 0.611 |
| dashboard | After | tasks | Seq Scan  | 1 | 0 | 2502 | 48 | 0 | 0.287 |
| dashboard | After | tasks | Bitmap Heap Scan  | 219 | 219 | 474 | 25 | 0 | 0.231 |
| dashboard | After | tasks | Bitmap Heap Scan  | 1 | 1 | 0 | 14 | 0 | 0.088 |
| dashboard | After | tasks | Index Scan ix_tasks_project_active | 37 | 37 | 2 | 3 | 0 | 0.051 |
| analytics | Before | resources | Seq Scan  | 4879 | 4879 | 122 | 132 | 0 | 0.972 |
| analytics | After | resources | Seq Scan  | 4879 | 4879 | 122 | 132 | 0 | 4.394 |
| rare | Before | resources | Seq Scan  | 1 | 46 | 4955 | 132 | 0 | 3.78 |
| rare | After | resources | Seq Scan  | 1 | 46 | 4955 | 132 | 0 | 4.158 |
| search | Before | notes | Seq Scan  | 2312 | 2288 | 214 | 83 | 0 | 3.518 |
| search | After | notes | Seq Scan  | 2312 | 2288 | 214 | 83 | 0 | 2.864 |
| activity | Before | activity_records | Seq Scan  | 25001 | 25002 | 0 | 410 | 0 | 2.698 |
| activity | Before | activity_records | Index Scan ix_activity_records_occurred_at_desc | 25001 | 51 | 0 | 4 | 0 | 0.047 |
| activity | After | activity_records | Seq Scan  | 25001 | 25002 | 0 | 410 | 0 | 2.624 |
| activity | After | activity_records | Index Scan ix_activity_records_occurred_at_desc | 25001 | 51 | 0 | 4 | 0 | 0.042 |
