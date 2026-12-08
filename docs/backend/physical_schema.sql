BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE activity_records (
    action TEXT NOT NULL, 
    entity_type TEXT NOT NULL, 
    entity_id TEXT NOT NULL, 
    entity_title TEXT NOT NULL, 
    details TEXT, 
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_activity_records PRIMARY KEY (id), 
    CONSTRAINT ck_activity_records_valid_activity_entity_type CHECK (entity_type IN ('resource', 'note', 'task', 'project', 'collection', 'attachment', 'learning_track', 'learning_topic', 'goal', 'database', 'calendar_event', 'inbox'))
);

CREATE INDEX ix_activity_records_occurred_at_desc ON activity_records (occurred_at DESC);

CREATE TABLE file_objects (
    storage_key TEXT NOT NULL, 
    content_hash TEXT NOT NULL, 
    byte_size BIGINT NOT NULL, 
    mime_type TEXT DEFAULT 'application/octet-stream' NOT NULL, 
    upload_status TEXT DEFAULT 'ready' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    verified_at TIMESTAMP WITH TIME ZONE, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_file_objects PRIMARY KEY (id), 
    CONSTRAINT ck_file_objects_valid_upload_status CHECK (upload_status IN ('pending', 'ready', 'orphaned')), 
    CONSTRAINT ck_file_objects_nonnegative_byte_size CHECK (byte_size >= 0), 
    CONSTRAINT ck_file_objects_valid_sha256_hash CHECK (char_length(content_hash) >= 16), 
    CONSTRAINT ck_file_objects_nonempty_storage_key CHECK (char_length(trim(storage_key)) > 0), 
    CONSTRAINT uq_file_objects_hash_size UNIQUE (content_hash, byte_size), 
    CONSTRAINT uq_file_objects_storage_key UNIQUE (storage_key)
);

CREATE TABLE login_attempts (
    attempted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    ip_address TEXT, 
    user_agent TEXT, 
    succeeded BOOLEAN NOT NULL, 
    failure_reason TEXT, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_login_attempts PRIMARY KEY (id)
);

CREATE INDEX ix_login_attempts_attempted_at_desc ON login_attempts (attempted_at DESC);

CREATE TABLE owners (
    username TEXT NOT NULL, 
    display_name TEXT DEFAULT '' NOT NULL, 
    password_hash TEXT NOT NULL, 
    is_singleton BOOLEAN DEFAULT true NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    password_updated_at TIMESTAMP WITH TIME ZONE, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_owners PRIMARY KEY (id), 
    CONSTRAINT ck_owners_username_nonempty CHECK (char_length(trim(username)) > 0), 
    CONSTRAINT ck_owners_single_owner_only CHECK (is_singleton = true), 
    CONSTRAINT uq_owners_is_singleton UNIQUE (is_singleton), 
    CONSTRAINT uq_owners_username UNIQUE (username)
);

CREATE TABLE review_reflections (
    period_key TEXT NOT NULL, 
    period_type TEXT NOT NULL, 
    observations TEXT DEFAULT '' NOT NULL, 
    next_priorities TEXT DEFAULT '' NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_review_reflections PRIMARY KEY (id), 
    CONSTRAINT ck_review_reflections_valid_period_type CHECK (period_type IN ('weekly', 'monthly')), 
    CONSTRAINT ck_review_reflections_period_key_nonempty CHECK (char_length(trim(period_key)) > 0), 
    CONSTRAINT uq_review_reflections_period_key UNIQUE (period_key)
);

CREATE TABLE saved_custom_views (
    module TEXT NOT NULL, 
    name TEXT NOT NULL, 
    filters JSONB DEFAULT '{}'::jsonb NOT NULL, 
    sort_by TEXT, 
    sort_dir TEXT, 
    view_mode TEXT, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_saved_custom_views PRIMARY KEY (id), 
    CONSTRAINT ck_saved_custom_views_valid_view_module CHECK (module IN ('resources', 'tasks')), 
    CONSTRAINT ck_saved_custom_views_valid_sort_dir CHECK (sort_dir IS NULL OR sort_dir IN ('asc', 'desc')), 
    CONSTRAINT ck_saved_custom_views_view_name_nonempty CHECK (char_length(trim(name)) > 0)
);

CREATE TABLE tags (
    name TEXT NOT NULL, 
    color TEXT, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_tags PRIMARY KEY (id), 
    CONSTRAINT ck_tags_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT ck_tags_canonical_lowercase_name CHECK (name = lower(trim(name)))
);

CREATE UNIQUE INDEX uq_tags_canonical_name ON tags (lower(btrim(name)));

CREATE TABLE workspace_backup_metadata (
    operation TEXT NOT NULL, 
    format_version INTEGER DEFAULT 1 NOT NULL, 
    schema_version INTEGER DEFAULT 2 NOT NULL, 
    record_counts JSONB DEFAULT '{}'::jsonb NOT NULL, 
    file_count INTEGER DEFAULT 0 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_workspace_backup_metadata PRIMARY KEY (id), 
    CONSTRAINT ck_workspace_backup_metadata_valid_operation CHECK (operation IN ('export', 'restore_replace', 'restore_merge')), 
    CONSTRAINT ck_workspace_backup_metadata_nonnegative_files CHECK (file_count >= 0), 
    CONSTRAINT ck_workspace_backup_metadata_positive_versions CHECK (format_version >= 1 AND schema_version >= 1)
);

CREATE TABLE workspace_entities (
    entity_type TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_workspace_entities PRIMARY KEY (id), 
    CONSTRAINT ck_workspace_entities_valid_entity_type CHECK (entity_type IN ('resource', 'note', 'task', 'project', 'collection', 'attachment', 'learning_track', 'learning_topic', 'goal', 'database', 'calendar_event', 'inbox')), 
    CONSTRAINT uq_workspace_entities_id_type UNIQUE (id, entity_type)
);

CREATE TABLE workspace_import_logs (
    source_format TEXT NOT NULL, 
    source_name TEXT, 
    imported_count INTEGER DEFAULT 0 NOT NULL, 
    skipped_count INTEGER DEFAULT 0 NOT NULL, 
    notes TEXT, 
    imported_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_workspace_import_logs PRIMARY KEY (id), 
    CONSTRAINT ck_workspace_import_logs_valid_import_format CHECK (source_format IN ('url_list', 'csv', 'bookmark_html', 'markdown', 'json', 'zip_backup')), 
    CONSTRAINT ck_workspace_import_logs_nonnegative_counts CHECK (imported_count >= 0 AND skipped_count >= 0)
);

