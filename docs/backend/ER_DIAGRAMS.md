# SiriusOS — Entity-Relationship Diagrams (Phase 2.2.1)

## Phase 2.4 update

See the [physical and logical object diagram](FILE_STORAGE_ARCHITECTURE.md) and [publication states](FILE_LIFECYCLE_AND_RECOVERY.md). A reservation or quarantine entry can exist before any logical attachment.

## Earlier design record

All 54 physical PostgreSQL tables across 9 logical architecture diagrams verified against `alembic revision 0003`.

---

## Diagram A — High-Level SiriusOS Domain Architecture

```mermaid
flowchart LR
    OwnerSec["Identity & Security (owners, sessions, audit)"] --> Prefs["Workspace Preferences & Audit"]
    Registry["workspace_entities (id, entity_type)"] --> Knowledge["Knowledge Vault & Inbox"]
    Registry --> Notes["Notes, Revisions & Links"]
    Registry --> Library["Digital Library & File Objects"]
    Registry --> Execution["Projects & Tasks"]
    Registry --> Learning["Learning OS & Revisions"]
    Registry --> Planning["Goals, Calendar & Focus"]
    Registry --> CustomDB["Custom Databases (Typed EAV)"]
    Registry --> Graph["entity_relations (Knowledge Graph)"]
```

---

## Diagram B — Identity, Security & Workspace Core

```mermaid
erDiagram
    owners {
        uuid id PK
        text username UK
        text display_name
        text password_hash
        boolean is_singleton UK
        boolean is_active
        integer credential_version
        timestamptz password_updated_at
        timestamptz created_at
        timestamptz updated_at
    }
    owner_bootstrap_tokens {
        uuid id PK
        text token_hash UK
        timestamptz created_at
        timestamptz expires_at
        timestamptz consumed_at
        timestamptz revoked_at
        text issued_by_host
        text consumed_by_ip
    }
    owner_sessions {
        uuid id PK
        uuid owner_id FK
        text token_hash UK
        text csrf_nonce
        integer credential_version
        text user_agent
        text device_summary
        text ip_address
        timestamptz created_at
        timestamptz last_seen_at
        timestamptz expires_at
        timestamptz revoked_at
    }
    login_attempts {
        uuid id PK
        timestamptz attempted_at
        text ip_address
        text user_agent
        boolean succeeded
        text failure_reason
    }
    security_events {
        uuid id PK
        uuid owner_id FK
        text event_type
        text outcome
        text client_ip
        text request_id
        jsonb details
        timestamptz occurred_at
    }
    auth_rate_limit_buckets {
        text bucket_key PK
        text scope
        timestamptz window_started_at
        integer failure_count
        integer pending_attempts
        timestamptz locked_until
        integer total_throttles
        timestamptz updated_at
    }
    workspace_entities {
        uuid id PK
        text entity_type
        timestamptz created_at
    }
    workspace_preferences {
        uuid id PK
        boolean singleton_key UK
        text owner_name
        text theme
        text density
        text text_scale
        uuid default_collection_id FK
        integer schema_version
        integer version
    }
    pinned_items {
        uuid id PK
        text entity_type
        uuid entity_id FK
        integer sort_order
    }
    review_reflections {
        uuid id PK
        text period_key UK
        text period_type
        text observations
        text next_priorities
        timestamptz updated_at
    }
    saved_custom_views {
        uuid id PK
        text module
        text name
        jsonb filters
    }
    activity_records {
        uuid id PK
        text action
        text entity_type
        text entity_id
        text entity_title
        timestamptz occurred_at
    }
    workspace_import_logs {
        uuid id PK
        text source_format
        integer imported_count
        integer skipped_count
        timestamptz imported_at
    }
    workspace_backup_metadata {
        uuid id PK
        text operation
        integer format_version
        integer schema_version
        jsonb record_counts
        integer file_count
        timestamptz created_at
    }

    owners ||--o{ owner_sessions : has
    owners o|--o{ security_events : audits
    workspace_entities ||--o| pinned_items : pins
```

---

## Diagram C — Knowledge Vault, Inbox & Collections

