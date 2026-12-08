# SiriusOS — PostgreSQL Physical Data Dictionary (Phase 2.3)

## Phase 2.4 update

file_objects now records integrity_status, integrity_error, verified_page_count and orphaned_at. storage_upload_reservations tracks declared and reserved bytes, staging key and expiry. storage_quarantine_records records rejection reason, size, expiry and purge time. Treat all three as private.

## Earlier design record

Generated from PostgreSQL 18.4 catalog introspection (`siriusos` at revision `0004`; updated to Alembic revision `0005` on `siriusos_test`, ready for `dev` upgrade).
Total physical domain tables: **55** (plus `alembic_version`).

## `activity_records`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_activity_records_valid_activity_entity_type`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `action` | `TEXT` | NO |  |
| `entity_type` | `TEXT` | NO |  |
| `entity_id` | `TEXT` | NO |  |
| `entity_title` | `TEXT` | NO |  |
| `details` | `TEXT` | YES |  |
| `occurred_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `api_idempotency_keys`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(scope_key, idempotency_key)` (`uq_api_idempotency_scope_key`)
- **Indexes:** `ix_api_idempotency_keys_expires_at` (`expires_at`)
- **Check Constraints:** `ck_api_idempotency_keys_expires_after_created`, `ck_api_idempotency_keys_idempotency_key_len`, `ck_api_idempotency_keys_scope_key_nonempty`, `ck_api_idempotency_keys_valid_request_hash_len`, `ck_api_idempotency_keys_valid_response_status`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `scope_key` | `TEXT` | NO | Endpoint scope (`POST:/api/v1/...`) |
| `idempotency_key` | `TEXT` | NO | Client key (`1..255` chars) |
| `request_hash` | `TEXT` | NO | Canonical SHA-256 hex digest (`char_length = 64`) |
| `response_status` | `INTEGER` | NO | `200..299` |
| `response_body` | `JSONB` | NO | default: `'{}'::jsonb` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `expires_at` | `TIMESTAMPTZ` | NO | TTL expiration (`> created_at`) |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `attachment_tags`

- **Primary Key:** `(attachment_id, tag_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `attachment_id` | `UUID` | NO | PK; FK -> `attachments(id)` (CASCADE) |
| `tag_id` | `UUID` | NO | PK; FK -> `tags(id)` (CASCADE) |

## `attachments`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_attachments_fixed_entity_type`, `ck_attachments_last_page_within_total`, `ck_attachments_nonnegative_size_bytes`, `ck_attachments_positive_last_read_page`, `ck_attachments_positive_total_pages`, `ck_attachments_valid_file_kind`, `ck_attachments_valid_reading_pct`
- **Triggers:** `trg_attachments_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'attachment'::text` |
| `file_object_id` | `UUID` | YES | FK -> `file_objects(id)` (RESTRICT) |
| `name` | `TEXT` | NO |  |
| `original_name` | `TEXT` | NO |  |
| `mime_type` | `TEXT` | NO | default: `'application/octet-stream'::text` |
| `size_bytes` | `BIGINT` | NO |  |
| `file_kind` | `TEXT` | NO |  |
| `content_hash` | `TEXT` | NO |  |
| `collection_id` | `UUID` | YES | FK -> `collections(id)` (SET NULL) |
| `last_read_page` | `INTEGER` | YES |  |
| `total_pages` | `INTEGER` | YES |  |
| `reading_progress_pct` | `NUMERIC(5, 2)` | YES |  |
| `extracted_text_snippet` | `TEXT` | YES |  |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `last_opened_at` | `TIMESTAMPTZ` | YES |  |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `auth_rate_limit_buckets`