CREATE TABLE calendar_events (
    entity_type TEXT DEFAULT 'calendar_event' NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    event_date DATE NOT NULL, 
    start_time TIME WITHOUT TIME ZONE, 
    end_time TIME WITHOUT TIME ZONE, 
    all_day BOOLEAN DEFAULT false NOT NULL, 
    category TEXT DEFAULT 'personal' NOT NULL, 
    linked_entity_type TEXT, 
    linked_entity_id UUID, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_calendar_events PRIMARY KEY (id), 
    CONSTRAINT ck_calendar_events_valid_linked_entity_pair CHECK ((linked_entity_id IS NULL AND linked_entity_type IS NULL) OR (linked_entity_id IS NOT NULL AND linked_entity_type IN ('resource', 'note', 'task', 'project', 'collection', 'attachment', 'learning_track', 'learning_topic', 'goal', 'database', 'calendar_event', 'inbox'))), 
    CONSTRAINT ck_calendar_events_valid_category CHECK (category IN ('personal', 'academic', 'project', 'revision', 'deadline')), 
    CONSTRAINT ck_calendar_events_fixed_entity_type CHECK (entity_type = 'calendar_event'), 
    CONSTRAINT ck_calendar_events_end_after_start_time CHECK (all_day = true OR start_time IS NULL OR end_time IS NULL OR end_time >= start_time), 
    CONSTRAINT ck_calendar_events_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT fk_calendar_events_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_calendar_events_linked_entity FOREIGN KEY(linked_entity_id, linked_entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE SET NULL
);

CREATE INDEX ix_calendar_events_active_date ON calendar_events (event_date) WHERE deleted_at IS NULL;

CREATE TABLE collections (
    entity_type TEXT DEFAULT 'collection' NOT NULL, 
    name TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    icon TEXT DEFAULT 'Folder' NOT NULL, 
    color TEXT, 
    parent_id UUID, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_collections PRIMARY KEY (id), 
    CONSTRAINT ck_collections_fixed_entity_type CHECK (entity_type = 'collection'), 
    CONSTRAINT ck_collections_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT ck_collections_no_self_parent CHECK (parent_id IS NULL OR parent_id <> id), 
    CONSTRAINT fk_collections_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_collections_parent_id_collections FOREIGN KEY(parent_id) REFERENCES collections (id) ON DELETE SET NULL
);

CREATE INDEX ix_collections_parent_active ON collections (parent_id) WHERE deleted_at IS NULL;

CREATE TABLE custom_databases (
    entity_type TEXT DEFAULT 'database' NOT NULL, 
    name TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    icon TEXT DEFAULT 'Table2' NOT NULL, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_custom_databases PRIMARY KEY (id), 
    CONSTRAINT ck_custom_databases_fixed_entity_type CHECK (entity_type = 'database'), 
    CONSTRAINT ck_custom_databases_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT fk_custom_databases_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE TABLE entity_relations (
    source_type TEXT NOT NULL, 
    source_id UUID NOT NULL, 
    target_type TEXT NOT NULL, 
    target_id UUID NOT NULL, 
    relation_kind TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_entity_relations PRIMARY KEY (id), 
    CONSTRAINT ck_entity_relations_valid_relation_kind CHECK (relation_kind IN ('cites', 'documents', 'explains', 'linked_note', 'supports', 'studies', 'uses', 'references', 'documented_by', 'learns_from', 'noted_in', 'attached_file')), 
    CONSTRAINT ck_entity_relations_no_self_relation CHECK (NOT (source_id = target_id AND source_type = target_type)), 
    CONSTRAINT fk_entity_relations_source FOREIGN KEY(source_id, source_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_entity_relations_target FOREIGN KEY(target_id, target_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT uq_entity_relations_edge UNIQUE (source_id, source_type, target_id, target_type, relation_kind)
);

CREATE INDEX ix_entity_relations_target ON entity_relations (target_id, target_type);

CREATE TABLE goals (
    entity_type TEXT DEFAULT 'goal' NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    horizon TEXT DEFAULT 'quarterly' NOT NULL, 
    status TEXT DEFAULT 'not_started' NOT NULL, 
    parent_goal_id UUID, 
    target_date DATE, 
    progress_mode TEXT DEFAULT 'tasks' NOT NULL, 
    manual_progress_pct NUMERIC(5, 2), 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_goals PRIMARY KEY (id), 
    CONSTRAINT ck_goals_fixed_entity_type CHECK (entity_type = 'goal'), 
    CONSTRAINT ck_goals_valid_horizon CHECK (horizon IN ('long_term', 'yearly', 'quarterly', 'monthly', 'weekly')), 
    CONSTRAINT ck_goals_valid_progress_mode CHECK (progress_mode IN ('tasks', 'milestones', 'manual')), 
    CONSTRAINT ck_goals_valid_status CHECK (status IN ('not_started', 'in_progress', 'at_risk', 'completed', 'archived')), 
    CONSTRAINT ck_goals_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT ck_goals_valid_manual_pct CHECK (manual_progress_pct IS NULL OR (manual_progress_pct >= 0 AND manual_progress_pct <= 100)), 
    CONSTRAINT ck_goals_no_self_parent CHECK (parent_goal_id IS NULL OR parent_goal_id <> id), 
    CONSTRAINT fk_goals_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_goals_parent_goal_id_goals FOREIGN KEY(parent_goal_id) REFERENCES goals (id) ON DELETE SET NULL
);

CREATE INDEX ix_goals_parent_active ON goals (parent_goal_id) WHERE deleted_at IS NULL;

CREATE TABLE learning_tracks (
    entity_type TEXT DEFAULT 'learning_track' NOT NULL, 
    name TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    objective TEXT DEFAULT '' NOT NULL, 
    target_date DATE, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_learning_tracks PRIMARY KEY (id), 
    CONSTRAINT ck_learning_tracks_fixed_entity_type CHECK (entity_type = 'learning_track'), 
    CONSTRAINT ck_learning_tracks_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT fk_learning_tracks_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE TABLE owner_sessions (
    owner_id UUID NOT NULL, 
    token_hash TEXT NOT NULL, 
    user_agent TEXT, 
    ip_address TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_owner_sessions PRIMARY KEY (id), 
    CONSTRAINT ck_owner_sessions_expires_after_created CHECK (expires_at > created_at), 
    CONSTRAINT fk_owner_sessions_owner_id_owners FOREIGN KEY(owner_id) REFERENCES owners (id) ON DELETE CASCADE, 
    CONSTRAINT uq_owner_sessions_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_owner_sessions_owner_active ON owner_sessions (owner_id) WHERE revoked_at IS NULL;

CREATE TABLE pinned_items (
    entity_type TEXT NOT NULL, 
    entity_id UUID NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_pinned_items PRIMARY KEY (id), 
    CONSTRAINT fk_pinned_items_entity_registry FOREIGN KEY(entity_id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT uq_pinned_items_entity UNIQUE (entity_type, entity_id)
);

CREATE INDEX ix_pinned_items_sort_order ON pinned_items (sort_order);

CREATE TABLE projects (
    entity_type TEXT DEFAULT 'project' NOT NULL, 
    name TEXT NOT NULL, 
    category TEXT DEFAULT 'personal' NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    objective TEXT DEFAULT '' NOT NULL, 
    status TEXT DEFAULT 'planning' NOT NULL, 
    start_date DATE, 
    target_date DATE, 
    progress_mode TEXT DEFAULT 'tasks' NOT NULL, 
    manual_progress_pct NUMERIC(5, 2), 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    pinned BOOLEAN DEFAULT false NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_projects PRIMARY KEY (id), 
    CONSTRAINT ck_projects_valid_category CHECK (category IN ('software', 'research', 'academic', 'personal')), 
    CONSTRAINT ck_projects_fixed_entity_type CHECK (entity_type = 'project'), 
    CONSTRAINT ck_projects_valid_progress_mode CHECK (progress_mode IN ('tasks', 'milestones', 'manual')), 
    CONSTRAINT ck_projects_valid_status CHECK (status IN ('planning', 'active', 'on_hold', 'completed', 'archived')), 
    CONSTRAINT ck_projects_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT ck_projects_valid_manual_pct CHECK (manual_progress_pct IS NULL OR (manual_progress_pct >= 0 AND manual_progress_pct <= 100)), 
    CONSTRAINT ck_projects_target_after_start CHECK (start_date IS NULL OR target_date IS NULL OR target_date >= start_date), 
    CONSTRAINT fk_projects_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE INDEX ix_projects_status_active ON projects (status) WHERE deleted_at IS NULL;

CREATE TABLE security_events (
    owner_id UUID, 
    event_type TEXT NOT NULL, 
    details JSONB DEFAULT '{}'::jsonb NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_security_events PRIMARY KEY (id), 
    CONSTRAINT fk_security_events_owner_id_owners FOREIGN KEY(owner_id) REFERENCES owners (id) ON DELETE SET NULL
);

CREATE INDEX ix_security_events_occurred_at_desc ON security_events (occurred_at DESC);

CREATE TABLE attachments (
    entity_type TEXT DEFAULT 'attachment' NOT NULL, 
    file_object_id UUID, 
    name TEXT NOT NULL, 
    original_name TEXT NOT NULL, 
    mime_type TEXT DEFAULT 'application/octet-stream' NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    file_kind TEXT NOT NULL, 
    content_hash TEXT NOT NULL, 
    collection_id UUID, 
    last_read_page INTEGER, 
    total_pages INTEGER, 
    reading_progress_pct NUMERIC(5, 2), 
    extracted_text_snippet TEXT, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    last_opened_at TIMESTAMP WITH TIME ZONE, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_attachments PRIMARY KEY (id), 
    CONSTRAINT ck_attachments_fixed_entity_type CHECK (entity_type = 'attachment'), 
    CONSTRAINT ck_attachments_valid_file_kind CHECK (file_kind IN ('pdf','image','markdown','text','doc','presentation','spreadsheet','other')), 
    CONSTRAINT ck_attachments_positive_last_read_page CHECK (last_read_page IS NULL OR last_read_page >= 1), 
    CONSTRAINT ck_attachments_last_page_within_total CHECK (last_read_page IS NULL OR total_pages IS NULL OR last_read_page <= total_pages), 
    CONSTRAINT ck_attachments_valid_reading_pct CHECK (reading_progress_pct IS NULL OR (reading_progress_pct >= 0 AND reading_progress_pct <= 100)), 
    CONSTRAINT ck_attachments_nonnegative_size_bytes CHECK (size_bytes >= 0), 
    CONSTRAINT ck_attachments_positive_total_pages CHECK (total_pages IS NULL OR total_pages >= 1), 
    CONSTRAINT fk_attachments_collection_id_collections FOREIGN KEY(collection_id) REFERENCES collections (id) ON DELETE SET NULL, 
    CONSTRAINT fk_attachments_file_object_id_file_objects FOREIGN KEY(file_object_id) REFERENCES file_objects (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_attachments_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE INDEX ix_attachments_active_updated ON attachments (updated_at DESC) WHERE deleted_at IS NULL;

CREATE INDEX ix_attachments_content_hash ON attachments (content_hash);

CREATE TABLE custom_database_properties (
    database_id UUID NOT NULL, 
    property_key TEXT NOT NULL, 
    name TEXT NOT NULL, 
    property_type TEXT NOT NULL, 
    options_json JSONB, 
    relation_target TEXT, 
    width_px INTEGER, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_custom_database_properties PRIMARY KEY (id), 
    CONSTRAINT ck_custom_database_properties_valid_property_type CHECK (property_type IN ('text','long_text','number','date','checkbox','select','multi_select','url','status','relation','file')), 
    CONSTRAINT ck_custom_database_properties_valid_relation_target CHECK (relation_target IS NULL OR relation_target IN ('resources', 'notes', 'tasks', 'projects')), 
    CONSTRAINT ck_custom_database_properties_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT ck_custom_database_properties_prop_key_nonempty CHECK (char_length(trim(property_key)) > 0), 
    CONSTRAINT ck_custom_database_properties_positive_width CHECK (width_px IS NULL OR width_px > 0), 
    CONSTRAINT fk_custom_database_properties_database_id_custom_databases FOREIGN KEY(database_id) REFERENCES custom_databases (id) ON DELETE CASCADE, 
    CONSTRAINT uq_db_prop_key UNIQUE (database_id, property_key), 
    CONSTRAINT uq_db_prop_id_db UNIQUE (id, database_id)
);

CREATE INDEX ix_custom_database_properties_db_order ON custom_database_properties (database_id, sort_order);

CREATE TABLE custom_database_records (
    database_id UUID NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_custom_database_records PRIMARY KEY (id), 
    CONSTRAINT fk_custom_database_records_database_id_custom_databases FOREIGN KEY(database_id) REFERENCES custom_databases (id) ON DELETE CASCADE, 
    CONSTRAINT uq_db_record_id_db UNIQUE (id, database_id)
);

CREATE INDEX ix_custom_database_records_db_order ON custom_database_records (database_id, sort_order);

CREATE TABLE custom_database_views (
    database_id UUID NOT NULL, 
    view_key TEXT NOT NULL, 
    name TEXT NOT NULL, 
    view_type TEXT NOT NULL, 
    group_by_property_key TEXT, 
    sort_by_property_key TEXT, 
    sort_dir TEXT, 
    filter_text TEXT, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_custom_database_views PRIMARY KEY (id), 
    CONSTRAINT ck_custom_database_views_valid_sort_dir CHECK (sort_dir IS NULL OR sort_dir IN ('asc', 'desc')), 
    CONSTRAINT ck_custom_database_views_valid_view_type CHECK (view_type IN ('table', 'gallery', 'board')), 
    CONSTRAINT ck_custom_database_views_name_nonempty CHECK (char_length(trim(name)) > 0), 
    CONSTRAINT ck_custom_database_views_view_key_nonempty CHECK (char_length(trim(view_key)) > 0), 
    CONSTRAINT fk_custom_database_views_database_id_custom_databases FOREIGN KEY(database_id) REFERENCES custom_databases (id) ON DELETE CASCADE, 
    CONSTRAINT uq_db_view_key UNIQUE (database_id, view_key)
);

CREATE INDEX ix_custom_database_views_db_order ON custom_database_views (database_id, sort_order);

CREATE TABLE goal_learning_tracks (
    goal_id UUID NOT NULL, 
    track_id UUID NOT NULL, 
    CONSTRAINT pk_goal_learning_tracks PRIMARY KEY (goal_id, track_id), 
    CONSTRAINT fk_goal_learning_tracks_goal_id_goals FOREIGN KEY(goal_id) REFERENCES goals (id) ON DELETE CASCADE, 
    CONSTRAINT fk_goal_learning_tracks_track_id_learning_tracks FOREIGN KEY(track_id) REFERENCES learning_tracks (id) ON DELETE CASCADE
);

CREATE TABLE goal_milestones (
    goal_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT, 
    target_date DATE, 
    completed BOOLEAN DEFAULT false NOT NULL, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_goal_milestones PRIMARY KEY (id), 
    CONSTRAINT ck_goal_milestones_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT fk_goal_milestones_goal_id_goals FOREIGN KEY(goal_id) REFERENCES goals (id) ON DELETE CASCADE
);

CREATE INDEX ix_goal_milestones_goal ON goal_milestones (goal_id, sort_order);

CREATE TABLE goal_projects (
    goal_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    CONSTRAINT pk_goal_projects PRIMARY KEY (goal_id, project_id), 
    CONSTRAINT fk_goal_projects_goal_id_goals FOREIGN KEY(goal_id) REFERENCES goals (id) ON DELETE CASCADE, 
    CONSTRAINT fk_goal_projects_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE TABLE learning_modules (
    track_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_learning_modules PRIMARY KEY (id), 
    CONSTRAINT ck_learning_modules_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT fk_learning_modules_track_id_learning_tracks FOREIGN KEY(track_id) REFERENCES learning_tracks (id) ON DELETE CASCADE, 
    CONSTRAINT uq_learning_modules_id_track UNIQUE (id, track_id)
);

CREATE INDEX ix_learning_modules_track_order ON learning_modules (track_id, sort_order);

CREATE TABLE learning_track_prerequisites (
    track_id UUID NOT NULL, 
    prerequisite_track_id UUID NOT NULL, 
    CONSTRAINT pk_learning_track_prerequisites PRIMARY KEY (track_id, prerequisite_track_id), 
    CONSTRAINT ck_learning_track_prerequisites_no_self_prerequisite CHECK (track_id <> prerequisite_track_id), 
    CONSTRAINT fk_learning_track_prerequisites_prerequisite_track_id_l_ffa4 FOREIGN KEY(prerequisite_track_id) REFERENCES learning_tracks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_learning_track_prerequisites_track_id_learning_tracks FOREIGN KEY(track_id) REFERENCES learning_tracks (id) ON DELETE CASCADE
);

CREATE TABLE notes (
    entity_type TEXT DEFAULT 'note' NOT NULL, 
    title TEXT DEFAULT '' NOT NULL, 
    content_html TEXT DEFAULT '<p></p>' NOT NULL, 
    content_json JSONB, 
    plain_text TEXT DEFAULT '' NOT NULL, 
    search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(plain_text, ''))) STORED NOT NULL, 
    parent_id UUID, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    icon TEXT, 
    collection_id UUID, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    pinned BOOLEAN DEFAULT false NOT NULL, 
    last_opened_at TIMESTAMP WITH TIME ZONE, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_notes PRIMARY KEY (id), 
    CONSTRAINT ck_notes_fixed_entity_type CHECK (entity_type = 'note'), 
    CONSTRAINT ck_notes_no_self_parent CHECK (parent_id IS NULL OR parent_id <> id), 
    CONSTRAINT fk_notes_collection_id_collections FOREIGN KEY(collection_id) REFERENCES collections (id) ON DELETE SET NULL, 
    CONSTRAINT fk_notes_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_notes_parent_id_notes FOREIGN KEY(parent_id) REFERENCES notes (id) ON DELETE SET NULL
);

CREATE INDEX ix_notes_parent_sort ON notes (parent_id, sort_order) WHERE deleted_at IS NULL;

CREATE INDEX ix_notes_search_vector_gin ON notes USING gin (search_vector);

CREATE TABLE project_experiments (
    project_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    hypothesis TEXT DEFAULT '' NOT NULL, 
    outcome TEXT DEFAULT '' NOT NULL, 
    status TEXT DEFAULT 'planned' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_project_experiments PRIMARY KEY (id), 
    CONSTRAINT ck_project_experiments_valid_status CHECK (status IN ('planned', 'running', 'validated', 'rejected')), 
    CONSTRAINT fk_project_experiments_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_project_experiments_project ON project_experiments (project_id);

CREATE TABLE project_logs (
    project_id UUID NOT NULL, 
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    title TEXT NOT NULL, 
    content TEXT DEFAULT '' NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_project_logs PRIMARY KEY (id), 
    CONSTRAINT fk_project_logs_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_project_logs_project_ts ON project_logs (project_id, logged_at DESC);

CREATE TABLE project_milestones (
    project_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT, 
    target_date DATE, 
    completed BOOLEAN DEFAULT false NOT NULL, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_project_milestones PRIMARY KEY (id), 
    CONSTRAINT ck_project_milestones_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT fk_project_milestones_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_project_milestones_project ON project_milestones (project_id, sort_order);

CREATE TABLE resources (
    entity_type TEXT DEFAULT 'resource' NOT NULL, 
    title TEXT NOT NULL, 
    url TEXT NOT NULL, 
    normalized_url TEXT NOT NULL, 
    content_type TEXT NOT NULL, 
    source_platform TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    personal_notes TEXT DEFAULT '' NOT NULL, 
    key_takeaways TEXT DEFAULT '' NOT NULL, 
    reason_for_saving TEXT DEFAULT '' NOT NULL, 
    collection_id UUID, 
    priority TEXT DEFAULT 'medium' NOT NULL, 
    status TEXT DEFAULT 'unread' NOT NULL, 
    estimated_minutes INTEGER, 
    last_opened_at TIMESTAMP WITH TIME ZONE, 
    favorite BOOLEAN DEFAULT false NOT NULL, 
    pinned BOOLEAN DEFAULT false NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_resources PRIMARY KEY (id), 
    CONSTRAINT ck_resources_valid_content_type CHECK (content_type IN ('youtube','linkedin','github','article','blog','paper','course','documentation','website','pdf','image','other')), 
    CONSTRAINT ck_resources_fixed_entity_type CHECK (entity_type = 'resource'), 
    CONSTRAINT ck_resources_valid_priority CHECK (priority IN ('urgent','high','medium','low','none')), 
    CONSTRAINT ck_resources_valid_source_platform CHECK (source_platform IN ('youtube','linkedin','github','arxiv','medium','substack','docs','local','web')), 
    CONSTRAINT ck_resources_valid_status CHECK (status IN ('unread','in_progress','completed','reference','archived')), 
    CONSTRAINT ck_resources_safe_http_url CHECK (url ~* '^https?://'), 
    CONSTRAINT ck_resources_normalized_url_nonempty CHECK (char_length(trim(normalized_url)) > 0), 
    CONSTRAINT ck_resources_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT ck_resources_nonnegative_estimate CHECK (estimated_minutes IS NULL OR estimated_minutes >= 0), 
    CONSTRAINT fk_resources_collection_id_collections FOREIGN KEY(collection_id) REFERENCES collections (id) ON DELETE SET NULL, 
    CONSTRAINT fk_resources_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE INDEX ix_resources_active_updated_at ON resources (updated_at DESC) WHERE deleted_at IS NULL;

CREATE INDEX ix_resources_collection_active ON resources (collection_id) WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX uq_resources_active_normalized_url ON resources (normalized_url) WHERE deleted_at IS NULL;

CREATE TABLE workspace_preferences (
    singleton_key BOOLEAN DEFAULT true NOT NULL, 
    owner_name TEXT DEFAULT '' NOT NULL, 
    theme TEXT DEFAULT 'dark' NOT NULL, 
    density TEXT DEFAULT 'default' NOT NULL, 
    text_scale TEXT DEFAULT 'md' NOT NULL, 
    reduced_motion BOOLEAN DEFAULT false NOT NULL, 
    motion_preference TEXT DEFAULT 'full' NOT NULL, 
    ambient_effects BOOLEAN DEFAULT true NOT NULL, 
    interactive_3d BOOLEAN DEFAULT true NOT NULL, 
    performance_mode BOOLEAN DEFAULT false NOT NULL, 
    sidebar_collapsed BOOLEAN DEFAULT false NOT NULL, 
    sidebar_compact BOOLEAN DEFAULT false NOT NULL, 
    sidebar_width INTEGER DEFAULT 236 NOT NULL, 
    utility_rail_collapsed BOOLEAN DEFAULT false NOT NULL, 
    utility_rail_width INTEGER DEFAULT 312 NOT NULL, 
    default_resource_view TEXT DEFAULT 'list' NOT NULL, 
    default_collection_id UUID, 
    timezone TEXT DEFAULT 'Asia/Kolkata' NOT NULL, 
    date_format TEXT DEFAULT 'DD MMM YYYY' NOT NULL, 
    quick_scratchpad TEXT DEFAULT '' NOT NULL, 
    quick_scratchpad_updated_at TIMESTAMP WITH TIME ZONE, 
    collapsed_sidebar_groups JSONB DEFAULT '{}'::jsonb NOT NULL, 
    dashboard_widgets JSONB DEFAULT '[]'::jsonb NOT NULL, 
    utility_rail_widgets JSONB DEFAULT '[]'::jsonb NOT NULL, 
    shortcuts JSONB DEFAULT '{}'::jsonb NOT NULL, 
    revision_intervals_days INTEGER[] DEFAULT ARRAY[1, 3, 7, 14, 30]::integer[] NOT NULL, 
    schema_version INTEGER DEFAULT 2 NOT NULL, 
    version INTEGER DEFAULT 1 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_workspace_preferences PRIMARY KEY (id), 
    CONSTRAINT ck_workspace_preferences_valid_date_format CHECK (date_format IN ('YYYY-MM-DD', 'DD MMM YYYY', 'MMM D, YYYY')), 
    CONSTRAINT ck_workspace_preferences_valid_resource_view CHECK (default_resource_view IN ('list', 'table', 'gallery', 'kanban')), 
    CONSTRAINT ck_workspace_preferences_valid_density CHECK (density IN ('compact', 'default', 'comfortable')), 
    CONSTRAINT ck_workspace_preferences_valid_motion CHECK (motion_preference IN ('full', 'reduced', 'off')), 
    CONSTRAINT ck_workspace_preferences_valid_text_scale CHECK (text_scale IN ('sm', 'md', 'lg')), 
    CONSTRAINT ck_workspace_preferences_valid_theme CHECK (theme IN ('dark', 'light', 'system')), 
    CONSTRAINT ck_workspace_preferences_valid_schema_version CHECK (schema_version >= 1), 
    CONSTRAINT ck_workspace_preferences_valid_sidebar_width CHECK (sidebar_width BETWEEN 180 AND 480), 
    CONSTRAINT ck_workspace_preferences_single_preferences_only CHECK (singleton_key = true), 
    CONSTRAINT ck_workspace_preferences_valid_utility_rail_width CHECK (utility_rail_width BETWEEN 240 AND 520), 
    CONSTRAINT ck_workspace_preferences_valid_version CHECK (version >= 1), 
    CONSTRAINT fk_workspace_preferences_default_collection_id_collections FOREIGN KEY(default_collection_id) REFERENCES collections (id) ON DELETE SET NULL, 
    CONSTRAINT uq_workspace_preferences_singleton_key UNIQUE (singleton_key)
);

CREATE TABLE attachment_tags (
    attachment_id UUID NOT NULL, 
    tag_id UUID NOT NULL, 
    CONSTRAINT pk_attachment_tags PRIMARY KEY (attachment_id, tag_id), 
    CONSTRAINT fk_attachment_tags_attachment_id_attachments FOREIGN KEY(attachment_id) REFERENCES attachments (id) ON DELETE CASCADE, 
    CONSTRAINT fk_attachment_tags_tag_id_tags FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE TABLE custom_database_record_values (
    database_id UUID NOT NULL, 
    record_id UUID NOT NULL, 
    property_id UUID NOT NULL, 
    value_text TEXT, 
    value_number NUMERIC, 
    value_boolean BOOLEAN, 
    value_date DATE, 
    value_json JSONB, 
    value_relation_entity_type TEXT, 
    value_relation_entity_id UUID, 
    value_attachment_id UUID, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_custom_database_record_values PRIMARY KEY (id), 
    CONSTRAINT ck_custom_database_record_values_valid_relation_pair CHECK ((value_relation_entity_id IS NULL AND value_relation_entity_type IS NULL) OR (value_relation_entity_id IS NOT NULL AND value_relation_entity_type IN ('resource','note','task','project'))), 
    CONSTRAINT fk_cell_property_same_db FOREIGN KEY(property_id, database_id) REFERENCES custom_database_properties (id, database_id) ON DELETE CASCADE, 
    CONSTRAINT fk_cell_record_same_db FOREIGN KEY(record_id, database_id) REFERENCES custom_database_records (id, database_id) ON DELETE CASCADE, 
    CONSTRAINT fk_custom_database_record_values_value_attachment_id_at_73ab FOREIGN KEY(value_attachment_id) REFERENCES attachments (id) ON DELETE SET NULL, 
    CONSTRAINT fk_cell_relation_entity FOREIGN KEY(value_relation_entity_id, value_relation_entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE SET NULL, 
    CONSTRAINT uq_db_cell_record_property UNIQUE (record_id, property_id)
);

CREATE INDEX ix_db_values_property ON custom_database_record_values (property_id);

CREATE TABLE inbox_items (
    entity_type TEXT DEFAULT 'inbox' NOT NULL, 
    kind TEXT NOT NULL, 
    title TEXT NOT NULL, 
    content TEXT DEFAULT '' NOT NULL, 
    url TEXT, 
    source_platform TEXT, 
    status TEXT DEFAULT 'unprocessed' NOT NULL, 
    attachment_id UUID, 
    converted_entity_type TEXT, 
    converted_entity_id UUID, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_inbox_items PRIMARY KEY (id), 
    CONSTRAINT ck_inbox_items_valid_converted_pair CHECK ((converted_entity_id IS NULL AND converted_entity_type IS NULL) OR (converted_entity_id IS NOT NULL AND converted_entity_type IN ('resource', 'note', 'task'))), 
    CONSTRAINT ck_inbox_items_fixed_entity_type CHECK (entity_type = 'inbox'), 
    CONSTRAINT ck_inbox_items_valid_kind CHECK (kind IN ('url', 'note', 'task_idea', 'file_ref', 'text')), 
    CONSTRAINT ck_inbox_items_valid_platform CHECK (source_platform IS NULL OR source_platform IN ('youtube','linkedin','github','arxiv','medium','substack','docs','local','web')), 
    CONSTRAINT ck_inbox_items_valid_status CHECK (status IN ('unprocessed', 'processed')), 
    CONSTRAINT fk_inbox_items_attachment_id_attachments FOREIGN KEY(attachment_id) REFERENCES attachments (id) ON DELETE SET NULL, 
    CONSTRAINT fk_inbox_items_converted_entity FOREIGN KEY(converted_entity_id, converted_entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE SET NULL, 
    CONSTRAINT fk_inbox_items_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE
);

CREATE INDEX ix_inbox_items_active_status ON inbox_items (status) WHERE deleted_at IS NULL;

CREATE TABLE learning_topics (
    entity_type TEXT DEFAULT 'learning_topic' NOT NULL, 
    track_id UUID NOT NULL, 
    module_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    completed BOOLEAN DEFAULT false NOT NULL, 
    competency_level SMALLINT DEFAULT 0 NOT NULL, 
    next_revision_date DATE, 
    revision_interval_days INTEGER, 
    last_revised_at TIMESTAMP WITH TIME ZONE, 
    recall_confidence SMALLINT, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_learning_topics PRIMARY KEY (id), 
    CONSTRAINT ck_learning_topics_fixed_entity_type CHECK (entity_type = 'learning_topic'), 
    CONSTRAINT ck_learning_topics_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT ck_learning_topics_valid_competency_level CHECK (competency_level BETWEEN 0 AND 5), 
    CONSTRAINT ck_learning_topics_valid_recall_confidence CHECK (recall_confidence IS NULL OR recall_confidence BETWEEN 1 AND 5), 
    CONSTRAINT ck_learning_topics_positive_revision_interval CHECK (revision_interval_days IS NULL OR revision_interval_days >= 1), 
    CONSTRAINT fk_learning_topics_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_learning_topics_module_track FOREIGN KEY(module_id, track_id) REFERENCES learning_modules (id, track_id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_topics_module_order ON learning_topics (module_id, sort_order);

CREATE INDEX ix_learning_topics_next_revision ON learning_topics (next_revision_date);

CREATE TABLE note_links (
    source_note_id UUID NOT NULL, 
    target_note_id UUID NOT NULL, 
    CONSTRAINT pk_note_links PRIMARY KEY (source_note_id, target_note_id), 
    CONSTRAINT ck_note_links_no_self_note_link CHECK (source_note_id <> target_note_id), 
    CONSTRAINT fk_note_links_source_note_id_notes FOREIGN KEY(source_note_id) REFERENCES notes (id) ON DELETE CASCADE, 
    CONSTRAINT fk_note_links_target_note_id_notes FOREIGN KEY(target_note_id) REFERENCES notes (id) ON DELETE CASCADE
);

CREATE INDEX ix_note_links_target_note_id ON note_links (target_note_id);

CREATE TABLE note_revisions (
    note_id UUID NOT NULL, 
    revision_timestamp TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    summary TEXT DEFAULT 'Manual snapshot' NOT NULL, 
    title TEXT NOT NULL, 
    content_html TEXT NOT NULL, 
    content_json JSONB, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_note_revisions PRIMARY KEY (id), 
    CONSTRAINT fk_note_revisions_note_id_notes FOREIGN KEY(note_id) REFERENCES notes (id) ON DELETE CASCADE
);

CREATE INDEX ix_note_revisions_note_ts_desc ON note_revisions (note_id, revision_timestamp DESC);

CREATE TABLE note_tags (
    note_id UUID NOT NULL, 
    tag_id UUID NOT NULL, 
    CONSTRAINT pk_note_tags PRIMARY KEY (note_id, tag_id), 
    CONSTRAINT fk_note_tags_note_id_notes FOREIGN KEY(note_id) REFERENCES notes (id) ON DELETE CASCADE, 
    CONSTRAINT fk_note_tags_tag_id_tags FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE TABLE resource_tags (
    resource_id UUID NOT NULL, 
    tag_id UUID NOT NULL, 
    CONSTRAINT pk_resource_tags PRIMARY KEY (resource_id, tag_id), 
    CONSTRAINT fk_resource_tags_resource_id_resources FOREIGN KEY(resource_id) REFERENCES resources (id) ON DELETE CASCADE, 
    CONSTRAINT fk_resource_tags_tag_id_tags FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE TABLE learning_activities (
    topic_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    kind TEXT NOT NULL, 
    completed BOOLEAN DEFAULT false NOT NULL, 
    resource_id UUID, 
    note_id UUID, 
    estimated_minutes INTEGER, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_learning_activities PRIMARY KEY (id), 
    CONSTRAINT ck_learning_activities_valid_kind CHECK (kind IN ('video', 'reading', 'exercise', 'project', 'notes')), 
    CONSTRAINT ck_learning_activities_nonnegative_estimate CHECK (estimated_minutes IS NULL OR estimated_minutes >= 0), 
    CONSTRAINT fk_learning_activities_note_id_notes FOREIGN KEY(note_id) REFERENCES notes (id) ON DELETE SET NULL, 
    CONSTRAINT fk_learning_activities_resource_id_resources FOREIGN KEY(resource_id) REFERENCES resources (id) ON DELETE SET NULL, 
    CONSTRAINT fk_learning_activities_topic_id_learning_topics FOREIGN KEY(topic_id) REFERENCES learning_topics (id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_activities_topic ON learning_activities (topic_id, sort_order);

CREATE TABLE learning_practice_questions (
    topic_id UUID NOT NULL, 
    prompt TEXT NOT NULL, 
    answer TEXT DEFAULT '' NOT NULL, 
    difficulty TEXT DEFAULT 'medium' NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_learning_practice_questions PRIMARY KEY (id), 
    CONSTRAINT ck_learning_practice_questions_valid_difficulty CHECK (difficulty IN ('easy', 'medium', 'hard')), 
    CONSTRAINT ck_learning_practice_questions_prompt_nonempty CHECK (char_length(trim(prompt)) > 0), 
    CONSTRAINT fk_learning_practice_questions_topic_id_learning_topics FOREIGN KEY(topic_id) REFERENCES learning_topics (id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_practice_questions_topic ON learning_practice_questions (topic_id, sort_order);

CREATE TABLE learning_revision_attempts (
    topic_id UUID NOT NULL, 
    attempted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    confidence SMALLINT NOT NULL, 
    notes TEXT DEFAULT '' NOT NULL, 
    next_date DATE NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_learning_revision_attempts PRIMARY KEY (id), 
    CONSTRAINT ck_learning_revision_attempts_valid_confidence CHECK (confidence BETWEEN 1 AND 5), 
    CONSTRAINT fk_learning_revision_attempts_topic_id_learning_topics FOREIGN KEY(topic_id) REFERENCES learning_topics (id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_revision_attempts_topic_ts ON learning_revision_attempts (topic_id, attempted_at DESC);

CREATE TABLE learning_sessions (
    track_id UUID NOT NULL, 
    topic_id UUID NOT NULL, 
    start_time TIMESTAMP WITH TIME ZONE NOT NULL, 
    end_time TIMESTAMP WITH TIME ZONE NOT NULL, 
    duration_minutes INTEGER NOT NULL, 
    objective TEXT DEFAULT '' NOT NULL, 
    summary TEXT DEFAULT '' NOT NULL, 
    understood TEXT DEFAULT '' NOT NULL, 
    doubts TEXT DEFAULT '' NOT NULL, 
    next_action TEXT DEFAULT '' NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_learning_sessions PRIMARY KEY (id), 
    CONSTRAINT ck_learning_sessions_nonnegative_duration CHECK (duration_minutes >= 0), 
    CONSTRAINT ck_learning_sessions_end_after_start CHECK (end_time >= start_time), 
    CONSTRAINT fk_learning_sessions_topic_id_learning_topics FOREIGN KEY(topic_id) REFERENCES learning_topics (id) ON DELETE CASCADE, 
    CONSTRAINT fk_learning_sessions_track_id_learning_tracks FOREIGN KEY(track_id) REFERENCES learning_tracks (id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_sessions_start_desc ON learning_sessions (start_time DESC);

CREATE TABLE tasks (
    entity_type TEXT DEFAULT 'task' NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    status TEXT DEFAULT 'todo' NOT NULL, 
    priority TEXT DEFAULT 'medium' NOT NULL, 
    due_date DATE, 
    scheduled_date DATE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    estimated_minutes INTEGER, 
    actual_minutes INTEGER, 
    project_id UUID, 
    goal_id UUID, 
    learning_topic_id UUID, 
    recurrence_config JSONB, 
    pinned_today BOOLEAN DEFAULT false NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT 1 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_tasks PRIMARY KEY (id), 
    CONSTRAINT ck_tasks_fixed_entity_type CHECK (entity_type = 'task'), 
    CONSTRAINT ck_tasks_valid_priority CHECK (priority IN ('urgent', 'high', 'medium', 'low', 'none')), 
    CONSTRAINT ck_tasks_valid_recurrence_shape CHECK (recurrence_config IS NULL OR (jsonb_typeof(recurrence_config) = 'object' AND recurrence_config ? 'frequency' AND recurrence_config->>'frequency' IN ('daily','weekly','monthly'))), 
    CONSTRAINT ck_tasks_valid_status CHECK (status IN ('backlog', 'todo', 'in_progress', 'in_review', 'done')), 
    CONSTRAINT ck_tasks_nonnegative_actual CHECK (actual_minutes IS NULL OR actual_minutes >= 0), 
    CONSTRAINT ck_tasks_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT ck_tasks_nonnegative_estimate CHECK (estimated_minutes IS NULL OR estimated_minutes >= 0), 
    CONSTRAINT fk_tasks_goal_id_goals FOREIGN KEY(goal_id) REFERENCES goals (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tasks_entity_registry FOREIGN KEY(id, entity_type) REFERENCES workspace_entities (id, entity_type) ON DELETE CASCADE, 
    CONSTRAINT fk_tasks_learning_topic_id_learning_topics FOREIGN KEY(learning_topic_id) REFERENCES learning_topics (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tasks_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_tasks_active_status_due ON tasks (status, due_date) WHERE deleted_at IS NULL;

CREATE INDEX ix_tasks_project_active ON tasks (project_id) WHERE deleted_at IS NULL;

CREATE INDEX ix_tasks_scheduled_active ON tasks (scheduled_date) WHERE deleted_at IS NULL;

CREATE TABLE focus_sessions (
    title TEXT NOT NULL, 
    focus_duration_minutes INTEGER NOT NULL, 
    break_duration_minutes INTEGER NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    ended_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    elapsed_seconds INTEGER NOT NULL, 
    status TEXT NOT NULL, 
    task_id UUID, 
    topic_id UUID, 
    notes TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_focus_sessions PRIMARY KEY (id), 
    CONSTRAINT ck_focus_sessions_valid_status CHECK (status IN ('completed', 'ended_early')), 
    CONSTRAINT ck_focus_sessions_nonnegative_break_minutes CHECK (break_duration_minutes >= 0), 
    CONSTRAINT ck_focus_sessions_nonnegative_elapsed CHECK (elapsed_seconds >= 0), 
    CONSTRAINT ck_focus_sessions_ended_after_started CHECK (ended_at >= started_at), 
    CONSTRAINT ck_focus_sessions_positive_focus_minutes CHECK (focus_duration_minutes > 0), 
    CONSTRAINT fk_focus_sessions_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE SET NULL, 
    CONSTRAINT fk_focus_sessions_topic_id_learning_topics FOREIGN KEY(topic_id) REFERENCES learning_topics (id) ON DELETE SET NULL
);

CREATE INDEX ix_focus_sessions_ended_at_desc ON focus_sessions (ended_at DESC);

CREATE TABLE task_dependencies (
    task_id UUID NOT NULL, 
    depends_on_task_id UUID NOT NULL, 
    CONSTRAINT pk_task_dependencies PRIMARY KEY (task_id, depends_on_task_id), 
    CONSTRAINT ck_task_dependencies_no_self_dependency CHECK (task_id <> depends_on_task_id), 
    CONSTRAINT fk_task_dependencies_depends_on_task_id_tasks FOREIGN KEY(depends_on_task_id) REFERENCES tasks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_task_dependencies_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE
);

CREATE INDEX ix_task_dependencies_depends_on ON task_dependencies (depends_on_task_id);

CREATE TABLE task_subtasks (
    task_id UUID NOT NULL, 
    title TEXT NOT NULL, 
    completed BOOLEAN DEFAULT false NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_task_subtasks PRIMARY KEY (id), 
    CONSTRAINT ck_task_subtasks_title_nonempty CHECK (char_length(trim(title)) > 0), 
    CONSTRAINT fk_task_subtasks_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE
);

CREATE INDEX ix_task_subtasks_task_order ON task_subtasks (task_id, sort_order);

CREATE TABLE task_tags (
    task_id UUID NOT NULL, 
    tag_id UUID NOT NULL, 
    CONSTRAINT pk_task_tags PRIMARY KEY (task_id, tag_id), 
    CONSTRAINT fk_task_tags_tag_id_tags FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE, 
    CONSTRAINT fk_task_tags_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE
);

CREATE OR REPLACE FUNCTION public.sirius_set_updated_at()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.sirius_set_updated_at_and_version()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.updated_at := now();
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.sirius_prevent_hierarchy_cycle()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_parent_col text := TG_ARGV[0];
            v_parent_id uuid;
            v_cycle boolean;
        BEGIN
            EXECUTE format('SELECT ($1).%I', v_parent_col) INTO v_parent_id USING NEW;
            IF v_parent_id IS NULL THEN
                RETURN NEW;
            END IF;
            IF v_parent_id = NEW.id THEN
                RAISE EXCEPTION 'Self-parenting is prohibited on %.% (id=%)',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, NEW.id
                    USING ERRCODE = 'check_violation';
            END IF;

            EXECUTE format(
                'WITH RECURSIVE ancestors AS (
                    SELECT id, %1$I AS parent_val, 1 AS depth
                    FROM %2$I.%3$I
                    WHERE id = $1
                    UNION ALL
                    SELECT t.id, t.%1$I AS parent_val, a.depth + 1
                    FROM %2$I.%3$I t
                    JOIN ancestors a ON t.id = a.parent_val
                    WHERE a.parent_val IS NOT NULL AND a.depth < 128
                )
                SELECT EXISTS (SELECT 1 FROM ancestors WHERE id = $2 OR depth >= 128)',
                v_parent_col, TG_TABLE_SCHEMA, TG_TABLE_NAME
            )
            INTO v_cycle
            USING v_parent_id, NEW.id;

            IF v_cycle THEN
                RAISE EXCEPTION 'Cyclic hierarchy detected on %.% (id=%, parent=%)',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, NEW.id, v_parent_id
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.sirius_prevent_dag_cycle()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_src_col text := TG_ARGV[0];
            v_dst_col text := TG_ARGV[1];
            v_src_id uuid;
            v_dst_id uuid;
            v_cycle boolean;
        BEGIN
            EXECUTE format('SELECT ($1).%I, ($1).%I', v_src_col, v_dst_col)
                INTO v_src_id, v_dst_id
                USING NEW;

            IF v_src_id = v_dst_id THEN
                RAISE EXCEPTION 'Self-edge is prohibited on %.% (id=%)',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, v_src_id
                    USING ERRCODE = 'check_violation';
            END IF;

            EXECUTE format(
                'WITH RECURSIVE reachable AS (
                    SELECT %2$I AS next_id, ARRAY[%1$I, %2$I] AS path, 1 AS depth
                    FROM %3$I.%4$I
                    WHERE %1$I = $1
                    UNION ALL
                    SELECT e.%2$I, r.path || e.%2$I, r.depth + 1
                    FROM %3$I.%4$I e
                    JOIN reachable r ON e.%1$I = r.next_id
                    WHERE NOT (e.%2$I = ANY(r.path)) AND r.depth < 128
                )
                SELECT EXISTS (SELECT 1 FROM reachable WHERE next_id = $2 OR depth >= 128)',
                v_src_col, v_dst_col, TG_TABLE_SCHEMA, TG_TABLE_NAME
            )
            INTO v_cycle
            USING v_dst_id, v_src_id;

            IF v_cycle THEN
                RAISE EXCEPTION 'Cyclic dependency detected on %.% (% -> %)',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, v_src_id, v_dst_id
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.sirius_validate_custom_db_cell_value()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_prop_type text;
            v_rel_target text;
            v_populated_slots integer;
        BEGIN
            SELECT property_type, relation_target
            INTO v_prop_type, v_rel_target
            FROM public.custom_database_properties
            WHERE id = NEW.property_id AND database_id = NEW.database_id;

            IF v_prop_type IS NULL THEN
                RAISE EXCEPTION 'Property % not found in database %',
                    NEW.property_id, NEW.database_id
                    USING ERRCODE = 'foreign_key_violation';
            END IF;

            v_populated_slots :=
                (CASE WHEN NEW.value_text IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_number IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_boolean IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_date IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_json IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_relation_entity_id IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN NEW.value_attachment_id IS NOT NULL THEN 1 ELSE 0 END);

            IF v_populated_slots = 0 THEN
                RETURN NEW;
            END IF;

            IF v_populated_slots > 1 THEN
                RAISE EXCEPTION 'Custom database cell (%) may populate only one typed slot',
                    NEW.id USING ERRCODE = 'check_violation';
            END IF;

            IF v_prop_type IN ('text', 'long_text', 'select', 'status') THEN
                IF NEW.value_text IS NULL THEN
                    RAISE EXCEPTION 'Property type % requires value_text', v_prop_type
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'url' THEN
                IF NEW.value_text IS NULL OR NEW.value_text !~* '^https?://' THEN
                    RAISE EXCEPTION 'Property type url requires HTTP(S) value_text'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'number' THEN
                IF NEW.value_number IS NULL THEN
                    RAISE EXCEPTION 'Property type number requires value_number'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'date' THEN
                IF NEW.value_date IS NULL THEN
                    RAISE EXCEPTION 'Property type date requires value_date'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'checkbox' THEN
                IF NEW.value_boolean IS NULL THEN
                    RAISE EXCEPTION 'Property type checkbox requires value_boolean'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'multi_select' THEN
                IF NEW.value_json IS NULL OR jsonb_typeof(NEW.value_json) <> 'array' THEN
                    RAISE EXCEPTION 'Property type multi_select requires a JSONB array in value_json'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'relation' THEN
                IF NEW.value_relation_entity_id IS NULL THEN
                    RAISE EXCEPTION 'Property type relation requires value_relation_entity_id'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF v_rel_target IS NOT NULL AND (
                    (v_rel_target = 'resources' AND NEW.value_relation_entity_type <> 'resource') OR
                    (v_rel_target = 'notes' AND NEW.value_relation_entity_type <> 'note') OR
                    (v_rel_target = 'tasks' AND NEW.value_relation_entity_type <> 'task') OR
                    (v_rel_target = 'projects' AND NEW.value_relation_entity_type <> 'project')
                ) THEN
                    RAISE EXCEPTION 'Relation cell type % does not match property relation_target %',
                        NEW.value_relation_entity_type, v_rel_target
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF v_prop_type = 'file' THEN
                IF NEW.value_attachment_id IS NULL THEN
                    RAISE EXCEPTION 'Property type file requires value_attachment_id'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        -- updated_at triggers (timestamp-only mutable tables)
        CREATE TRIGGER trg_custom_database_records_updated_at
            BEFORE UPDATE ON public.custom_database_records
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_learning_modules_updated_at
            BEFORE UPDATE ON public.learning_modules
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_learning_sessions_updated_at
            BEFORE UPDATE ON public.learning_sessions
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_learning_topics_updated_at
            BEFORE UPDATE ON public.learning_topics
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_owners_updated_at
            BEFORE UPDATE ON public.owners
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_review_reflections_updated_at
            BEFORE UPDATE ON public.review_reflections
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_saved_custom_views_updated_at
            BEFORE UPDATE ON public.saved_custom_views
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
        CREATE TRIGGER trg_tags_updated_at
            BEFORE UPDATE ON public.tags
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();

        -- updated_at + optimistic version triggers
        CREATE TRIGGER trg_attachments_touch
            BEFORE UPDATE ON public.attachments
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_calendar_events_touch
            BEFORE UPDATE ON public.calendar_events
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_collections_touch
            BEFORE UPDATE ON public.collections
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_custom_databases_touch
            BEFORE UPDATE ON public.custom_databases
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_goals_touch
            BEFORE UPDATE ON public.goals
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_inbox_items_touch
            BEFORE UPDATE ON public.inbox_items
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_learning_tracks_touch
            BEFORE UPDATE ON public.learning_tracks
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_notes_touch
            BEFORE UPDATE ON public.notes
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_projects_touch
            BEFORE UPDATE ON public.projects
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_resources_touch
            BEFORE UPDATE ON public.resources
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_tasks_touch
            BEFORE UPDATE ON public.tasks
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
        CREATE TRIGGER trg_workspace_preferences_touch
            BEFORE UPDATE ON public.workspace_preferences
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();

        -- Hierarchy & DAG cycle-prevention triggers
        CREATE TRIGGER trg_collections_no_cycle
            BEFORE INSERT OR UPDATE OF parent_id ON public.collections
            FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_id');
        CREATE TRIGGER trg_notes_no_cycle
            BEFORE INSERT OR UPDATE OF parent_id ON public.notes
            FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_id');
        CREATE TRIGGER trg_goals_no_cycle
            BEFORE INSERT OR UPDATE OF parent_goal_id ON public.goals
            FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_goal_id');
        CREATE TRIGGER trg_task_dependencies_no_cycle
            BEFORE INSERT OR UPDATE ON public.task_dependencies
            FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_dag_cycle('task_id', 'depends_on_task_id');
        CREATE TRIGGER trg_learning_track_prerequisites_no_cycle
            BEFORE INSERT OR UPDATE ON public.learning_track_prerequisites
            FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_dag_cycle('track_id', 'prerequisite_track_id');

        -- Custom database typed cell validation trigger
        CREATE TRIGGER trg_custom_db_cell_value_check
            BEFORE INSERT OR UPDATE ON public.custom_database_record_values
            FOR EACH ROW EXECUTE FUNCTION public.sirius_validate_custom_db_cell_value();;

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE TABLE auth_rate_limit_buckets (
    bucket_key TEXT NOT NULL, 
    scope TEXT NOT NULL, 
    window_started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    failure_count INTEGER DEFAULT 0 NOT NULL, 
    pending_attempts INTEGER DEFAULT 0 NOT NULL, 
    locked_until TIMESTAMP WITH TIME ZONE, 
    total_throttles INTEGER DEFAULT 0 NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_auth_rate_limit_buckets PRIMARY KEY (bucket_key), 
    CONSTRAINT ck_auth_rate_limit_buckets_valid_scope CHECK (scope IN ('ip', 'global')), 
    CONSTRAINT ck_auth_rate_limit_buckets_bucket_key_nonempty CHECK (char_length(trim(bucket_key)) > 0), 
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_failures CHECK (failure_count >= 0), 
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_pending CHECK (pending_attempts >= 0), 
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_throttles CHECK (total_throttles >= 0)
);

CREATE INDEX ix_auth_rate_limit_buckets_updated_at ON auth_rate_limit_buckets (updated_at);

CREATE INDEX ix_login_attempts_ip_attempted_at ON login_attempts (ip_address, attempted_at DESC);

ALTER TABLE owner_sessions ADD COLUMN csrf_nonce TEXT NOT NULL;

ALTER TABLE owner_sessions ADD COLUMN credential_version INTEGER DEFAULT 1 NOT NULL;

ALTER TABLE owner_sessions ADD COLUMN device_summary TEXT;

CREATE INDEX ix_owner_sessions_expires_at ON owner_sessions (expires_at);

ALTER TABLE owner_sessions ADD CONSTRAINT ck_owner_sessions_positive_credential_version CHECK (credential_version >= 1);

ALTER TABLE owner_sessions ADD CONSTRAINT ck_owner_sessions_nonempty_csrf_nonce CHECK (char_length(csrf_nonce) >= 32);

ALTER TABLE owners ADD COLUMN credential_version INTEGER DEFAULT 1 NOT NULL;

ALTER TABLE owners ADD CONSTRAINT ck_owners_positive_credential_version CHECK (credential_version >= 1);

ALTER TABLE security_events ADD COLUMN outcome TEXT DEFAULT 'info' NOT NULL;

ALTER TABLE security_events ADD COLUMN client_ip TEXT;

ALTER TABLE security_events ADD COLUMN request_id TEXT;

ALTER TABLE security_events ADD CONSTRAINT ck_security_events_valid_outcome CHECK (outcome IN ('success', 'failure', 'denied', 'info'));

CREATE INDEX ix_security_events_event_type_ts ON security_events (event_type, occurred_at DESC);

CREATE TRIGGER trg_auth_rate_limit_buckets_updated_at
            BEFORE UPDATE ON public.auth_rate_limit_buckets
            FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

CREATE TABLE owner_bootstrap_tokens (
    token_hash TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    consumed_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    issued_by_host TEXT, 
    consumed_by_ip TEXT, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_owner_bootstrap_tokens PRIMARY KEY (id), 
    CONSTRAINT ck_owner_bootstrap_tokens_valid_token_hash_len CHECK (char_length(token_hash) = 64), 
    CONSTRAINT ck_owner_bootstrap_tokens_not_consumed_and_revoked CHECK (consumed_at IS NULL OR revoked_at IS NULL), 
    CONSTRAINT ck_owner_bootstrap_tokens_expires_after_created CHECK (expires_at > created_at), 
    CONSTRAINT uq_owner_bootstrap_tokens_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_owner_bootstrap_tokens_active ON owner_bootstrap_tokens (expires_at) WHERE consumed_at IS NULL AND revoked_at IS NULL;

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

-- Running upgrade 0003 -> 0004

CREATE TABLE api_idempotency_keys (
    scope_key TEXT NOT NULL, 
    idempotency_key TEXT NOT NULL, 
    request_hash TEXT NOT NULL, 
    response_status INTEGER NOT NULL, 
    response_body JSONB DEFAULT '{}'::jsonb NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_api_idempotency_keys PRIMARY KEY (id), 
    CONSTRAINT ck_api_idempotency_keys_valid_request_hash_len CHECK (char_length(request_hash) = 64), 
    CONSTRAINT ck_api_idempotency_keys_idempotency_key_len CHECK (char_length(trim(idempotency_key)) BETWEEN 1 AND 255), 
    CONSTRAINT ck_api_idempotency_keys_scope_key_nonempty CHECK (char_length(trim(scope_key)) > 0), 
    CONSTRAINT ck_api_idempotency_keys_expires_after_created CHECK (expires_at > created_at), 
    CONSTRAINT ck_api_idempotency_keys_valid_response_status CHECK (response_status BETWEEN 200 AND 299), 
    CONSTRAINT uq_api_idempotency_scope_key UNIQUE (scope_key, idempotency_key)
);

CREATE INDEX ix_api_idempotency_keys_expires_at ON api_idempotency_keys (expires_at);

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

-- Running upgrade 0004 -> 0005

ALTER TABLE custom_database_records ADD COLUMN version INTEGER DEFAULT 1 NOT NULL;

ALTER TABLE custom_database_records ADD CONSTRAINT ck_custom_database_records_ck_custom_database_records_v_c6e1 CHECK (version >= 1);

DROP TRIGGER IF EXISTS trg_custom_database_records_updated_at ON public.custom_database_records;;

CREATE TRIGGER trg_custom_database_records_touch
                BEFORE UPDATE ON public.custom_database_records
                FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();;

ALTER TABLE learning_modules ADD COLUMN version INTEGER DEFAULT 1 NOT NULL;

ALTER TABLE learning_modules ADD CONSTRAINT ck_learning_modules_ck_learning_modules_valid_version CHECK (version >= 1);

DROP TRIGGER IF EXISTS trg_learning_modules_updated_at ON public.learning_modules;;

CREATE TRIGGER trg_learning_modules_touch
                BEFORE UPDATE ON public.learning_modules
                FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();;

ALTER TABLE learning_topics ADD COLUMN version INTEGER DEFAULT 1 NOT NULL;

ALTER TABLE learning_topics ADD CONSTRAINT ck_learning_topics_ck_learning_topics_valid_version CHECK (version >= 1);

DROP TRIGGER IF EXISTS trg_learning_topics_updated_at ON public.learning_topics;;

CREATE TRIGGER trg_learning_topics_touch
                BEFORE UPDATE ON public.learning_topics
                FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();;

UPDATE alembic_version SET version_num='0005' WHERE alembic_version.version_num = '0004';

-- Running upgrade 0005 -> 0006

ALTER TABLE file_objects ADD COLUMN integrity_status TEXT DEFAULT 'unknown' NOT NULL;

ALTER TABLE file_objects ADD COLUMN integrity_error TEXT;

ALTER TABLE file_objects ADD COLUMN verified_page_count INTEGER;

ALTER TABLE file_objects ADD COLUMN orphaned_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE file_objects DROP CONSTRAINT ck_file_objects_valid_upload_status;

ALTER TABLE file_objects ADD CONSTRAINT ck_file_objects_valid_upload_status CHECK (upload_status IN ('pending', 'ready', 'orphaned', 'pending_deletion', 'missing', 'corrupted', 'quarantined'));

ALTER TABLE file_objects ADD CONSTRAINT ck_file_objects_valid_integrity_status CHECK (integrity_status IN ('unknown', 'verified', 'missing', 'corrupted'));

ALTER TABLE file_objects ADD CONSTRAINT ck_file_objects_positive_verified_page_count CHECK (verified_page_count IS NULL OR verified_page_count >= 1);

CREATE INDEX ix_file_objects_upload_status ON file_objects (upload_status);

CREATE TABLE storage_upload_reservations (
    status TEXT DEFAULT 'active' NOT NULL,
    declared_bytes BIGINT NOT NULL,
    reserved_bytes BIGINT NOT NULL,
    staging_key TEXT NOT NULL,
    owner_token TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    released_at TIMESTAMP WITH TIME ZONE,
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT pk_storage_upload_reservations PRIMARY KEY (id),
    CONSTRAINT ck_storage_upload_reservations_valid_reservation_status CHECK (status IN ('active', 'committed', 'released', 'expired')),
    CONSTRAINT ck_storage_upload_reservations_nonnegative_declared_bytes CHECK (declared_bytes >= 0),
    CONSTRAINT ck_storage_upload_reservations_nonnegative_reserved_bytes CHECK (reserved_bytes >= 0),
    CONSTRAINT ck_storage_upload_reservations_nonempty_staging_key CHECK (char_length(trim(staging_key)) > 0),
    CONSTRAINT uq_storage_upload_reservations_staging_key UNIQUE (staging_key)
);

CREATE INDEX ix_storage_upload_reservations_active_expires ON storage_upload_reservations (expires_at) WHERE status = 'active';

CREATE TABLE storage_quarantine_records (
    quarantine_key TEXT NOT NULL,
    original_name TEXT NOT NULL,
    claimed_mime_type TEXT NOT NULL,
    detected_kind TEXT,
    content_hash TEXT,
    byte_size BIGINT NOT NULL,
    reason_code TEXT NOT NULL,
    reason_detail TEXT NOT NULL,
    status TEXT DEFAULT 'quarantined' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    purged_at TIMESTAMP WITH TIME ZONE,
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT pk_storage_quarantine_records PRIMARY KEY (id),
    CONSTRAINT ck_storage_quarantine_records_valid_quarantine_status CHECK (status IN ('quarantined', 'purged', 'missing')),
    CONSTRAINT ck_storage_quarantine_records_nonnegative_quarantine_bytes CHECK (byte_size >= 0),
    CONSTRAINT ck_storage_quarantine_records_nonempty_quarantine_key CHECK (char_length(trim(quarantine_key)) > 0),
    CONSTRAINT uq_storage_quarantine_records_quarantine_key UNIQUE (quarantine_key)
);

CREATE INDEX ix_storage_quarantine_records_active_expires ON storage_quarantine_records (expires_at) WHERE status = 'quarantined';

UPDATE alembic_version SET version_num='0006' WHERE alembic_version.version_num = '0005';

COMMIT;