```mermaid
erDiagram
    workspace_entities {
        uuid id PK
        text entity_type
    }
    collections {
        uuid id PK
        text entity_type FK
        text name
        uuid parent_id FK
        boolean favorite
        integer sort_order
        timestamptz archived_at
        timestamptz deleted_at
        integer version
    }
    tags {
        uuid id PK
        text name UK
        text color
    }
    resources {
        uuid id PK
        text entity_type FK
        text title
        text url
        text normalized_url
        text content_type
        text source_platform
        uuid collection_id FK
        text priority
        text status
        timestamptz deleted_at
        integer version
    }
    resource_tags {
        uuid resource_id PK,FK
        uuid tag_id PK,FK
    }
    inbox_items {
        uuid id PK
        text entity_type FK
        text title
        text content
        text url
        uuid attachment_id FK
        text status
        text converted_entity_type FK
        uuid converted_entity_id FK
        timestamptz deleted_at
    }

    workspace_entities ||--o| collections : registers
    workspace_entities ||--o| resources : registers
    workspace_entities ||--o| inbox_items : registers
    collections o|--o{ collections : nests
    collections o|--o{ resources : organizes
    resources ||--o{ resource_tags : tagged_by
    tags ||--o{ resource_tags : labels
    workspace_entities o|--o{ inbox_items : converts_to
```

---

## Diagram D — Notes, Revisions & Cross-Links

```mermaid
erDiagram
    workspace_entities {
        uuid id PK
        text entity_type
    }
    notes {
        uuid id PK
        text entity_type FK
        text title
        text content_html
        jsonb content_json
        text plain_text
        tsvector search_vector
        uuid parent_id FK
        integer sort_order
        uuid collection_id FK
        boolean favorite
        boolean pinned
        integer version
    }
    note_revisions {
        uuid id PK
        uuid note_id FK
        timestamptz revision_timestamp
        text summary
        text title
        text content_html
        jsonb content_json
    }
    note_links {
        uuid source_note_id PK,FK
        uuid target_note_id PK,FK
    }
    note_tags {
        uuid note_id PK,FK
        uuid tag_id PK,FK
    }

    workspace_entities ||--o| notes : registers
    notes o|--o{ notes : nests
    notes ||--o{ note_revisions : snapshots
    notes ||--o{ note_links : links_from
    notes ||--o{ note_links : linked_to
    notes ||--o{ note_tags : tagged_by
```

---

## Diagram E — Digital Library & Physical File Objects

```mermaid
erDiagram
    workspace_entities {
        uuid id PK
        text entity_type
    }
    file_objects {
        uuid id PK
        text storage_key UK
        text content_hash
        bigint byte_size
        text mime_type
        text upload_status
        timestamptz verified_at
    }
    attachments {
        uuid id PK
        text entity_type FK
        uuid file_object_id FK
        text name
        text original_name
        bigint size_bytes
        text file_kind
        text content_hash
        uuid collection_id FK
        integer last_read_page
        integer total_pages
        numeric reading_progress_pct
    }
    attachment_tags {
        uuid attachment_id PK,FK
        uuid tag_id PK,FK
    }

    workspace_entities ||--o| attachments : registers
    file_objects o|--o{ attachments : stores_binary_for
    attachments ||--o{ attachment_tags : tagged_by
```

---

## Diagram F — Execution (Projects & Tasks)

```mermaid
erDiagram
    projects {
        uuid id PK
        text entity_type FK
        text name
        text category
        text status
        date start_date
        date target_date
        text progress_mode
        numeric manual_progress_pct
    }
    project_milestones {
        uuid id PK
        uuid project_id FK
        text title
        date target_date
        boolean completed
        integer sort_order
    }
    project_logs {
        uuid id PK
        uuid project_id FK
        timestamptz logged_at
        text content
    }
    project_experiments {
        uuid id PK
        uuid project_id FK
        text title
        text hypothesis
        text outcome
        text status
    }
    tasks {
        uuid id PK
        text entity_type FK
        text title
        text status
        text priority
        date due_date
        date scheduled_date
        uuid project_id FK
        uuid goal_id FK
        uuid learning_topic_id FK
        jsonb recurrence_config
        boolean pinned_today
    }
    task_subtasks {
        uuid id PK
        uuid task_id FK
        text title
        boolean completed
        integer sort_order
    }
    task_dependencies {
        uuid task_id PK,FK
        uuid depends_on_task_id PK,FK
    }
    task_tags {
        uuid task_id PK,FK
        uuid tag_id PK,FK
    }

    projects ||--o{ project_milestones : tracks
    projects ||--o{ project_logs : records
    projects ||--o{ project_experiments : tests
    projects o|--o{ tasks : scopes
    tasks ||--o{ task_subtasks : contains
    tasks ||--o{ task_dependencies : blocked_by
    tasks ||--o{ task_dependencies : blocks
    tasks ||--o{ task_tags : tagged_by
```

---

## Diagram G — Learning OS & Spaced Repetition