- **Primary Key:** `(bucket_key)`
- **Check Constraints:** `ck_auth_rate_limit_buckets_bucket_key_nonempty`, `ck_auth_rate_limit_buckets_nonnegative_failures`, `ck_auth_rate_limit_buckets_nonnegative_pending`, `ck_auth_rate_limit_buckets_nonnegative_throttles`, `ck_auth_rate_limit_buckets_valid_scope`
- **Triggers:** `trg_auth_rate_limit_buckets_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `bucket_key` | `TEXT` | NO | PK |
| `scope` | `TEXT` | NO |  |
| `window_started_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `failure_count` | `INTEGER` | NO | default: `0` |
| `pending_attempts` | `INTEGER` | NO | default: `0` |
| `locked_until` | `TIMESTAMPTZ` | YES |  |
| `total_throttles` | `INTEGER` | NO | default: `0` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `calendar_events`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_calendar_events_end_after_start_time`, `ck_calendar_events_fixed_entity_type`, `ck_calendar_events_title_nonempty`, `ck_calendar_events_valid_category`, `ck_calendar_events_valid_linked_entity_pair`
- **Triggers:** `trg_calendar_events_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'calendar_event'::text` |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `event_date` | `DATE` | NO |  |
| `start_time` | `TIME` | YES |  |
| `end_time` | `TIME` | YES |  |
| `all_day` | `BOOLEAN` | NO | default: `false` |
| `category` | `TEXT` | NO | default: `'personal'::text` |
| `linked_entity_type` | `TEXT` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `linked_entity_id` | `UUID` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `collections`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_collections_fixed_entity_type`, `ck_collections_name_nonempty`, `ck_collections_no_self_parent`
- **Triggers:** `trg_collections_no_cycle` (INSERT, UPDATE), `trg_collections_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'collection'::text` |
| `name` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `icon` | `TEXT` | NO | default: `'Folder'::text` |
| `color` | `TEXT` | YES |  |
| `parent_id` | `UUID` | YES | FK -> `collections(id)` (SET NULL) |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `custom_database_properties`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(id, database_id)`, `(database_id, property_key)`
- **Check Constraints:** `ck_custom_database_properties_name_nonempty`, `ck_custom_database_properties_positive_width`, `ck_custom_database_properties_prop_key_nonempty`, `ck_custom_database_properties_valid_property_type`, `ck_custom_database_properties_valid_relation_target`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `database_id` | `UUID` | NO | FK -> `custom_databases(id)` (CASCADE) |
| `property_key` | `TEXT` | NO |  |
| `name` | `TEXT` | NO |  |
| `property_type` | `TEXT` | NO |  |
| `options_json` | `JSONB` | YES |  |
| `relation_target` | `TEXT` | YES |  |
| `width_px` | `INTEGER` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `custom_database_record_values`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(record_id, property_id)`
- **Check Constraints:** `ck_custom_database_record_values_valid_relation_pair`
- **Triggers:** `trg_custom_db_cell_value_check` (INSERT, UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `database_id` | `UUID` | NO | FK -> `custom_database_properties(id, database_id)` (CASCADE); FK -> `custom_database_records(id, database_id)` (CASCADE) |
| `record_id` | `UUID` | NO | FK -> `custom_database_records(id, database_id)` (CASCADE) |
| `property_id` | `UUID` | NO | FK -> `custom_database_properties(id, database_id)` (CASCADE) |
| `value_text` | `TEXT` | YES |  |
| `value_number` | `NUMERIC` | YES |  |
| `value_boolean` | `BOOLEAN` | YES |  |
| `value_date` | `DATE` | YES |  |
| `value_json` | `JSONB` | YES |  |
| `value_relation_entity_type` | `TEXT` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `value_relation_entity_id` | `UUID` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `value_attachment_id` | `UUID` | YES | FK -> `attachments(id)` (SET NULL) |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `custom_database_records`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(id, database_id)`
- **Check Constraints:** `ck_custom_database_records_ck_custom_database_records_v_c6e1` (`version >= 1`, Alembic `0005`)
- **Triggers:** `trg_custom_database_records_touch` (UPDATE — maintains `updated_at` and increments `version`)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `database_id` | `UUID` | NO | FK -> `custom_databases(id)` (CASCADE) |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `version` | `INTEGER` | NO | default: `1`; optimistic concurrency counter (Alembic `0005`) |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `custom_database_views`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(database_id, view_key)`
- **Check Constraints:** `ck_custom_database_views_name_nonempty`, `ck_custom_database_views_valid_sort_dir`, `ck_custom_database_views_valid_view_type`, `ck_custom_database_views_view_key_nonempty`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `database_id` | `UUID` | NO | FK -> `custom_databases(id)` (CASCADE) |
| `view_key` | `TEXT` | NO |  |
| `name` | `TEXT` | NO |  |
| `view_type` | `TEXT` | NO |  |
| `group_by_property_key` | `TEXT` | YES |  |
| `sort_by_property_key` | `TEXT` | YES |  |
| `sort_dir` | `TEXT` | YES |  |
| `filter_text` | `TEXT` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `custom_databases`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_custom_databases_fixed_entity_type`, `ck_custom_databases_name_nonempty`
- **Triggers:** `trg_custom_databases_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'database'::text` |
| `name` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `icon` | `TEXT` | NO | default: `'Table2'::text` |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `entity_relations`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(source_id, source_type, target_id, target_type, relation_kind)`
- **Check Constraints:** `ck_entity_relations_no_self_relation`, `ck_entity_relations_valid_relation_kind`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `source_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `source_id` | `UUID` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `target_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `target_id` | `UUID` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `relation_kind` | `TEXT` | NO |  |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `file_objects`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(content_hash, byte_size)`, `(storage_key)`
- **Check Constraints:** `ck_file_objects_nonempty_storage_key`, `ck_file_objects_nonnegative_byte_size`, `ck_file_objects_valid_sha256_hash`, `ck_file_objects_valid_upload_status`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `storage_key` | `TEXT` | NO |  |
| `content_hash` | `TEXT` | NO |  |
| `byte_size` | `BIGINT` | NO |  |
| `mime_type` | `TEXT` | NO | default: `'application/octet-stream'::text` |
| `upload_status` | `TEXT` | NO | default: `'ready'::text` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `verified_at` | `TIMESTAMPTZ` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `focus_sessions`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_focus_sessions_ended_after_started`, `ck_focus_sessions_nonnegative_break_minutes`, `ck_focus_sessions_nonnegative_elapsed`, `ck_focus_sessions_positive_focus_minutes`, `ck_focus_sessions_valid_status`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `title` | `TEXT` | NO |  |
| `focus_duration_minutes` | `INTEGER` | NO |  |
| `break_duration_minutes` | `INTEGER` | NO |  |
| `started_at` | `TIMESTAMPTZ` | NO |  |
| `ended_at` | `TIMESTAMPTZ` | NO |  |
| `elapsed_seconds` | `INTEGER` | NO |  |
| `status` | `TEXT` | NO |  |
| `task_id` | `UUID` | YES | FK -> `tasks(id)` (SET NULL) |
| `topic_id` | `UUID` | YES | FK -> `learning_topics(id)` (SET NULL) |
| `notes` | `TEXT` | YES |  |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `goal_learning_tracks`

- **Primary Key:** `(goal_id, track_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `goal_id` | `UUID` | NO | PK; FK -> `goals(id)` (CASCADE) |
| `track_id` | `UUID` | NO | PK; FK -> `learning_tracks(id)` (CASCADE) |

## `goal_milestones`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_goal_milestones_title_nonempty`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `goal_id` | `UUID` | NO | FK -> `goals(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | YES |  |
| `target_date` | `DATE` | YES |  |
| `completed` | `BOOLEAN` | NO | default: `false` |
| `completed_at` | `TIMESTAMPTZ` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `goal_projects`

- **Primary Key:** `(goal_id, project_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `goal_id` | `UUID` | NO | PK; FK -> `goals(id)` (CASCADE) |
| `project_id` | `UUID` | NO | PK; FK -> `projects(id)` (CASCADE) |

## `goals`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_goals_fixed_entity_type`, `ck_goals_no_self_parent`, `ck_goals_title_nonempty`, `ck_goals_valid_horizon`, `ck_goals_valid_manual_pct`, `ck_goals_valid_progress_mode`, `ck_goals_valid_status`
- **Triggers:** `trg_goals_no_cycle` (INSERT, UPDATE), `trg_goals_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'goal'::text` |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `horizon` | `TEXT` | NO | default: `'quarterly'::text` |
| `status` | `TEXT` | NO | default: `'not_started'::text` |
| `parent_goal_id` | `UUID` | YES | FK -> `goals(id)` (SET NULL) |
| `target_date` | `DATE` | YES |  |
| `progress_mode` | `TEXT` | NO | default: `'tasks'::text` |
| `manual_progress_pct` | `NUMERIC(5, 2)` | YES |  |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `inbox_items`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_inbox_items_fixed_entity_type`, `ck_inbox_items_valid_converted_pair`, `ck_inbox_items_valid_kind`, `ck_inbox_items_valid_platform`, `ck_inbox_items_valid_status`
- **Triggers:** `trg_inbox_items_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'inbox'::text` |
| `kind` | `TEXT` | NO |  |
| `title` | `TEXT` | NO |  |
| `content` | `TEXT` | NO | default: `''::text` |
| `url` | `TEXT` | YES |  |
| `source_platform` | `TEXT` | YES |  |
| `status` | `TEXT` | NO | default: `'unprocessed'::text` |
| `attachment_id` | `UUID` | YES | FK -> `attachments(id)` (SET NULL) |
| `converted_entity_type` | `TEXT` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `converted_entity_id` | `UUID` | YES | FK -> `workspace_entities(id, entity_type)` (SET NULL) |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `learning_activities`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_activities_nonnegative_estimate`, `ck_learning_activities_valid_kind`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `topic_id` | `UUID` | NO | FK -> `learning_topics(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `kind` | `TEXT` | NO |  |
| `completed` | `BOOLEAN` | NO | default: `false` |
| `resource_id` | `UUID` | YES | FK -> `resources(id)` (SET NULL) |
| `note_id` | `UUID` | YES | FK -> `notes(id)` (SET NULL) |
| `estimated_minutes` | `INTEGER` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `learning_modules`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(id, track_id)`
- **Check Constraints:** `ck_learning_modules_title_nonempty`, `ck_learning_modules_ck_learning_modules_valid_version` (`version >= 1`, Alembic `0005`)
- **Triggers:** `trg_learning_modules_touch` (UPDATE — maintains `updated_at` and increments `version`)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `track_id` | `UUID` | NO | FK -> `learning_tracks(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `version` | `INTEGER` | NO | default: `1`; optimistic concurrency counter (Alembic `0005`) |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `learning_practice_questions`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_practice_questions_prompt_nonempty`, `ck_learning_practice_questions_valid_difficulty`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `topic_id` | `UUID` | NO | FK -> `learning_topics(id)` (CASCADE) |
| `prompt` | `TEXT` | NO |  |
| `answer` | `TEXT` | NO | default: `''::text` |
| `difficulty` | `TEXT` | NO | default: `'medium'::text` |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `learning_revision_attempts`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_revision_attempts_valid_confidence`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `topic_id` | `UUID` | NO | FK -> `learning_topics(id)` (CASCADE) |
| `attempted_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `confidence` | `SMALLINT` | NO |  |
| `notes` | `TEXT` | NO | default: `''::text` |
| `next_date` | `DATE` | NO |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `learning_sessions`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_sessions_end_after_start`, `ck_learning_sessions_nonnegative_duration`
- **Triggers:** `trg_learning_sessions_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `track_id` | `UUID` | NO | FK -> `learning_tracks(id)` (CASCADE) |
| `topic_id` | `UUID` | NO | FK -> `learning_topics(id)` (CASCADE) |
| `start_time` | `TIMESTAMPTZ` | NO |  |
| `end_time` | `TIMESTAMPTZ` | NO |  |
| `duration_minutes` | `INTEGER` | NO |  |
| `objective` | `TEXT` | NO | default: `''::text` |
| `summary` | `TEXT` | NO | default: `''::text` |
| `understood` | `TEXT` | NO | default: `''::text` |
| `doubts` | `TEXT` | NO | default: `''::text` |
| `next_action` | `TEXT` | NO | default: `''::text` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `learning_topics`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_topics_fixed_entity_type`, `ck_learning_topics_positive_revision_interval`, `ck_learning_topics_title_nonempty`, `ck_learning_topics_valid_competency_level`, `ck_learning_topics_valid_recall_confidence`, `ck_learning_topics_ck_learning_topics_valid_version` (`version >= 1`, Alembic `0005`)
- **Triggers:** `trg_learning_topics_touch` (UPDATE — maintains `updated_at` and increments `version`)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'learning_topic'::text` |
| `track_id` | `UUID` | NO | FK -> `learning_modules(id, track_id)` (CASCADE) |
| `module_id` | `UUID` | NO | FK -> `learning_modules(id, track_id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `completed` | `BOOLEAN` | NO | default: `false` |
| `competency_level` | `SMALLINT` | NO | default: `0` |
| `next_revision_date` | `DATE` | YES |  |
| `revision_interval_days` | `INTEGER` | YES |  |
| `last_revised_at` | `TIMESTAMPTZ` | YES |  |
| `recall_confidence` | `SMALLINT` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `version` | `INTEGER` | NO | default: `1`; optimistic concurrency counter (Alembic `0005`) |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `learning_track_prerequisites`

- **Primary Key:** `(track_id, prerequisite_track_id)`
- **Check Constraints:** `ck_learning_track_prerequisites_no_self_prerequisite`
- **Triggers:** `trg_learning_track_prerequisites_no_cycle` (INSERT, UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `track_id` | `UUID` | NO | PK; FK -> `learning_tracks(id)` (CASCADE) |
| `prerequisite_track_id` | `UUID` | NO | PK; FK -> `learning_tracks(id)` (CASCADE) |

## `learning_tracks`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_learning_tracks_fixed_entity_type`, `ck_learning_tracks_name_nonempty`
- **Triggers:** `trg_learning_tracks_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'learning_track'::text` |
| `name` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `objective` | `TEXT` | NO | default: `''::text` |
| `target_date` | `DATE` | YES |  |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `login_attempts`

- **Primary Key:** `(id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `attempted_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `ip_address` | `TEXT` | YES |  |
| `user_agent` | `TEXT` | YES |  |
| `succeeded` | `BOOLEAN` | NO |  |
| `failure_reason` | `TEXT` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `note_links`

- **Primary Key:** `(source_note_id, target_note_id)`
- **Check Constraints:** `ck_note_links_no_self_note_link`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `source_note_id` | `UUID` | NO | PK; FK -> `notes(id)` (CASCADE) |
| `target_note_id` | `UUID` | NO | PK; FK -> `notes(id)` (CASCADE) |

## `note_revisions`

- **Primary Key:** `(id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `note_id` | `UUID` | NO | FK -> `notes(id)` (CASCADE) |
| `revision_timestamp` | `TIMESTAMPTZ` | NO | default: `now()` |
| `summary` | `TEXT` | NO | default: `'Manual snapshot'::text` |
| `title` | `TEXT` | NO |  |
| `content_html` | `TEXT` | NO |  |
| `content_json` | `JSONB` | YES |  |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `note_tags`

- **Primary Key:** `(note_id, tag_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `note_id` | `UUID` | NO | PK; FK -> `notes(id)` (CASCADE) |
| `tag_id` | `UUID` | NO | PK; FK -> `tags(id)` (CASCADE) |

## `notes`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_notes_fixed_entity_type`, `ck_notes_no_self_parent`
- **Triggers:** `trg_notes_no_cycle` (INSERT, UPDATE), `trg_notes_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'note'::text` |
| `title` | `TEXT` | NO | default: `''::text` |
| `content_html` | `TEXT` | NO | default: `'<p></p>'::text` |
| `content_json` | `JSONB` | YES |  |
| `plain_text` | `TEXT` | NO | default: `''::text` |
| `search_vector` | `TSVECTOR` | NO | GENERATED ALWAYS AS STORED |
| `parent_id` | `UUID` | YES | FK -> `notes(id)` (SET NULL) |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `icon` | `TEXT` | YES |  |
| `collection_id` | `UUID` | YES | FK -> `collections(id)` (SET NULL) |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `pinned` | `BOOLEAN` | NO | default: `false` |
| `last_opened_at` | `TIMESTAMPTZ` | YES |  |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `owner_bootstrap_tokens`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(token_hash)`
- **Check Constraints:** `ck_owner_bootstrap_tokens_expires_after_created`, `ck_owner_bootstrap_tokens_not_consumed_and_revoked`, `ck_owner_bootstrap_tokens_valid_token_hash_len`
- **Partial Indexes:** `ix_owner_bootstrap_tokens_active` on `(expires_at) WHERE (consumed_at IS NULL AND revoked_at IS NULL)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `token_hash` | `TEXT` | NO | SHA-256 lowercase hex digest (`char_length = 64`) |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `expires_at` | `TIMESTAMPTZ` | NO |  |
| `consumed_at` | `TIMESTAMPTZ` | YES | Mutually exclusive with `revoked_at` |
| `revoked_at` | `TIMESTAMPTZ` | YES | Mutually exclusive with `consumed_at` |
| `issued_by_host` | `TEXT` | YES |  |
| `consumed_by_ip` | `TEXT` | YES |  |

## `owner_sessions`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(token_hash)`
- **Check Constraints:** `ck_owner_sessions_expires_after_created`, `ck_owner_sessions_nonempty_csrf_nonce`, `ck_owner_sessions_positive_credential_version`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `owner_id` | `UUID` | NO | FK -> `owners(id)` (CASCADE) |
| `token_hash` | `TEXT` | NO |  |
| `user_agent` | `TEXT` | YES |  |
| `ip_address` | `TEXT` | YES |  |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `last_seen_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `expires_at` | `TIMESTAMPTZ` | NO |  |
| `revoked_at` | `TIMESTAMPTZ` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `csrf_nonce` | `TEXT` | NO |  |
| `credential_version` | `INTEGER` | NO | default: `1` |
| `device_summary` | `TEXT` | YES |  |

## `owners`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(is_singleton)`, `(username)`
- **Check Constraints:** `ck_owners_positive_credential_version`, `ck_owners_single_owner_only`, `ck_owners_username_nonempty`
- **Triggers:** `trg_owners_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `username` | `TEXT` | NO |  |
| `display_name` | `TEXT` | NO | default: `''::text` |
| `password_hash` | `TEXT` | NO |  |
| `is_singleton` | `BOOLEAN` | NO | default: `true` |
| `is_active` | `BOOLEAN` | NO | default: `true` |
| `password_updated_at` | `TIMESTAMPTZ` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `credential_version` | `INTEGER` | NO | default: `1` |

## `pinned_items`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(entity_type, entity_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `entity_id` | `UUID` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE) |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `project_experiments`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_project_experiments_valid_status`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `project_id` | `UUID` | NO | FK -> `projects(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `hypothesis` | `TEXT` | NO | default: `''::text` |
| `outcome` | `TEXT` | NO | default: `''::text` |
| `status` | `TEXT` | NO | default: `'planned'::text` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `project_logs`

- **Primary Key:** `(id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `project_id` | `UUID` | NO | FK -> `projects(id)` (CASCADE) |
| `logged_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `title` | `TEXT` | NO |  |
| `content` | `TEXT` | NO | default: `''::text` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `project_milestones`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_project_milestones_title_nonempty`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `project_id` | `UUID` | NO | FK -> `projects(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | YES |  |
| `target_date` | `DATE` | YES |  |
| `completed` | `BOOLEAN` | NO | default: `false` |
| `completed_at` | `TIMESTAMPTZ` | YES |  |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `projects`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_projects_fixed_entity_type`, `ck_projects_name_nonempty`, `ck_projects_target_after_start`, `ck_projects_valid_category`, `ck_projects_valid_manual_pct`, `ck_projects_valid_progress_mode`, `ck_projects_valid_status`
- **Triggers:** `trg_projects_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'project'::text` |
| `name` | `TEXT` | NO |  |
| `category` | `TEXT` | NO | default: `'personal'::text` |
| `description` | `TEXT` | NO | default: `''::text` |
| `objective` | `TEXT` | NO | default: `''::text` |
| `status` | `TEXT` | NO | default: `'planning'::text` |
| `start_date` | `DATE` | YES |  |
| `target_date` | `DATE` | YES |  |
| `progress_mode` | `TEXT` | NO | default: `'tasks'::text` |
| `manual_progress_pct` | `NUMERIC(5, 2)` | YES |  |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `pinned` | `BOOLEAN` | NO | default: `false` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `resource_tags`

- **Primary Key:** `(resource_id, tag_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `resource_id` | `UUID` | NO | PK; FK -> `resources(id)` (CASCADE) |
| `tag_id` | `UUID` | NO | PK; FK -> `tags(id)` (CASCADE) |

## `resources`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_resources_fixed_entity_type`, `ck_resources_nonnegative_estimate`, `ck_resources_normalized_url_nonempty`, `ck_resources_safe_http_url`, `ck_resources_title_nonempty`, `ck_resources_valid_content_type`, `ck_resources_valid_priority`, `ck_resources_valid_source_platform`, `ck_resources_valid_status`
- **Triggers:** `trg_resources_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'resource'::text` |
| `title` | `TEXT` | NO |  |
| `url` | `TEXT` | NO |  |
| `normalized_url` | `TEXT` | NO |  |
| `content_type` | `TEXT` | NO |  |
| `source_platform` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `personal_notes` | `TEXT` | NO | default: `''::text` |
| `key_takeaways` | `TEXT` | NO | default: `''::text` |
| `reason_for_saving` | `TEXT` | NO | default: `''::text` |
| `collection_id` | `UUID` | YES | FK -> `collections(id)` (SET NULL) |
| `priority` | `TEXT` | NO | default: `'medium'::text` |
| `status` | `TEXT` | NO | default: `'unread'::text` |
| `estimated_minutes` | `INTEGER` | YES |  |
| `last_opened_at` | `TIMESTAMPTZ` | YES |  |
| `favorite` | `BOOLEAN` | NO | default: `false` |
| `pinned` | `BOOLEAN` | NO | default: `false` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `review_reflections`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(period_key)`
- **Check Constraints:** `ck_review_reflections_period_key_nonempty`, `ck_review_reflections_valid_period_type`
- **Triggers:** `trg_review_reflections_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `period_key` | `TEXT` | NO |  |
| `period_type` | `TEXT` | NO |  |
| `observations` | `TEXT` | NO | default: `''::text` |
| `next_priorities` | `TEXT` | NO | default: `''::text` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `saved_custom_views`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_saved_custom_views_valid_sort_dir`, `ck_saved_custom_views_valid_view_module`, `ck_saved_custom_views_view_name_nonempty`
- **Triggers:** `trg_saved_custom_views_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `module` | `TEXT` | NO |  |
| `name` | `TEXT` | NO |  |
| `filters` | `JSONB` | NO | default: `'{}'::jsonb` |
| `sort_by` | `TEXT` | YES |  |
| `sort_dir` | `TEXT` | YES |  |
| `view_mode` | `TEXT` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `security_events`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_security_events_valid_outcome`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `owner_id` | `UUID` | YES | FK -> `owners(id)` (SET NULL) |
| `event_type` | `TEXT` | NO |  |
| `details` | `JSONB` | NO | default: `'{}'::jsonb` |
| `occurred_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `outcome` | `TEXT` | NO | default: `'info'::text` |
| `client_ip` | `TEXT` | YES |  |
| `request_id` | `TEXT` | YES |  |

## `tags`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_tags_canonical_lowercase_name`, `ck_tags_name_nonempty`
- **Triggers:** `trg_tags_updated_at` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `name` | `TEXT` | NO |  |
| `color` | `TEXT` | YES |  |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `task_dependencies`

- **Primary Key:** `(task_id, depends_on_task_id)`
- **Check Constraints:** `ck_task_dependencies_no_self_dependency`
- **Triggers:** `trg_task_dependencies_no_cycle` (INSERT, UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `task_id` | `UUID` | NO | PK; FK -> `tasks(id)` (CASCADE) |
| `depends_on_task_id` | `UUID` | NO | PK; FK -> `tasks(id)` (CASCADE) |

## `task_subtasks`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_task_subtasks_title_nonempty`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `task_id` | `UUID` | NO | FK -> `tasks(id)` (CASCADE) |
| `title` | `TEXT` | NO |  |
| `completed` | `BOOLEAN` | NO | default: `false` |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `task_tags`

- **Primary Key:** `(task_id, tag_id)`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `task_id` | `UUID` | NO | PK; FK -> `tasks(id)` (CASCADE) |
| `tag_id` | `UUID` | NO | PK; FK -> `tags(id)` (CASCADE) |

## `tasks`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_tasks_fixed_entity_type`, `ck_tasks_nonnegative_actual`, `ck_tasks_nonnegative_estimate`, `ck_tasks_title_nonempty`, `ck_tasks_valid_priority`, `ck_tasks_valid_recurrence_shape`, `ck_tasks_valid_status`
- **Triggers:** `trg_tasks_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO | FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `'task'::text` |
| `title` | `TEXT` | NO |  |
| `description` | `TEXT` | NO | default: `''::text` |
| `status` | `TEXT` | NO | default: `'todo'::text` |
| `priority` | `TEXT` | NO | default: `'medium'::text` |
| `due_date` | `DATE` | YES |  |
| `scheduled_date` | `DATE` | YES |  |
| `completed_at` | `TIMESTAMPTZ` | YES |  |
| `estimated_minutes` | `INTEGER` | YES |  |
| `actual_minutes` | `INTEGER` | YES |  |
| `project_id` | `UUID` | YES | FK -> `projects(id)` (SET NULL) |
| `goal_id` | `UUID` | YES | FK -> `goals(id)` (SET NULL) |
| `learning_topic_id` | `UUID` | YES | FK -> `learning_topics(id)` (SET NULL) |
| `recurrence_config` | `JSONB` | YES |  |
| `pinned_today` | `BOOLEAN` | NO | default: `false` |
| `sort_order` | `INTEGER` | NO | default: `0` |
| `id` | `UUID` | NO | PK; FK -> `workspace_entities(id, entity_type)` (CASCADE); default: `gen_random_uuid()` |
| `archived_at` | `TIMESTAMPTZ` | YES |  |
| `deleted_at` | `TIMESTAMPTZ` | YES |  |
| `version` | `INTEGER` | NO | default: `1` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |

## `workspace_backup_metadata`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_workspace_backup_metadata_nonnegative_files`, `ck_workspace_backup_metadata_positive_versions`, `ck_workspace_backup_metadata_valid_operation`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `operation` | `TEXT` | NO |  |
| `format_version` | `INTEGER` | NO | default: `1` |
| `schema_version` | `INTEGER` | NO | default: `2` |
| `record_counts` | `JSONB` | NO | default: `'{}'::jsonb` |
| `file_count` | `INTEGER` | NO | default: `0` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `workspace_entities`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(id, entity_type)`
- **Check Constraints:** `ck_workspace_entities_valid_entity_type`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `entity_type` | `TEXT` | NO |  |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `workspace_import_logs`

- **Primary Key:** `(id)`
- **Check Constraints:** `ck_workspace_import_logs_nonnegative_counts`, `ck_workspace_import_logs_valid_import_format`

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `source_format` | `TEXT` | NO |  |
| `source_name` | `TEXT` | YES |  |
| `imported_count` | `INTEGER` | NO | default: `0` |
| `skipped_count` | `INTEGER` | NO | default: `0` |
| `notes` | `TEXT` | YES |  |
| `imported_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |

## `workspace_preferences`

- **Primary Key:** `(id)`
- **Unique Constraints:** `(singleton_key)`
- **Check Constraints:** `ck_workspace_preferences_single_preferences_only`, `ck_workspace_preferences_valid_date_format`, `ck_workspace_preferences_valid_density`, `ck_workspace_preferences_valid_motion`, `ck_workspace_preferences_valid_resource_view`, `ck_workspace_preferences_valid_schema_version`, `ck_workspace_preferences_valid_sidebar_width`, `ck_workspace_preferences_valid_text_scale`, `ck_workspace_preferences_valid_theme`, `ck_workspace_preferences_valid_utility_rail_width`, `ck_workspace_preferences_valid_version`
- **Triggers:** `trg_workspace_preferences_touch` (UPDATE)

| Column | PostgreSQL Type | Nullable | Default / Notes |
|---|---|---|---|
| `singleton_key` | `BOOLEAN` | NO | default: `true` |
| `owner_name` | `TEXT` | NO | default: `''::text` |
| `theme` | `TEXT` | NO | default: `'dark'::text` |
| `density` | `TEXT` | NO | default: `'default'::text` |
| `text_scale` | `TEXT` | NO | default: `'md'::text` |
| `reduced_motion` | `BOOLEAN` | NO | default: `false` |
| `motion_preference` | `TEXT` | NO | default: `'full'::text` |
| `ambient_effects` | `BOOLEAN` | NO | default: `true` |
| `interactive_3d` | `BOOLEAN` | NO | default: `true` |
| `performance_mode` | `BOOLEAN` | NO | default: `false` |
| `sidebar_collapsed` | `BOOLEAN` | NO | default: `false` |
| `sidebar_compact` | `BOOLEAN` | NO | default: `false` |
| `sidebar_width` | `INTEGER` | NO | default: `236` |
| `utility_rail_collapsed` | `BOOLEAN` | NO | default: `false` |
| `utility_rail_width` | `INTEGER` | NO | default: `312` |
| `default_resource_view` | `TEXT` | NO | default: `'list'::text` |
| `default_collection_id` | `UUID` | YES | FK -> `collections(id)` (SET NULL) |
| `timezone` | `TEXT` | NO | default: `'Asia/Kolkata'::text` |
| `date_format` | `TEXT` | NO | default: `'DD MMM YYYY'::text` |
| `quick_scratchpad` | `TEXT` | NO | default: `''::text` |
| `quick_scratchpad_updated_at` | `TIMESTAMPTZ` | YES |  |
| `collapsed_sidebar_groups` | `JSONB` | NO | default: `'{}'::jsonb` |
| `dashboard_widgets` | `JSONB` | NO | default: `'[]'::jsonb` |
| `utility_rail_widgets` | `JSONB` | NO | default: `'[]'::jsonb` |
| `shortcuts` | `JSONB` | NO | default: `'{}'::jsonb` |
| `revision_intervals_days` | `ARRAY` | NO | default: `ARRAY[1, 3, 7, 14, 30]` |
| `schema_version` | `INTEGER` | NO | default: `2` |
| `version` | `INTEGER` | NO | default: `1` |
| `id` | `UUID` | NO | PK; default: `gen_random_uuid()` |
| `created_at` | `TIMESTAMPTZ` | NO | default: `now()` |
| `updated_at` | `TIMESTAMPTZ` | NO | default: `now()` |