```mermaid
erDiagram
    learning_tracks {
        uuid id PK
        text entity_type FK
        text name
        date target_date
        boolean favorite
    }
    learning_track_prerequisites {
        uuid track_id PK,FK
        uuid prerequisite_track_id PK,FK
    }
    learning_modules {
        uuid id PK
        uuid track_id FK
        text title
        integer sort_order
    }
    learning_topics {
        uuid id PK
        text entity_type FK
        uuid track_id FK
        uuid module_id FK
        text title
        boolean completed
        smallint competency_level
        date next_revision_date
        integer current_interval_days
        integer revision_count
    }
    learning_activities {
        uuid id PK
        uuid topic_id FK
        text title
        text kind
        uuid resource_id FK
        uuid note_id FK
        boolean completed
    }
    learning_practice_questions {
        uuid id PK
        uuid topic_id FK
        text question
        text answer
        text status
    }
    learning_revision_attempts {
        uuid id PK
        uuid topic_id FK
        timestamptz attempted_at
        smallint recall_confidence
        integer interval_days
    }
    learning_sessions {
        uuid id PK
        uuid track_id FK
        uuid topic_id FK
        timestamptz start_time
        timestamptz end_time
        integer duration_minutes
    }

    learning_tracks ||--o{ learning_track_prerequisites : requires
    learning_tracks ||--o{ learning_modules : contains
    learning_modules ||--o{ learning_topics : contains
    learning_topics ||--o{ learning_activities : schedules
    learning_topics ||--o{ learning_practice_questions : drills
    learning_topics ||--o{ learning_revision_attempts : logs
    learning_tracks o|--o{ learning_sessions : logs_for
    learning_topics o|--o{ learning_sessions : studies
```

---

## Diagram H — Planning (Goals, Calendar & Focus)

```mermaid
erDiagram
    goals {
        uuid id PK
        text entity_type FK
        text title
        text horizon
        text status
        uuid parent_goal_id FK
        date target_date
        text progress_mode
        numeric manual_progress_pct
    }
    goal_milestones {
        uuid id PK
        uuid goal_id FK
        text title
        date target_date
        boolean completed
    }
    goal_projects {
        uuid goal_id PK,FK
        uuid project_id PK,FK
    }
    goal_learning_tracks {
        uuid goal_id PK,FK
        uuid track_id PK,FK
    }
    calendar_events {
        uuid id PK
        text entity_type FK
        text title
        date event_date
        time start_time
        time end_time
        boolean all_day
        text category
        text linked_entity_type FK
        uuid linked_entity_id FK
    }
    focus_sessions {
        uuid id PK
        text title
        integer focus_duration_minutes
        integer break_duration_minutes
        timestamptz started_at
        timestamptz ended_at
        integer elapsed_seconds
        text status
        uuid task_id FK
        uuid topic_id FK
    }

    goals o|--o{ goals : decomposes
    goals ||--o{ goal_milestones : tracks
    goals ||--o{ goal_projects : aligns
    goals ||--o{ goal_learning_tracks : aligns
    workspace_entities o|--o{ calendar_events : links_to
```

---

## Diagram I — Custom Databases & Cross-Module Knowledge Graph

```mermaid
erDiagram
    workspace_entities {
        uuid id PK
        text entity_type
    }
    custom_databases {
        uuid id PK
        text entity_type FK
        text name
        boolean favorite
    }
    custom_database_properties {
        uuid id PK
        uuid database_id FK
        text property_key
        text name
        text property_type
        jsonb options_json
        text relation_target
    }
    custom_database_views {
        uuid id PK
        uuid database_id FK
        text view_key
        text name
        text view_type
        text group_by_property_key
        text sort_by_property_key
    }
    custom_database_records {
        uuid id PK
        uuid database_id FK
        integer sort_order
    }
    custom_database_record_values {
        uuid id PK
        uuid database_id FK
        uuid record_id FK
        uuid property_id FK
        text value_text
        numeric value_number
        boolean value_boolean
        date value_date
        jsonb value_json
        text value_relation_entity_type FK
        uuid value_relation_entity_id FK
        uuid value_attachment_id FK
    }
    entity_relations {
        uuid id PK
        uuid source_id FK
        text source_type FK
        uuid target_id FK
        text target_type FK
        text relation_kind
    }

    workspace_entities ||--o| custom_databases : registers
    custom_databases ||--o{ custom_database_properties : defines
    custom_databases ||--o{ custom_database_views : configures
    custom_databases ||--o{ custom_database_records : stores
    custom_database_records ||--o{ custom_database_record_values : populates
    custom_database_properties ||--o{ custom_database_record_values : types
    workspace_entities ||--o{ entity_relations : source
    workspace_entities ||--o{ entity_relations : target
    workspace_entities o|--o{ custom_database_record_values : relation_target
```
