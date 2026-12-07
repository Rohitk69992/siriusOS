--
-- PostgreSQL database dump
--

\restrict NU7QerC9LgedIRGDRsc3G01UjLypD3mCtlgJbH1mqhcoaUA1UhzHNWnXQbZgXRP

-- Dumped from database version 18.4
-- Dumped by pg_dump version 18.4

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: sirius_prevent_dag_cycle(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sirius_prevent_dag_cycle() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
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
        $_$;


--
-- Name: sirius_prevent_hierarchy_cycle(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sirius_prevent_hierarchy_cycle() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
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
        $_$;


--
-- Name: sirius_set_updated_at(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sirius_set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END;
        $$;


--
-- Name: sirius_set_updated_at_and_version(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sirius_set_updated_at_and_version() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            NEW.updated_at := now();
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END;
        $$;


--
-- Name: sirius_validate_custom_db_cell_value(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sirius_validate_custom_db_cell_value() RETURNS trigger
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


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: activity_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activity_records (
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id text NOT NULL,
    entity_title text NOT NULL,
    details text,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_activity_records_valid_activity_entity_type CHECK ((entity_type = ANY (ARRAY['resource'::text, 'note'::text, 'task'::text, 'project'::text, 'collection'::text, 'attachment'::text, 'learning_track'::text, 'learning_topic'::text, 'goal'::text, 'database'::text, 'calendar_event'::text, 'inbox'::text])))
);


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: api_idempotency_keys; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.api_idempotency_keys (
    scope_key text NOT NULL,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    response_status integer NOT NULL,
    response_body jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_api_idempotency_keys_expires_after_created CHECK ((expires_at > created_at)),
    CONSTRAINT ck_api_idempotency_keys_idempotency_key_len CHECK (((char_length(TRIM(BOTH FROM idempotency_key)) >= 1) AND (char_length(TRIM(BOTH FROM idempotency_key)) <= 255))),
    CONSTRAINT ck_api_idempotency_keys_scope_key_nonempty CHECK ((char_length(TRIM(BOTH FROM scope_key)) > 0)),
    CONSTRAINT ck_api_idempotency_keys_valid_request_hash_len CHECK ((char_length(request_hash) = 64)),
    CONSTRAINT ck_api_idempotency_keys_valid_response_status CHECK (((response_status >= 200) AND (response_status <= 299)))
);


--
-- Name: attachment_tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.attachment_tags (
    attachment_id uuid NOT NULL,
    tag_id uuid NOT NULL
);


--
-- Name: attachments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.attachments (
    entity_type text DEFAULT 'attachment'::text NOT NULL,
    file_object_id uuid,
    name text NOT NULL,
    original_name text NOT NULL,
    mime_type text DEFAULT 'application/octet-stream'::text NOT NULL,
    size_bytes bigint NOT NULL,
    file_kind text NOT NULL,
    content_hash text NOT NULL,
    collection_id uuid,
    last_read_page integer,
    total_pages integer,
    reading_progress_pct numeric(5,2),
    extracted_text_snippet text,
    favorite boolean DEFAULT false NOT NULL,
    last_opened_at timestamp with time zone,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_attachments_fixed_entity_type CHECK ((entity_type = 'attachment'::text)),
    CONSTRAINT ck_attachments_last_page_within_total CHECK (((last_read_page IS NULL) OR (total_pages IS NULL) OR (last_read_page <= total_pages))),
    CONSTRAINT ck_attachments_nonnegative_size_bytes CHECK ((size_bytes >= 0)),
    CONSTRAINT ck_attachments_positive_last_read_page CHECK (((last_read_page IS NULL) OR (last_read_page >= 1))),
    CONSTRAINT ck_attachments_positive_total_pages CHECK (((total_pages IS NULL) OR (total_pages >= 1))),
    CONSTRAINT ck_attachments_valid_file_kind CHECK ((file_kind = ANY (ARRAY['pdf'::text, 'image'::text, 'markdown'::text, 'text'::text, 'doc'::text, 'presentation'::text, 'spreadsheet'::text, 'other'::text]))),
    CONSTRAINT ck_attachments_valid_reading_pct CHECK (((reading_progress_pct IS NULL) OR ((reading_progress_pct >= (0)::numeric) AND (reading_progress_pct <= (100)::numeric))))
);


--
-- Name: auth_rate_limit_buckets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_rate_limit_buckets (
    bucket_key text NOT NULL,
    scope text NOT NULL,
    window_started_at timestamp with time zone DEFAULT now() NOT NULL,
    failure_count integer DEFAULT 0 NOT NULL,
    pending_attempts integer DEFAULT 0 NOT NULL,
    locked_until timestamp with time zone,
    total_throttles integer DEFAULT 0 NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_auth_rate_limit_buckets_bucket_key_nonempty CHECK ((char_length(TRIM(BOTH FROM bucket_key)) > 0)),
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_failures CHECK ((failure_count >= 0)),
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_pending CHECK ((pending_attempts >= 0)),
    CONSTRAINT ck_auth_rate_limit_buckets_nonnegative_throttles CHECK ((total_throttles >= 0)),
    CONSTRAINT ck_auth_rate_limit_buckets_valid_scope CHECK ((scope = ANY (ARRAY['ip'::text, 'global'::text])))
);


--
-- Name: calendar_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.calendar_events (
    entity_type text DEFAULT 'calendar_event'::text NOT NULL,
    title text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    event_date date NOT NULL,
    start_time time without time zone,
    end_time time without time zone,
    all_day boolean DEFAULT false NOT NULL,
    category text DEFAULT 'personal'::text NOT NULL,
    linked_entity_type text,
    linked_entity_id uuid,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_calendar_events_end_after_start_time CHECK (((all_day = true) OR (start_time IS NULL) OR (end_time IS NULL) OR (end_time >= start_time))),
    CONSTRAINT ck_calendar_events_fixed_entity_type CHECK ((entity_type = 'calendar_event'::text)),
    CONSTRAINT ck_calendar_events_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0)),
    CONSTRAINT ck_calendar_events_valid_category CHECK ((category = ANY (ARRAY['personal'::text, 'academic'::text, 'project'::text, 'revision'::text, 'deadline'::text]))),
    CONSTRAINT ck_calendar_events_valid_linked_entity_pair CHECK ((((linked_entity_id IS NULL) AND (linked_entity_type IS NULL)) OR ((linked_entity_id IS NOT NULL) AND (linked_entity_type = ANY (ARRAY['resource'::text, 'note'::text, 'task'::text, 'project'::text, 'collection'::text, 'attachment'::text, 'learning_track'::text, 'learning_topic'::text, 'goal'::text, 'database'::text, 'calendar_event'::text, 'inbox'::text])))))
);


--
-- Name: collections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.collections (
    entity_type text DEFAULT 'collection'::text NOT NULL,
    name text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    icon text DEFAULT 'Folder'::text NOT NULL,
    color text,
    parent_id uuid,
    favorite boolean DEFAULT false NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_collections_fixed_entity_type CHECK ((entity_type = 'collection'::text)),
    CONSTRAINT ck_collections_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0)),
    CONSTRAINT ck_collections_no_self_parent CHECK (((parent_id IS NULL) OR (parent_id <> id)))
);


--
-- Name: custom_database_properties; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_database_properties (
    database_id uuid NOT NULL,
    property_key text NOT NULL,
    name text NOT NULL,
    property_type text NOT NULL,
    options_json jsonb,
    relation_target text,
    width_px integer,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_custom_database_properties_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0)),
    CONSTRAINT ck_custom_database_properties_positive_width CHECK (((width_px IS NULL) OR (width_px > 0))),
    CONSTRAINT ck_custom_database_properties_prop_key_nonempty CHECK ((char_length(TRIM(BOTH FROM property_key)) > 0)),
    CONSTRAINT ck_custom_database_properties_valid_property_type CHECK ((property_type = ANY (ARRAY['text'::text, 'long_text'::text, 'number'::text, 'date'::text, 'checkbox'::text, 'select'::text, 'multi_select'::text, 'url'::text, 'status'::text, 'relation'::text, 'file'::text]))),
    CONSTRAINT ck_custom_database_properties_valid_relation_target CHECK (((relation_target IS NULL) OR (relation_target = ANY (ARRAY['resources'::text, 'notes'::text, 'tasks'::text, 'projects'::text]))))
);


--
-- Name: custom_database_record_values; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_database_record_values (
    database_id uuid NOT NULL,
    record_id uuid NOT NULL,
    property_id uuid NOT NULL,
    value_text text,
    value_number numeric,
    value_boolean boolean,
    value_date date,
    value_json jsonb,
    value_relation_entity_type text,
    value_relation_entity_id uuid,
    value_attachment_id uuid,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_custom_database_record_values_valid_relation_pair CHECK ((((value_relation_entity_id IS NULL) AND (value_relation_entity_type IS NULL)) OR ((value_relation_entity_id IS NOT NULL) AND (value_relation_entity_type = ANY (ARRAY['resource'::text, 'note'::text, 'task'::text, 'project'::text])))))
);


--
-- Name: custom_database_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_database_records (
    database_id uuid NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: custom_database_views; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_database_views (
    database_id uuid NOT NULL,
    view_key text NOT NULL,
    name text NOT NULL,
    view_type text NOT NULL,
    group_by_property_key text,
    sort_by_property_key text,
    sort_dir text,
    filter_text text,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_custom_database_views_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0)),
    CONSTRAINT ck_custom_database_views_valid_sort_dir CHECK (((sort_dir IS NULL) OR (sort_dir = ANY (ARRAY['asc'::text, 'desc'::text])))),
    CONSTRAINT ck_custom_database_views_valid_view_type CHECK ((view_type = ANY (ARRAY['table'::text, 'gallery'::text, 'board'::text]))),
    CONSTRAINT ck_custom_database_views_view_key_nonempty CHECK ((char_length(TRIM(BOTH FROM view_key)) > 0))
);


--
-- Name: custom_databases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_databases (
    entity_type text DEFAULT 'database'::text NOT NULL,
    name text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    icon text DEFAULT 'Table2'::text NOT NULL,
    favorite boolean DEFAULT false NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_custom_databases_fixed_entity_type CHECK ((entity_type = 'database'::text)),
    CONSTRAINT ck_custom_databases_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0))
);


--
-- Name: entity_relations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.entity_relations (
    source_type text NOT NULL,
    source_id uuid NOT NULL,
    target_type text NOT NULL,
    target_id uuid NOT NULL,
    relation_kind text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_entity_relations_no_self_relation CHECK ((NOT ((source_id = target_id) AND (source_type = target_type)))),
    CONSTRAINT ck_entity_relations_valid_relation_kind CHECK ((relation_kind = ANY (ARRAY['cites'::text, 'documents'::text, 'explains'::text, 'linked_note'::text, 'supports'::text, 'studies'::text, 'uses'::text, 'references'::text, 'documented_by'::text, 'learns_from'::text, 'noted_in'::text, 'attached_file'::text])))
);


--
-- Name: file_objects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.file_objects (
    storage_key text NOT NULL,
    content_hash text NOT NULL,
    byte_size bigint NOT NULL,
    mime_type text DEFAULT 'application/octet-stream'::text NOT NULL,
    upload_status text DEFAULT 'ready'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    verified_at timestamp with time zone,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_file_objects_nonempty_storage_key CHECK ((char_length(TRIM(BOTH FROM storage_key)) > 0)),
    CONSTRAINT ck_file_objects_nonnegative_byte_size CHECK ((byte_size >= 0)),
    CONSTRAINT ck_file_objects_valid_sha256_hash CHECK ((char_length(content_hash) >= 16)),
    CONSTRAINT ck_file_objects_valid_upload_status CHECK ((upload_status = ANY (ARRAY['pending'::text, 'ready'::text, 'orphaned'::text])))
);


--
-- Name: focus_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.focus_sessions (
    title text NOT NULL,
    focus_duration_minutes integer NOT NULL,
    break_duration_minutes integer NOT NULL,
    started_at timestamp with time zone NOT NULL,
    ended_at timestamp with time zone NOT NULL,
    elapsed_seconds integer NOT NULL,
    status text NOT NULL,
    task_id uuid,
    topic_id uuid,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_focus_sessions_ended_after_started CHECK ((ended_at >= started_at)),
    CONSTRAINT ck_focus_sessions_nonnegative_break_minutes CHECK ((break_duration_minutes >= 0)),
    CONSTRAINT ck_focus_sessions_nonnegative_elapsed CHECK ((elapsed_seconds >= 0)),
    CONSTRAINT ck_focus_sessions_positive_focus_minutes CHECK ((focus_duration_minutes > 0)),
    CONSTRAINT ck_focus_sessions_valid_status CHECK ((status = ANY (ARRAY['completed'::text, 'ended_early'::text])))
);


--
-- Name: goal_learning_tracks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goal_learning_tracks (
    goal_id uuid NOT NULL,
    track_id uuid NOT NULL
);


--
-- Name: goal_milestones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goal_milestones (
    goal_id uuid NOT NULL,
    title text NOT NULL,
    description text,
    target_date date,
    completed boolean DEFAULT false NOT NULL,
    completed_at timestamp with time zone,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_goal_milestones_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: goal_projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goal_projects (
    goal_id uuid NOT NULL,
    project_id uuid NOT NULL
);


--
-- Name: goals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goals (
    entity_type text DEFAULT 'goal'::text NOT NULL,
    title text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    horizon text DEFAULT 'quarterly'::text NOT NULL,
    status text DEFAULT 'not_started'::text NOT NULL,
    parent_goal_id uuid,
    target_date date,
    progress_mode text DEFAULT 'tasks'::text NOT NULL,
    manual_progress_pct numeric(5,2),
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_goals_fixed_entity_type CHECK ((entity_type = 'goal'::text)),
    CONSTRAINT ck_goals_no_self_parent CHECK (((parent_goal_id IS NULL) OR (parent_goal_id <> id))),
    CONSTRAINT ck_goals_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0)),
    CONSTRAINT ck_goals_valid_horizon CHECK ((horizon = ANY (ARRAY['long_term'::text, 'yearly'::text, 'quarterly'::text, 'monthly'::text, 'weekly'::text]))),
    CONSTRAINT ck_goals_valid_manual_pct CHECK (((manual_progress_pct IS NULL) OR ((manual_progress_pct >= (0)::numeric) AND (manual_progress_pct <= (100)::numeric)))),
    CONSTRAINT ck_goals_valid_progress_mode CHECK ((progress_mode = ANY (ARRAY['tasks'::text, 'milestones'::text, 'manual'::text]))),
    CONSTRAINT ck_goals_valid_status CHECK ((status = ANY (ARRAY['not_started'::text, 'in_progress'::text, 'at_risk'::text, 'completed'::text, 'archived'::text])))
);


--
-- Name: inbox_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.inbox_items (
    entity_type text DEFAULT 'inbox'::text NOT NULL,
    kind text NOT NULL,
    title text NOT NULL,
    content text DEFAULT ''::text NOT NULL,
    url text,
    source_platform text,
    status text DEFAULT 'unprocessed'::text NOT NULL,
    attachment_id uuid,
    converted_entity_type text,
    converted_entity_id uuid,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_inbox_items_fixed_entity_type CHECK ((entity_type = 'inbox'::text)),
    CONSTRAINT ck_inbox_items_valid_converted_pair CHECK ((((converted_entity_id IS NULL) AND (converted_entity_type IS NULL)) OR ((converted_entity_id IS NOT NULL) AND (converted_entity_type = ANY (ARRAY['resource'::text, 'note'::text, 'task'::text]))))),
    CONSTRAINT ck_inbox_items_valid_kind CHECK ((kind = ANY (ARRAY['url'::text, 'note'::text, 'task_idea'::text, 'file_ref'::text, 'text'::text]))),
    CONSTRAINT ck_inbox_items_valid_platform CHECK (((source_platform IS NULL) OR (source_platform = ANY (ARRAY['youtube'::text, 'linkedin'::text, 'github'::text, 'arxiv'::text, 'medium'::text, 'substack'::text, 'docs'::text, 'local'::text, 'web'::text])))),
    CONSTRAINT ck_inbox_items_valid_status CHECK ((status = ANY (ARRAY['unprocessed'::text, 'processed'::text])))
);


--
-- Name: learning_activities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_activities (
    topic_id uuid NOT NULL,
    title text NOT NULL,
    kind text NOT NULL,
    completed boolean DEFAULT false NOT NULL,
    resource_id uuid,
    note_id uuid,
    estimated_minutes integer,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_learning_activities_nonnegative_estimate CHECK (((estimated_minutes IS NULL) OR (estimated_minutes >= 0))),
    CONSTRAINT ck_learning_activities_valid_kind CHECK ((kind = ANY (ARRAY['video'::text, 'reading'::text, 'exercise'::text, 'project'::text, 'notes'::text])))
);


--
-- Name: learning_modules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_modules (
    track_id uuid NOT NULL,
    title text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_learning_modules_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: learning_practice_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_practice_questions (
    topic_id uuid NOT NULL,
    prompt text NOT NULL,
    answer text DEFAULT ''::text NOT NULL,
    difficulty text DEFAULT 'medium'::text NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_learning_practice_questions_prompt_nonempty CHECK ((char_length(TRIM(BOTH FROM prompt)) > 0)),
    CONSTRAINT ck_learning_practice_questions_valid_difficulty CHECK ((difficulty = ANY (ARRAY['easy'::text, 'medium'::text, 'hard'::text])))
);


--
-- Name: learning_revision_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_revision_attempts (
    topic_id uuid NOT NULL,
    attempted_at timestamp with time zone DEFAULT now() NOT NULL,
    confidence smallint NOT NULL,
    notes text DEFAULT ''::text NOT NULL,
    next_date date NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_learning_revision_attempts_valid_confidence CHECK (((confidence >= 1) AND (confidence <= 5)))
);


--
-- Name: learning_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_sessions (
    track_id uuid NOT NULL,
    topic_id uuid NOT NULL,
    start_time timestamp with time zone NOT NULL,
    end_time timestamp with time zone NOT NULL,
    duration_minutes integer NOT NULL,
    objective text DEFAULT ''::text NOT NULL,
    summary text DEFAULT ''::text NOT NULL,
    understood text DEFAULT ''::text NOT NULL,
    doubts text DEFAULT ''::text NOT NULL,
    next_action text DEFAULT ''::text NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_learning_sessions_end_after_start CHECK ((end_time >= start_time)),
    CONSTRAINT ck_learning_sessions_nonnegative_duration CHECK ((duration_minutes >= 0))
);


--
-- Name: learning_topics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_topics (
    entity_type text DEFAULT 'learning_topic'::text NOT NULL,
    track_id uuid NOT NULL,
    module_id uuid NOT NULL,
    title text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    completed boolean DEFAULT false NOT NULL,
    competency_level smallint DEFAULT 0 NOT NULL,
    next_revision_date date,
    revision_interval_days integer,
    last_revised_at timestamp with time zone,
    recall_confidence smallint,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_learning_topics_fixed_entity_type CHECK ((entity_type = 'learning_topic'::text)),
    CONSTRAINT ck_learning_topics_positive_revision_interval CHECK (((revision_interval_days IS NULL) OR (revision_interval_days >= 1))),
    CONSTRAINT ck_learning_topics_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0)),
    CONSTRAINT ck_learning_topics_valid_competency_level CHECK (((competency_level >= 0) AND (competency_level <= 5))),
    CONSTRAINT ck_learning_topics_valid_recall_confidence CHECK (((recall_confidence IS NULL) OR ((recall_confidence >= 1) AND (recall_confidence <= 5))))
);


--
-- Name: learning_track_prerequisites; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_track_prerequisites (
    track_id uuid NOT NULL,
    prerequisite_track_id uuid NOT NULL,
    CONSTRAINT ck_learning_track_prerequisites_no_self_prerequisite CHECK ((track_id <> prerequisite_track_id))
);


--
-- Name: learning_tracks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_tracks (
    entity_type text DEFAULT 'learning_track'::text NOT NULL,
    name text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    objective text DEFAULT ''::text NOT NULL,
    target_date date,
    favorite boolean DEFAULT false NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_learning_tracks_fixed_entity_type CHECK ((entity_type = 'learning_track'::text)),
    CONSTRAINT ck_learning_tracks_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0))
);


--
-- Name: login_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.login_attempts (
    attempted_at timestamp with time zone DEFAULT now() NOT NULL,
    ip_address text,
    user_agent text,
    succeeded boolean NOT NULL,
    failure_reason text,
    id uuid DEFAULT gen_random_uuid() NOT NULL
);


--
-- Name: note_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.note_links (
    source_note_id uuid NOT NULL,
    target_note_id uuid NOT NULL,
    CONSTRAINT ck_note_links_no_self_note_link CHECK ((source_note_id <> target_note_id))
);


--
-- Name: note_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.note_revisions (
    note_id uuid NOT NULL,
    revision_timestamp timestamp with time zone DEFAULT now() NOT NULL,
    summary text DEFAULT 'Manual snapshot'::text NOT NULL,
    title text NOT NULL,
    content_html text NOT NULL,
    content_json jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL
);


--
-- Name: note_tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.note_tags (
    note_id uuid NOT NULL,
    tag_id uuid NOT NULL
);


--
-- Name: notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notes (
    entity_type text DEFAULT 'note'::text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    content_html text DEFAULT '<p></p>'::text NOT NULL,
    content_json jsonb,
    plain_text text DEFAULT ''::text NOT NULL,
    search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig, ((COALESCE(title, ''::text) || ' '::text) || COALESCE(plain_text, ''::text)))) STORED NOT NULL,
    parent_id uuid,
    sort_order integer DEFAULT 0 NOT NULL,
    icon text,
    collection_id uuid,
    favorite boolean DEFAULT false NOT NULL,
    pinned boolean DEFAULT false NOT NULL,
    last_opened_at timestamp with time zone,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_notes_fixed_entity_type CHECK ((entity_type = 'note'::text)),
    CONSTRAINT ck_notes_no_self_parent CHECK (((parent_id IS NULL) OR (parent_id <> id)))
);


--
-- Name: owner_bootstrap_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.owner_bootstrap_tokens (
    token_hash text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    consumed_at timestamp with time zone,
    revoked_at timestamp with time zone,
    issued_by_host text,
    consumed_by_ip text,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_owner_bootstrap_tokens_expires_after_created CHECK ((expires_at > created_at)),
    CONSTRAINT ck_owner_bootstrap_tokens_not_consumed_and_revoked CHECK (((consumed_at IS NULL) OR (revoked_at IS NULL))),
    CONSTRAINT ck_owner_bootstrap_tokens_valid_token_hash_len CHECK ((char_length(token_hash) = 64))
);


--
-- Name: owner_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.owner_sessions (
    owner_id uuid NOT NULL,
    token_hash text NOT NULL,
    user_agent text,
    ip_address text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    csrf_nonce text NOT NULL,
    credential_version integer DEFAULT 1 NOT NULL,
    device_summary text,
    CONSTRAINT ck_owner_sessions_expires_after_created CHECK ((expires_at > created_at)),
    CONSTRAINT ck_owner_sessions_nonempty_csrf_nonce CHECK ((char_length(csrf_nonce) >= 32)),
    CONSTRAINT ck_owner_sessions_positive_credential_version CHECK ((credential_version >= 1))
);


--
-- Name: owners; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.owners (
    username text NOT NULL,
    display_name text DEFAULT ''::text NOT NULL,
    password_hash text NOT NULL,
    is_singleton boolean DEFAULT true NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    password_updated_at timestamp with time zone,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    credential_version integer DEFAULT 1 NOT NULL,
    CONSTRAINT ck_owners_positive_credential_version CHECK ((credential_version >= 1)),
    CONSTRAINT ck_owners_single_owner_only CHECK ((is_singleton = true)),
    CONSTRAINT ck_owners_username_nonempty CHECK ((char_length(TRIM(BOTH FROM username)) > 0))
);


--
-- Name: pinned_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pinned_items (
    entity_type text NOT NULL,
    entity_id uuid NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL
);


--
-- Name: project_experiments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_experiments (
    project_id uuid NOT NULL,
    title text NOT NULL,
    hypothesis text DEFAULT ''::text NOT NULL,
    outcome text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'planned'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_project_experiments_valid_status CHECK ((status = ANY (ARRAY['planned'::text, 'running'::text, 'validated'::text, 'rejected'::text])))
);


--
-- Name: project_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_logs (
    project_id uuid NOT NULL,
    logged_at timestamp with time zone DEFAULT now() NOT NULL,
    title text NOT NULL,
    content text DEFAULT ''::text NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL
);


--
-- Name: project_milestones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_milestones (
    project_id uuid NOT NULL,
    title text NOT NULL,
    description text,
    target_date date,
    completed boolean DEFAULT false NOT NULL,
    completed_at timestamp with time zone,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_project_milestones_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.projects (
    entity_type text DEFAULT 'project'::text NOT NULL,
    name text NOT NULL,
    category text DEFAULT 'personal'::text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    objective text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'planning'::text NOT NULL,
    start_date date,
    target_date date,
    progress_mode text DEFAULT 'tasks'::text NOT NULL,
    manual_progress_pct numeric(5,2),
    favorite boolean DEFAULT false NOT NULL,
    pinned boolean DEFAULT false NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_projects_fixed_entity_type CHECK ((entity_type = 'project'::text)),
    CONSTRAINT ck_projects_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0)),
    CONSTRAINT ck_projects_target_after_start CHECK (((start_date IS NULL) OR (target_date IS NULL) OR (target_date >= start_date))),
    CONSTRAINT ck_projects_valid_category CHECK ((category = ANY (ARRAY['software'::text, 'research'::text, 'academic'::text, 'personal'::text]))),
    CONSTRAINT ck_projects_valid_manual_pct CHECK (((manual_progress_pct IS NULL) OR ((manual_progress_pct >= (0)::numeric) AND (manual_progress_pct <= (100)::numeric)))),
    CONSTRAINT ck_projects_valid_progress_mode CHECK ((progress_mode = ANY (ARRAY['tasks'::text, 'milestones'::text, 'manual'::text]))),
    CONSTRAINT ck_projects_valid_status CHECK ((status = ANY (ARRAY['planning'::text, 'active'::text, 'on_hold'::text, 'completed'::text, 'archived'::text])))
);


--
-- Name: resource_tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.resource_tags (
    resource_id uuid NOT NULL,
    tag_id uuid NOT NULL
);


--
-- Name: resources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.resources (
    entity_type text DEFAULT 'resource'::text NOT NULL,
    title text NOT NULL,
    url text NOT NULL,
    normalized_url text NOT NULL,
    content_type text NOT NULL,
    source_platform text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    personal_notes text DEFAULT ''::text NOT NULL,
    key_takeaways text DEFAULT ''::text NOT NULL,
    reason_for_saving text DEFAULT ''::text NOT NULL,
    collection_id uuid,
    priority text DEFAULT 'medium'::text NOT NULL,
    status text DEFAULT 'unread'::text NOT NULL,
    estimated_minutes integer,
    last_opened_at timestamp with time zone,
    favorite boolean DEFAULT false NOT NULL,
    pinned boolean DEFAULT false NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_resources_fixed_entity_type CHECK ((entity_type = 'resource'::text)),
    CONSTRAINT ck_resources_nonnegative_estimate CHECK (((estimated_minutes IS NULL) OR (estimated_minutes >= 0))),
    CONSTRAINT ck_resources_normalized_url_nonempty CHECK ((char_length(TRIM(BOTH FROM normalized_url)) > 0)),
    CONSTRAINT ck_resources_safe_http_url CHECK ((url ~* '^https?://'::text)),
    CONSTRAINT ck_resources_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0)),
    CONSTRAINT ck_resources_valid_content_type CHECK ((content_type = ANY (ARRAY['youtube'::text, 'linkedin'::text, 'github'::text, 'article'::text, 'blog'::text, 'paper'::text, 'course'::text, 'documentation'::text, 'website'::text, 'pdf'::text, 'image'::text, 'other'::text]))),
    CONSTRAINT ck_resources_valid_priority CHECK ((priority = ANY (ARRAY['urgent'::text, 'high'::text, 'medium'::text, 'low'::text, 'none'::text]))),
    CONSTRAINT ck_resources_valid_source_platform CHECK ((source_platform = ANY (ARRAY['youtube'::text, 'linkedin'::text, 'github'::text, 'arxiv'::text, 'medium'::text, 'substack'::text, 'docs'::text, 'local'::text, 'web'::text]))),
    CONSTRAINT ck_resources_valid_status CHECK ((status = ANY (ARRAY['unread'::text, 'in_progress'::text, 'completed'::text, 'reference'::text, 'archived'::text])))
);


--
-- Name: review_reflections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_reflections (
    period_key text NOT NULL,
    period_type text NOT NULL,
    observations text DEFAULT ''::text NOT NULL,
    next_priorities text DEFAULT ''::text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_review_reflections_period_key_nonempty CHECK ((char_length(TRIM(BOTH FROM period_key)) > 0)),
    CONSTRAINT ck_review_reflections_valid_period_type CHECK ((period_type = ANY (ARRAY['weekly'::text, 'monthly'::text])))
);


--
-- Name: saved_custom_views; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.saved_custom_views (
    module text NOT NULL,
    name text NOT NULL,
    filters jsonb DEFAULT '{}'::jsonb NOT NULL,
    sort_by text,
    sort_dir text,
    view_mode text,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_saved_custom_views_valid_sort_dir CHECK (((sort_dir IS NULL) OR (sort_dir = ANY (ARRAY['asc'::text, 'desc'::text])))),
    CONSTRAINT ck_saved_custom_views_valid_view_module CHECK ((module = ANY (ARRAY['resources'::text, 'tasks'::text]))),
    CONSTRAINT ck_saved_custom_views_view_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0))
);


--
-- Name: security_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.security_events (
    owner_id uuid,
    event_type text NOT NULL,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    outcome text DEFAULT 'info'::text NOT NULL,
    client_ip text,
    request_id text,
    CONSTRAINT ck_security_events_valid_outcome CHECK ((outcome = ANY (ARRAY['success'::text, 'failure'::text, 'denied'::text, 'info'::text])))
);


--
-- Name: tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tags (
    name text NOT NULL,
    color text,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_tags_canonical_lowercase_name CHECK ((name = lower(TRIM(BOTH FROM name)))),
    CONSTRAINT ck_tags_name_nonempty CHECK ((char_length(TRIM(BOTH FROM name)) > 0))
);


--
-- Name: task_dependencies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.task_dependencies (
    task_id uuid NOT NULL,
    depends_on_task_id uuid NOT NULL,
    CONSTRAINT ck_task_dependencies_no_self_dependency CHECK ((task_id <> depends_on_task_id))
);


--
-- Name: task_subtasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.task_subtasks (
    task_id uuid NOT NULL,
    title text NOT NULL,
    completed boolean DEFAULT false NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_task_subtasks_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: task_tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.task_tags (
    task_id uuid NOT NULL,
    tag_id uuid NOT NULL
);


--
-- Name: tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tasks (
    entity_type text DEFAULT 'task'::text NOT NULL,
    title text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'todo'::text NOT NULL,
    priority text DEFAULT 'medium'::text NOT NULL,
    due_date date,
    scheduled_date date,
    completed_at timestamp with time zone,
    estimated_minutes integer,
    actual_minutes integer,
    project_id uuid,
    goal_id uuid,
    learning_topic_id uuid,
    recurrence_config jsonb,
    pinned_today boolean DEFAULT false NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    archived_at timestamp with time zone,
    deleted_at timestamp with time zone,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_tasks_fixed_entity_type CHECK ((entity_type = 'task'::text)),
    CONSTRAINT ck_tasks_nonnegative_actual CHECK (((actual_minutes IS NULL) OR (actual_minutes >= 0))),
    CONSTRAINT ck_tasks_nonnegative_estimate CHECK (((estimated_minutes IS NULL) OR (estimated_minutes >= 0))),
    CONSTRAINT ck_tasks_title_nonempty CHECK ((char_length(TRIM(BOTH FROM title)) > 0)),
    CONSTRAINT ck_tasks_valid_priority CHECK ((priority = ANY (ARRAY['urgent'::text, 'high'::text, 'medium'::text, 'low'::text, 'none'::text]))),
    CONSTRAINT ck_tasks_valid_recurrence_shape CHECK (((recurrence_config IS NULL) OR ((jsonb_typeof(recurrence_config) = 'object'::text) AND (recurrence_config ? 'frequency'::text) AND ((recurrence_config ->> 'frequency'::text) = ANY (ARRAY['daily'::text, 'weekly'::text, 'monthly'::text]))))),
    CONSTRAINT ck_tasks_valid_status CHECK ((status = ANY (ARRAY['backlog'::text, 'todo'::text, 'in_progress'::text, 'in_review'::text, 'done'::text])))
);


--
-- Name: workspace_backup_metadata; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_backup_metadata (
    operation text NOT NULL,
    format_version integer DEFAULT 1 NOT NULL,
    schema_version integer DEFAULT 2 NOT NULL,
    record_counts jsonb DEFAULT '{}'::jsonb NOT NULL,
    file_count integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_workspace_backup_metadata_nonnegative_files CHECK ((file_count >= 0)),
    CONSTRAINT ck_workspace_backup_metadata_positive_versions CHECK (((format_version >= 1) AND (schema_version >= 1))),
    CONSTRAINT ck_workspace_backup_metadata_valid_operation CHECK ((operation = ANY (ARRAY['export'::text, 'restore_replace'::text, 'restore_merge'::text])))
);


--
-- Name: workspace_entities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_entities (
    entity_type text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_workspace_entities_valid_entity_type CHECK ((entity_type = ANY (ARRAY['resource'::text, 'note'::text, 'task'::text, 'project'::text, 'collection'::text, 'attachment'::text, 'learning_track'::text, 'learning_topic'::text, 'goal'::text, 'database'::text, 'calendar_event'::text, 'inbox'::text])))
);


--
-- Name: workspace_import_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_import_logs (
    source_format text NOT NULL,
    source_name text,
    imported_count integer DEFAULT 0 NOT NULL,
    skipped_count integer DEFAULT 0 NOT NULL,
    notes text,
    imported_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    CONSTRAINT ck_workspace_import_logs_nonnegative_counts CHECK (((imported_count >= 0) AND (skipped_count >= 0))),
    CONSTRAINT ck_workspace_import_logs_valid_import_format CHECK ((source_format = ANY (ARRAY['url_list'::text, 'csv'::text, 'bookmark_html'::text, 'markdown'::text, 'json'::text, 'zip_backup'::text])))
);


--
-- Name: workspace_preferences; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_preferences (
    singleton_key boolean DEFAULT true NOT NULL,
    owner_name text DEFAULT ''::text NOT NULL,
    theme text DEFAULT 'dark'::text NOT NULL,
    density text DEFAULT 'default'::text NOT NULL,
    text_scale text DEFAULT 'md'::text NOT NULL,
    reduced_motion boolean DEFAULT false NOT NULL,
    motion_preference text DEFAULT 'full'::text NOT NULL,
    ambient_effects boolean DEFAULT true NOT NULL,
    interactive_3d boolean DEFAULT true NOT NULL,
    performance_mode boolean DEFAULT false NOT NULL,
    sidebar_collapsed boolean DEFAULT false NOT NULL,
    sidebar_compact boolean DEFAULT false NOT NULL,
    sidebar_width integer DEFAULT 236 NOT NULL,
    utility_rail_collapsed boolean DEFAULT false NOT NULL,
    utility_rail_width integer DEFAULT 312 NOT NULL,
    default_resource_view text DEFAULT 'list'::text NOT NULL,
    default_collection_id uuid,
    timezone text DEFAULT 'Asia/Kolkata'::text NOT NULL,
    date_format text DEFAULT 'DD MMM YYYY'::text NOT NULL,
    quick_scratchpad text DEFAULT ''::text NOT NULL,
    quick_scratchpad_updated_at timestamp with time zone,
    collapsed_sidebar_groups jsonb DEFAULT '{}'::jsonb NOT NULL,
    dashboard_widgets jsonb DEFAULT '[]'::jsonb NOT NULL,
    utility_rail_widgets jsonb DEFAULT '[]'::jsonb NOT NULL,
    shortcuts jsonb DEFAULT '{}'::jsonb NOT NULL,
    revision_intervals_days integer[] DEFAULT ARRAY[1, 3, 7, 14, 30] NOT NULL,
    schema_version integer DEFAULT 2 NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_workspace_preferences_single_preferences_only CHECK ((singleton_key = true)),
    CONSTRAINT ck_workspace_preferences_valid_date_format CHECK ((date_format = ANY (ARRAY['YYYY-MM-DD'::text, 'DD MMM YYYY'::text, 'MMM D, YYYY'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_density CHECK ((density = ANY (ARRAY['compact'::text, 'default'::text, 'comfortable'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_motion CHECK ((motion_preference = ANY (ARRAY['full'::text, 'reduced'::text, 'off'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_resource_view CHECK ((default_resource_view = ANY (ARRAY['list'::text, 'table'::text, 'gallery'::text, 'kanban'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_schema_version CHECK ((schema_version >= 1)),
    CONSTRAINT ck_workspace_preferences_valid_sidebar_width CHECK (((sidebar_width >= 180) AND (sidebar_width <= 480))),
    CONSTRAINT ck_workspace_preferences_valid_text_scale CHECK ((text_scale = ANY (ARRAY['sm'::text, 'md'::text, 'lg'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_theme CHECK ((theme = ANY (ARRAY['dark'::text, 'light'::text, 'system'::text]))),
    CONSTRAINT ck_workspace_preferences_valid_utility_rail_width CHECK (((utility_rail_width >= 240) AND (utility_rail_width <= 520))),
    CONSTRAINT ck_workspace_preferences_valid_version CHECK ((version >= 1))
);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: activity_records pk_activity_records; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activity_records
    ADD CONSTRAINT pk_activity_records PRIMARY KEY (id);


--
-- Name: api_idempotency_keys pk_api_idempotency_keys; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.api_idempotency_keys
    ADD CONSTRAINT pk_api_idempotency_keys PRIMARY KEY (id);


--
-- Name: attachment_tags pk_attachment_tags; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachment_tags
    ADD CONSTRAINT pk_attachment_tags PRIMARY KEY (attachment_id, tag_id);


--
-- Name: attachments pk_attachments; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachments
    ADD CONSTRAINT pk_attachments PRIMARY KEY (id);


--
-- Name: auth_rate_limit_buckets pk_auth_rate_limit_buckets; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_rate_limit_buckets
    ADD CONSTRAINT pk_auth_rate_limit_buckets PRIMARY KEY (bucket_key);


--
-- Name: calendar_events pk_calendar_events; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calendar_events
    ADD CONSTRAINT pk_calendar_events PRIMARY KEY (id);


--
-- Name: collections pk_collections; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT pk_collections PRIMARY KEY (id);


--
-- Name: custom_database_properties pk_custom_database_properties; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_properties
    ADD CONSTRAINT pk_custom_database_properties PRIMARY KEY (id);


--
-- Name: custom_database_record_values pk_custom_database_record_values; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT pk_custom_database_record_values PRIMARY KEY (id);


--
-- Name: custom_database_records pk_custom_database_records; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_records
    ADD CONSTRAINT pk_custom_database_records PRIMARY KEY (id);


--
-- Name: custom_database_views pk_custom_database_views; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_views
    ADD CONSTRAINT pk_custom_database_views PRIMARY KEY (id);


--
-- Name: custom_databases pk_custom_databases; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_databases
    ADD CONSTRAINT pk_custom_databases PRIMARY KEY (id);


--
-- Name: entity_relations pk_entity_relations; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entity_relations
    ADD CONSTRAINT pk_entity_relations PRIMARY KEY (id);


--
-- Name: file_objects pk_file_objects; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.file_objects
    ADD CONSTRAINT pk_file_objects PRIMARY KEY (id);


--
-- Name: focus_sessions pk_focus_sessions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.focus_sessions
    ADD CONSTRAINT pk_focus_sessions PRIMARY KEY (id);


--
-- Name: goal_learning_tracks pk_goal_learning_tracks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_learning_tracks
    ADD CONSTRAINT pk_goal_learning_tracks PRIMARY KEY (goal_id, track_id);


--
-- Name: goal_milestones pk_goal_milestones; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_milestones
    ADD CONSTRAINT pk_goal_milestones PRIMARY KEY (id);


--
-- Name: goal_projects pk_goal_projects; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_projects
    ADD CONSTRAINT pk_goal_projects PRIMARY KEY (goal_id, project_id);


--
-- Name: goals pk_goals; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goals
    ADD CONSTRAINT pk_goals PRIMARY KEY (id);


--
-- Name: inbox_items pk_inbox_items; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.inbox_items
    ADD CONSTRAINT pk_inbox_items PRIMARY KEY (id);


--
-- Name: learning_activities pk_learning_activities; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_activities
    ADD CONSTRAINT pk_learning_activities PRIMARY KEY (id);


--
-- Name: learning_modules pk_learning_modules; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_modules
    ADD CONSTRAINT pk_learning_modules PRIMARY KEY (id);


--
-- Name: learning_practice_questions pk_learning_practice_questions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_practice_questions
    ADD CONSTRAINT pk_learning_practice_questions PRIMARY KEY (id);


--
-- Name: learning_revision_attempts pk_learning_revision_attempts; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_revision_attempts
    ADD CONSTRAINT pk_learning_revision_attempts PRIMARY KEY (id);


--
-- Name: learning_sessions pk_learning_sessions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_sessions
    ADD CONSTRAINT pk_learning_sessions PRIMARY KEY (id);


--
-- Name: learning_topics pk_learning_topics; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_topics
    ADD CONSTRAINT pk_learning_topics PRIMARY KEY (id);


--
-- Name: learning_track_prerequisites pk_learning_track_prerequisites; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_track_prerequisites
    ADD CONSTRAINT pk_learning_track_prerequisites PRIMARY KEY (track_id, prerequisite_track_id);


--
-- Name: learning_tracks pk_learning_tracks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_tracks
    ADD CONSTRAINT pk_learning_tracks PRIMARY KEY (id);


--
-- Name: login_attempts pk_login_attempts; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.login_attempts
    ADD CONSTRAINT pk_login_attempts PRIMARY KEY (id);


--
-- Name: note_links pk_note_links; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_links
    ADD CONSTRAINT pk_note_links PRIMARY KEY (source_note_id, target_note_id);


--
-- Name: note_revisions pk_note_revisions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_revisions
    ADD CONSTRAINT pk_note_revisions PRIMARY KEY (id);


--
-- Name: note_tags pk_note_tags; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_tags
    ADD CONSTRAINT pk_note_tags PRIMARY KEY (note_id, tag_id);


--
-- Name: notes pk_notes; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notes
    ADD CONSTRAINT pk_notes PRIMARY KEY (id);


--
-- Name: owner_bootstrap_tokens pk_owner_bootstrap_tokens; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_bootstrap_tokens
    ADD CONSTRAINT pk_owner_bootstrap_tokens PRIMARY KEY (id);


--
-- Name: owner_sessions pk_owner_sessions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_sessions
    ADD CONSTRAINT pk_owner_sessions PRIMARY KEY (id);


--
-- Name: owners pk_owners; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owners
    ADD CONSTRAINT pk_owners PRIMARY KEY (id);


--
-- Name: pinned_items pk_pinned_items; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pinned_items
    ADD CONSTRAINT pk_pinned_items PRIMARY KEY (id);


--
-- Name: project_experiments pk_project_experiments; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_experiments
    ADD CONSTRAINT pk_project_experiments PRIMARY KEY (id);


--
-- Name: project_logs pk_project_logs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_logs
    ADD CONSTRAINT pk_project_logs PRIMARY KEY (id);


--
-- Name: project_milestones pk_project_milestones; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_milestones
    ADD CONSTRAINT pk_project_milestones PRIMARY KEY (id);


--
-- Name: projects pk_projects; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.projects
    ADD CONSTRAINT pk_projects PRIMARY KEY (id);


--
-- Name: resource_tags pk_resource_tags; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_tags
    ADD CONSTRAINT pk_resource_tags PRIMARY KEY (resource_id, tag_id);


--
-- Name: resources pk_resources; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resources
    ADD CONSTRAINT pk_resources PRIMARY KEY (id);


--
-- Name: review_reflections pk_review_reflections; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_reflections
    ADD CONSTRAINT pk_review_reflections PRIMARY KEY (id);


--
-- Name: saved_custom_views pk_saved_custom_views; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.saved_custom_views
    ADD CONSTRAINT pk_saved_custom_views PRIMARY KEY (id);


--
-- Name: security_events pk_security_events; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_events
    ADD CONSTRAINT pk_security_events PRIMARY KEY (id);


--
-- Name: tags pk_tags; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT pk_tags PRIMARY KEY (id);


--
-- Name: task_dependencies pk_task_dependencies; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_dependencies
    ADD CONSTRAINT pk_task_dependencies PRIMARY KEY (task_id, depends_on_task_id);


--
-- Name: task_subtasks pk_task_subtasks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_subtasks
    ADD CONSTRAINT pk_task_subtasks PRIMARY KEY (id);


--
-- Name: task_tags pk_task_tags; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_tags
    ADD CONSTRAINT pk_task_tags PRIMARY KEY (task_id, tag_id);


--
-- Name: tasks pk_tasks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT pk_tasks PRIMARY KEY (id);


--
-- Name: workspace_backup_metadata pk_workspace_backup_metadata; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_backup_metadata
    ADD CONSTRAINT pk_workspace_backup_metadata PRIMARY KEY (id);


--
-- Name: workspace_entities pk_workspace_entities; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_entities
    ADD CONSTRAINT pk_workspace_entities PRIMARY KEY (id);


--
-- Name: workspace_import_logs pk_workspace_import_logs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_import_logs
    ADD CONSTRAINT pk_workspace_import_logs PRIMARY KEY (id);


--
-- Name: workspace_preferences pk_workspace_preferences; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_preferences
    ADD CONSTRAINT pk_workspace_preferences PRIMARY KEY (id);


--
-- Name: api_idempotency_keys uq_api_idempotency_scope_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.api_idempotency_keys
    ADD CONSTRAINT uq_api_idempotency_scope_key UNIQUE (scope_key, idempotency_key);


--
-- Name: custom_database_record_values uq_db_cell_record_property; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT uq_db_cell_record_property UNIQUE (record_id, property_id);


--
-- Name: custom_database_properties uq_db_prop_id_db; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_properties
    ADD CONSTRAINT uq_db_prop_id_db UNIQUE (id, database_id);


--
-- Name: custom_database_properties uq_db_prop_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_properties
    ADD CONSTRAINT uq_db_prop_key UNIQUE (database_id, property_key);


--
-- Name: custom_database_records uq_db_record_id_db; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_records
    ADD CONSTRAINT uq_db_record_id_db UNIQUE (id, database_id);


--
-- Name: custom_database_views uq_db_view_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_views
    ADD CONSTRAINT uq_db_view_key UNIQUE (database_id, view_key);


--
-- Name: entity_relations uq_entity_relations_edge; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entity_relations
    ADD CONSTRAINT uq_entity_relations_edge UNIQUE (source_id, source_type, target_id, target_type, relation_kind);


--
-- Name: file_objects uq_file_objects_hash_size; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.file_objects
    ADD CONSTRAINT uq_file_objects_hash_size UNIQUE (content_hash, byte_size);


--
-- Name: file_objects uq_file_objects_storage_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.file_objects
    ADD CONSTRAINT uq_file_objects_storage_key UNIQUE (storage_key);


--
-- Name: learning_modules uq_learning_modules_id_track; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_modules
    ADD CONSTRAINT uq_learning_modules_id_track UNIQUE (id, track_id);


--
-- Name: owner_bootstrap_tokens uq_owner_bootstrap_tokens_token_hash; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_bootstrap_tokens
    ADD CONSTRAINT uq_owner_bootstrap_tokens_token_hash UNIQUE (token_hash);


--
-- Name: owner_sessions uq_owner_sessions_token_hash; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_sessions
    ADD CONSTRAINT uq_owner_sessions_token_hash UNIQUE (token_hash);


--
-- Name: owners uq_owners_is_singleton; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owners
    ADD CONSTRAINT uq_owners_is_singleton UNIQUE (is_singleton);


--
-- Name: owners uq_owners_username; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owners
    ADD CONSTRAINT uq_owners_username UNIQUE (username);


--
-- Name: pinned_items uq_pinned_items_entity; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pinned_items
    ADD CONSTRAINT uq_pinned_items_entity UNIQUE (entity_type, entity_id);


--
-- Name: review_reflections uq_review_reflections_period_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_reflections
    ADD CONSTRAINT uq_review_reflections_period_key UNIQUE (period_key);


--
-- Name: workspace_entities uq_workspace_entities_id_type; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_entities
    ADD CONSTRAINT uq_workspace_entities_id_type UNIQUE (id, entity_type);


--
-- Name: workspace_preferences uq_workspace_preferences_singleton_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_preferences
    ADD CONSTRAINT uq_workspace_preferences_singleton_key UNIQUE (singleton_key);


--
-- Name: ix_activity_records_occurred_at_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_activity_records_occurred_at_desc ON public.activity_records USING btree (occurred_at DESC);


--
-- Name: ix_api_idempotency_keys_expires_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_api_idempotency_keys_expires_at ON public.api_idempotency_keys USING btree (expires_at);


--
-- Name: ix_attachments_active_updated; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_attachments_active_updated ON public.attachments USING btree (updated_at DESC) WHERE (deleted_at IS NULL);


--
-- Name: ix_attachments_content_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_attachments_content_hash ON public.attachments USING btree (content_hash);


--
-- Name: ix_auth_rate_limit_buckets_updated_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_auth_rate_limit_buckets_updated_at ON public.auth_rate_limit_buckets USING btree (updated_at);


--
-- Name: ix_calendar_events_active_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calendar_events_active_date ON public.calendar_events USING btree (event_date) WHERE (deleted_at IS NULL);


--
-- Name: ix_collections_parent_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_collections_parent_active ON public.collections USING btree (parent_id) WHERE (deleted_at IS NULL);


--
-- Name: ix_custom_database_properties_db_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_custom_database_properties_db_order ON public.custom_database_properties USING btree (database_id, sort_order);


--
-- Name: ix_custom_database_records_db_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_custom_database_records_db_order ON public.custom_database_records USING btree (database_id, sort_order);


--
-- Name: ix_custom_database_views_db_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_custom_database_views_db_order ON public.custom_database_views USING btree (database_id, sort_order);


--
-- Name: ix_db_values_property; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_db_values_property ON public.custom_database_record_values USING btree (property_id);


--
-- Name: ix_entity_relations_target; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_entity_relations_target ON public.entity_relations USING btree (target_id, target_type);


--
-- Name: ix_focus_sessions_ended_at_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_focus_sessions_ended_at_desc ON public.focus_sessions USING btree (ended_at DESC);


--
-- Name: ix_goal_milestones_goal; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goal_milestones_goal ON public.goal_milestones USING btree (goal_id, sort_order);


--
-- Name: ix_goals_parent_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goals_parent_active ON public.goals USING btree (parent_goal_id) WHERE (deleted_at IS NULL);


--
-- Name: ix_inbox_items_active_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_inbox_items_active_status ON public.inbox_items USING btree (status) WHERE (deleted_at IS NULL);


--
-- Name: ix_learning_activities_topic; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_activities_topic ON public.learning_activities USING btree (topic_id, sort_order);


--
-- Name: ix_learning_modules_track_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_modules_track_order ON public.learning_modules USING btree (track_id, sort_order);


--
-- Name: ix_learning_practice_questions_topic; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_practice_questions_topic ON public.learning_practice_questions USING btree (topic_id, sort_order);


--
-- Name: ix_learning_revision_attempts_topic_ts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_revision_attempts_topic_ts ON public.learning_revision_attempts USING btree (topic_id, attempted_at DESC);


--
-- Name: ix_learning_sessions_start_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_sessions_start_desc ON public.learning_sessions USING btree (start_time DESC);


--
-- Name: ix_learning_topics_module_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_topics_module_order ON public.learning_topics USING btree (module_id, sort_order);


--
-- Name: ix_learning_topics_next_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_topics_next_revision ON public.learning_topics USING btree (next_revision_date);


--
-- Name: ix_login_attempts_attempted_at_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_login_attempts_attempted_at_desc ON public.login_attempts USING btree (attempted_at DESC);


--
-- Name: ix_login_attempts_ip_attempted_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_login_attempts_ip_attempted_at ON public.login_attempts USING btree (ip_address, attempted_at DESC);


--
-- Name: ix_note_links_target_note_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_note_links_target_note_id ON public.note_links USING btree (target_note_id);


--
-- Name: ix_note_revisions_note_ts_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_note_revisions_note_ts_desc ON public.note_revisions USING btree (note_id, revision_timestamp DESC);


--
-- Name: ix_notes_parent_sort; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notes_parent_sort ON public.notes USING btree (parent_id, sort_order) WHERE (deleted_at IS NULL);


--
-- Name: ix_notes_search_vector_gin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notes_search_vector_gin ON public.notes USING gin (search_vector);


--
-- Name: ix_owner_bootstrap_tokens_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_owner_bootstrap_tokens_active ON public.owner_bootstrap_tokens USING btree (expires_at) WHERE ((consumed_at IS NULL) AND (revoked_at IS NULL));


--
-- Name: ix_owner_sessions_expires_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_owner_sessions_expires_at ON public.owner_sessions USING btree (expires_at);


--
-- Name: ix_owner_sessions_owner_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_owner_sessions_owner_active ON public.owner_sessions USING btree (owner_id) WHERE (revoked_at IS NULL);


--
-- Name: ix_pinned_items_sort_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_pinned_items_sort_order ON public.pinned_items USING btree (sort_order);


--
-- Name: ix_project_experiments_project; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_project_experiments_project ON public.project_experiments USING btree (project_id);


--
-- Name: ix_project_logs_project_ts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_project_logs_project_ts ON public.project_logs USING btree (project_id, logged_at DESC);


--
-- Name: ix_project_milestones_project; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_project_milestones_project ON public.project_milestones USING btree (project_id, sort_order);


--
-- Name: ix_projects_status_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_projects_status_active ON public.projects USING btree (status) WHERE (deleted_at IS NULL);


--
-- Name: ix_resources_active_updated_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_resources_active_updated_at ON public.resources USING btree (updated_at DESC) WHERE (deleted_at IS NULL);


--
-- Name: ix_resources_collection_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_resources_collection_active ON public.resources USING btree (collection_id) WHERE (deleted_at IS NULL);


--
-- Name: ix_security_events_event_type_ts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_security_events_event_type_ts ON public.security_events USING btree (event_type, occurred_at DESC);


--
-- Name: ix_security_events_occurred_at_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_security_events_occurred_at_desc ON public.security_events USING btree (occurred_at DESC);


--
-- Name: ix_task_dependencies_depends_on; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_task_dependencies_depends_on ON public.task_dependencies USING btree (depends_on_task_id);


--
-- Name: ix_task_subtasks_task_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_task_subtasks_task_order ON public.task_subtasks USING btree (task_id, sort_order);


--
-- Name: ix_tasks_active_status_due; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tasks_active_status_due ON public.tasks USING btree (status, due_date) WHERE (deleted_at IS NULL);


--
-- Name: ix_tasks_project_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tasks_project_active ON public.tasks USING btree (project_id) WHERE (deleted_at IS NULL);


--
-- Name: ix_tasks_scheduled_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tasks_scheduled_active ON public.tasks USING btree (scheduled_date) WHERE (deleted_at IS NULL);


--
-- Name: uq_resources_active_normalized_url; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_resources_active_normalized_url ON public.resources USING btree (normalized_url) WHERE (deleted_at IS NULL);


--
-- Name: uq_tags_canonical_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_tags_canonical_name ON public.tags USING btree (lower(btrim(name)));


--
-- Name: attachments trg_attachments_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_attachments_touch BEFORE UPDATE ON public.attachments FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: auth_rate_limit_buckets trg_auth_rate_limit_buckets_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_auth_rate_limit_buckets_updated_at BEFORE UPDATE ON public.auth_rate_limit_buckets FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: calendar_events trg_calendar_events_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_calendar_events_touch BEFORE UPDATE ON public.calendar_events FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: collections trg_collections_no_cycle; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_collections_no_cycle BEFORE INSERT OR UPDATE OF parent_id ON public.collections FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_id');


--
-- Name: collections trg_collections_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_collections_touch BEFORE UPDATE ON public.collections FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: custom_database_records trg_custom_database_records_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_custom_database_records_updated_at BEFORE UPDATE ON public.custom_database_records FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: custom_databases trg_custom_databases_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_custom_databases_touch BEFORE UPDATE ON public.custom_databases FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: custom_database_record_values trg_custom_db_cell_value_check; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_custom_db_cell_value_check BEFORE INSERT OR UPDATE ON public.custom_database_record_values FOR EACH ROW EXECUTE FUNCTION public.sirius_validate_custom_db_cell_value();


--
-- Name: goals trg_goals_no_cycle; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_goals_no_cycle BEFORE INSERT OR UPDATE OF parent_goal_id ON public.goals FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_goal_id');


--
-- Name: goals trg_goals_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_goals_touch BEFORE UPDATE ON public.goals FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: inbox_items trg_inbox_items_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_inbox_items_touch BEFORE UPDATE ON public.inbox_items FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: learning_modules trg_learning_modules_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_learning_modules_updated_at BEFORE UPDATE ON public.learning_modules FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: learning_sessions trg_learning_sessions_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_learning_sessions_updated_at BEFORE UPDATE ON public.learning_sessions FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: learning_topics trg_learning_topics_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_learning_topics_updated_at BEFORE UPDATE ON public.learning_topics FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: learning_track_prerequisites trg_learning_track_prerequisites_no_cycle; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_learning_track_prerequisites_no_cycle BEFORE INSERT OR UPDATE ON public.learning_track_prerequisites FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_dag_cycle('track_id', 'prerequisite_track_id');


--
-- Name: learning_tracks trg_learning_tracks_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_learning_tracks_touch BEFORE UPDATE ON public.learning_tracks FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: notes trg_notes_no_cycle; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_notes_no_cycle BEFORE INSERT OR UPDATE OF parent_id ON public.notes FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_hierarchy_cycle('parent_id');


--
-- Name: notes trg_notes_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_notes_touch BEFORE UPDATE ON public.notes FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: owners trg_owners_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_owners_updated_at BEFORE UPDATE ON public.owners FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: projects trg_projects_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_projects_touch BEFORE UPDATE ON public.projects FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: resources trg_resources_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_resources_touch BEFORE UPDATE ON public.resources FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: review_reflections trg_review_reflections_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_review_reflections_updated_at BEFORE UPDATE ON public.review_reflections FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: saved_custom_views trg_saved_custom_views_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_saved_custom_views_updated_at BEFORE UPDATE ON public.saved_custom_views FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: tags trg_tags_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_tags_updated_at BEFORE UPDATE ON public.tags FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();


--
-- Name: task_dependencies trg_task_dependencies_no_cycle; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_task_dependencies_no_cycle BEFORE INSERT OR UPDATE ON public.task_dependencies FOR EACH ROW EXECUTE FUNCTION public.sirius_prevent_dag_cycle('task_id', 'depends_on_task_id');


--
-- Name: tasks trg_tasks_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_tasks_touch BEFORE UPDATE ON public.tasks FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: workspace_preferences trg_workspace_preferences_touch; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_workspace_preferences_touch BEFORE UPDATE ON public.workspace_preferences FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();


--
-- Name: attachment_tags fk_attachment_tags_attachment_id_attachments; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachment_tags
    ADD CONSTRAINT fk_attachment_tags_attachment_id_attachments FOREIGN KEY (attachment_id) REFERENCES public.attachments(id) ON DELETE CASCADE;


--
-- Name: attachment_tags fk_attachment_tags_tag_id_tags; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachment_tags
    ADD CONSTRAINT fk_attachment_tags_tag_id_tags FOREIGN KEY (tag_id) REFERENCES public.tags(id) ON DELETE CASCADE;


--
-- Name: attachments fk_attachments_collection_id_collections; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachments
    ADD CONSTRAINT fk_attachments_collection_id_collections FOREIGN KEY (collection_id) REFERENCES public.collections(id) ON DELETE SET NULL;


--
-- Name: attachments fk_attachments_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachments
    ADD CONSTRAINT fk_attachments_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: attachments fk_attachments_file_object_id_file_objects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attachments
    ADD CONSTRAINT fk_attachments_file_object_id_file_objects FOREIGN KEY (file_object_id) REFERENCES public.file_objects(id) ON DELETE RESTRICT;


--
-- Name: calendar_events fk_calendar_events_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calendar_events
    ADD CONSTRAINT fk_calendar_events_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: calendar_events fk_calendar_events_linked_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calendar_events
    ADD CONSTRAINT fk_calendar_events_linked_entity FOREIGN KEY (linked_entity_id, linked_entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE SET NULL;


--
-- Name: custom_database_record_values fk_cell_property_same_db; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT fk_cell_property_same_db FOREIGN KEY (property_id, database_id) REFERENCES public.custom_database_properties(id, database_id) ON DELETE CASCADE;


--
-- Name: custom_database_record_values fk_cell_record_same_db; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT fk_cell_record_same_db FOREIGN KEY (record_id, database_id) REFERENCES public.custom_database_records(id, database_id) ON DELETE CASCADE;


--
-- Name: custom_database_record_values fk_cell_relation_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT fk_cell_relation_entity FOREIGN KEY (value_relation_entity_id, value_relation_entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE SET NULL;


--
-- Name: collections fk_collections_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT fk_collections_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: collections fk_collections_parent_id_collections; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT fk_collections_parent_id_collections FOREIGN KEY (parent_id) REFERENCES public.collections(id) ON DELETE SET NULL;


--
-- Name: custom_database_properties fk_custom_database_properties_database_id_custom_databases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_properties
    ADD CONSTRAINT fk_custom_database_properties_database_id_custom_databases FOREIGN KEY (database_id) REFERENCES public.custom_databases(id) ON DELETE CASCADE;


--
-- Name: custom_database_record_values fk_custom_database_record_values_value_attachment_id_at_73ab; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_record_values
    ADD CONSTRAINT fk_custom_database_record_values_value_attachment_id_at_73ab FOREIGN KEY (value_attachment_id) REFERENCES public.attachments(id) ON DELETE SET NULL;


--
-- Name: custom_database_records fk_custom_database_records_database_id_custom_databases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_records
    ADD CONSTRAINT fk_custom_database_records_database_id_custom_databases FOREIGN KEY (database_id) REFERENCES public.custom_databases(id) ON DELETE CASCADE;


--
-- Name: custom_database_views fk_custom_database_views_database_id_custom_databases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_database_views
    ADD CONSTRAINT fk_custom_database_views_database_id_custom_databases FOREIGN KEY (database_id) REFERENCES public.custom_databases(id) ON DELETE CASCADE;


--
-- Name: custom_databases fk_custom_databases_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_databases
    ADD CONSTRAINT fk_custom_databases_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: entity_relations fk_entity_relations_source; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entity_relations
    ADD CONSTRAINT fk_entity_relations_source FOREIGN KEY (source_id, source_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: entity_relations fk_entity_relations_target; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entity_relations
    ADD CONSTRAINT fk_entity_relations_target FOREIGN KEY (target_id, target_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: focus_sessions fk_focus_sessions_task_id_tasks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.focus_sessions
    ADD CONSTRAINT fk_focus_sessions_task_id_tasks FOREIGN KEY (task_id) REFERENCES public.tasks(id) ON DELETE SET NULL;


--
-- Name: focus_sessions fk_focus_sessions_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.focus_sessions
    ADD CONSTRAINT fk_focus_sessions_topic_id_learning_topics FOREIGN KEY (topic_id) REFERENCES public.learning_topics(id) ON DELETE SET NULL;


--
-- Name: goal_learning_tracks fk_goal_learning_tracks_goal_id_goals; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_learning_tracks
    ADD CONSTRAINT fk_goal_learning_tracks_goal_id_goals FOREIGN KEY (goal_id) REFERENCES public.goals(id) ON DELETE CASCADE;


--
-- Name: goal_learning_tracks fk_goal_learning_tracks_track_id_learning_tracks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_learning_tracks
    ADD CONSTRAINT fk_goal_learning_tracks_track_id_learning_tracks FOREIGN KEY (track_id) REFERENCES public.learning_tracks(id) ON DELETE CASCADE;


--
-- Name: goal_milestones fk_goal_milestones_goal_id_goals; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_milestones
    ADD CONSTRAINT fk_goal_milestones_goal_id_goals FOREIGN KEY (goal_id) REFERENCES public.goals(id) ON DELETE CASCADE;


--
-- Name: goal_projects fk_goal_projects_goal_id_goals; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_projects
    ADD CONSTRAINT fk_goal_projects_goal_id_goals FOREIGN KEY (goal_id) REFERENCES public.goals(id) ON DELETE CASCADE;


--
-- Name: goal_projects fk_goal_projects_project_id_projects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goal_projects
    ADD CONSTRAINT fk_goal_projects_project_id_projects FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: goals fk_goals_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goals
    ADD CONSTRAINT fk_goals_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: goals fk_goals_parent_goal_id_goals; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goals
    ADD CONSTRAINT fk_goals_parent_goal_id_goals FOREIGN KEY (parent_goal_id) REFERENCES public.goals(id) ON DELETE SET NULL;


--
-- Name: inbox_items fk_inbox_items_attachment_id_attachments; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.inbox_items
    ADD CONSTRAINT fk_inbox_items_attachment_id_attachments FOREIGN KEY (attachment_id) REFERENCES public.attachments(id) ON DELETE SET NULL;


--
-- Name: inbox_items fk_inbox_items_converted_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.inbox_items
    ADD CONSTRAINT fk_inbox_items_converted_entity FOREIGN KEY (converted_entity_id, converted_entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE SET NULL;


--
-- Name: inbox_items fk_inbox_items_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.inbox_items
    ADD CONSTRAINT fk_inbox_items_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: learning_activities fk_learning_activities_note_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_activities
    ADD CONSTRAINT fk_learning_activities_note_id_notes FOREIGN KEY (note_id) REFERENCES public.notes(id) ON DELETE SET NULL;


--
-- Name: learning_activities fk_learning_activities_resource_id_resources; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_activities
    ADD CONSTRAINT fk_learning_activities_resource_id_resources FOREIGN KEY (resource_id) REFERENCES public.resources(id) ON DELETE SET NULL;


--
-- Name: learning_activities fk_learning_activities_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_activities
    ADD CONSTRAINT fk_learning_activities_topic_id_learning_topics FOREIGN KEY (topic_id) REFERENCES public.learning_topics(id) ON DELETE CASCADE;


--
-- Name: learning_modules fk_learning_modules_track_id_learning_tracks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_modules
    ADD CONSTRAINT fk_learning_modules_track_id_learning_tracks FOREIGN KEY (track_id) REFERENCES public.learning_tracks(id) ON DELETE CASCADE;


--
-- Name: learning_practice_questions fk_learning_practice_questions_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_practice_questions
    ADD CONSTRAINT fk_learning_practice_questions_topic_id_learning_topics FOREIGN KEY (topic_id) REFERENCES public.learning_topics(id) ON DELETE CASCADE;


--
-- Name: learning_revision_attempts fk_learning_revision_attempts_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_revision_attempts
    ADD CONSTRAINT fk_learning_revision_attempts_topic_id_learning_topics FOREIGN KEY (topic_id) REFERENCES public.learning_topics(id) ON DELETE CASCADE;


--
-- Name: learning_sessions fk_learning_sessions_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_sessions
    ADD CONSTRAINT fk_learning_sessions_topic_id_learning_topics FOREIGN KEY (topic_id) REFERENCES public.learning_topics(id) ON DELETE CASCADE;


--
-- Name: learning_sessions fk_learning_sessions_track_id_learning_tracks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_sessions
    ADD CONSTRAINT fk_learning_sessions_track_id_learning_tracks FOREIGN KEY (track_id) REFERENCES public.learning_tracks(id) ON DELETE CASCADE;


--
-- Name: learning_topics fk_learning_topics_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_topics
    ADD CONSTRAINT fk_learning_topics_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: learning_topics fk_learning_topics_module_track; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_topics
    ADD CONSTRAINT fk_learning_topics_module_track FOREIGN KEY (module_id, track_id) REFERENCES public.learning_modules(id, track_id) ON DELETE CASCADE;


--
-- Name: learning_track_prerequisites fk_learning_track_prerequisites_prerequisite_track_id_l_ffa4; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_track_prerequisites
    ADD CONSTRAINT fk_learning_track_prerequisites_prerequisite_track_id_l_ffa4 FOREIGN KEY (prerequisite_track_id) REFERENCES public.learning_tracks(id) ON DELETE CASCADE;


--
-- Name: learning_track_prerequisites fk_learning_track_prerequisites_track_id_learning_tracks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_track_prerequisites
    ADD CONSTRAINT fk_learning_track_prerequisites_track_id_learning_tracks FOREIGN KEY (track_id) REFERENCES public.learning_tracks(id) ON DELETE CASCADE;


--
-- Name: learning_tracks fk_learning_tracks_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_tracks
    ADD CONSTRAINT fk_learning_tracks_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: note_links fk_note_links_source_note_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_links
    ADD CONSTRAINT fk_note_links_source_note_id_notes FOREIGN KEY (source_note_id) REFERENCES public.notes(id) ON DELETE CASCADE;


--
-- Name: note_links fk_note_links_target_note_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_links
    ADD CONSTRAINT fk_note_links_target_note_id_notes FOREIGN KEY (target_note_id) REFERENCES public.notes(id) ON DELETE CASCADE;


--
-- Name: note_revisions fk_note_revisions_note_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_revisions
    ADD CONSTRAINT fk_note_revisions_note_id_notes FOREIGN KEY (note_id) REFERENCES public.notes(id) ON DELETE CASCADE;


--
-- Name: note_tags fk_note_tags_note_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_tags
    ADD CONSTRAINT fk_note_tags_note_id_notes FOREIGN KEY (note_id) REFERENCES public.notes(id) ON DELETE CASCADE;


--
-- Name: note_tags fk_note_tags_tag_id_tags; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.note_tags
    ADD CONSTRAINT fk_note_tags_tag_id_tags FOREIGN KEY (tag_id) REFERENCES public.tags(id) ON DELETE CASCADE;


--
-- Name: notes fk_notes_collection_id_collections; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notes
    ADD CONSTRAINT fk_notes_collection_id_collections FOREIGN KEY (collection_id) REFERENCES public.collections(id) ON DELETE SET NULL;


--
-- Name: notes fk_notes_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notes
    ADD CONSTRAINT fk_notes_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: notes fk_notes_parent_id_notes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notes
    ADD CONSTRAINT fk_notes_parent_id_notes FOREIGN KEY (parent_id) REFERENCES public.notes(id) ON DELETE SET NULL;


--
-- Name: owner_sessions fk_owner_sessions_owner_id_owners; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_sessions
    ADD CONSTRAINT fk_owner_sessions_owner_id_owners FOREIGN KEY (owner_id) REFERENCES public.owners(id) ON DELETE CASCADE;


--
-- Name: pinned_items fk_pinned_items_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pinned_items
    ADD CONSTRAINT fk_pinned_items_entity_registry FOREIGN KEY (entity_id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: project_experiments fk_project_experiments_project_id_projects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_experiments
    ADD CONSTRAINT fk_project_experiments_project_id_projects FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: project_logs fk_project_logs_project_id_projects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_logs
    ADD CONSTRAINT fk_project_logs_project_id_projects FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: project_milestones fk_project_milestones_project_id_projects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_milestones
    ADD CONSTRAINT fk_project_milestones_project_id_projects FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: projects fk_projects_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.projects
    ADD CONSTRAINT fk_projects_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: resource_tags fk_resource_tags_resource_id_resources; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_tags
    ADD CONSTRAINT fk_resource_tags_resource_id_resources FOREIGN KEY (resource_id) REFERENCES public.resources(id) ON DELETE CASCADE;


--
-- Name: resource_tags fk_resource_tags_tag_id_tags; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_tags
    ADD CONSTRAINT fk_resource_tags_tag_id_tags FOREIGN KEY (tag_id) REFERENCES public.tags(id) ON DELETE CASCADE;


--
-- Name: resources fk_resources_collection_id_collections; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resources
    ADD CONSTRAINT fk_resources_collection_id_collections FOREIGN KEY (collection_id) REFERENCES public.collections(id) ON DELETE SET NULL;


--
-- Name: resources fk_resources_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resources
    ADD CONSTRAINT fk_resources_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: security_events fk_security_events_owner_id_owners; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_events
    ADD CONSTRAINT fk_security_events_owner_id_owners FOREIGN KEY (owner_id) REFERENCES public.owners(id) ON DELETE SET NULL;


--
-- Name: task_dependencies fk_task_dependencies_depends_on_task_id_tasks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_dependencies
    ADD CONSTRAINT fk_task_dependencies_depends_on_task_id_tasks FOREIGN KEY (depends_on_task_id) REFERENCES public.tasks(id) ON DELETE CASCADE;


--
-- Name: task_dependencies fk_task_dependencies_task_id_tasks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_dependencies
    ADD CONSTRAINT fk_task_dependencies_task_id_tasks FOREIGN KEY (task_id) REFERENCES public.tasks(id) ON DELETE CASCADE;


--
-- Name: task_subtasks fk_task_subtasks_task_id_tasks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_subtasks
    ADD CONSTRAINT fk_task_subtasks_task_id_tasks FOREIGN KEY (task_id) REFERENCES public.tasks(id) ON DELETE CASCADE;


--
-- Name: task_tags fk_task_tags_tag_id_tags; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_tags
    ADD CONSTRAINT fk_task_tags_tag_id_tags FOREIGN KEY (tag_id) REFERENCES public.tags(id) ON DELETE CASCADE;


--
-- Name: task_tags fk_task_tags_task_id_tasks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.task_tags
    ADD CONSTRAINT fk_task_tags_task_id_tasks FOREIGN KEY (task_id) REFERENCES public.tasks(id) ON DELETE CASCADE;


--
-- Name: tasks fk_tasks_entity_registry; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT fk_tasks_entity_registry FOREIGN KEY (id, entity_type) REFERENCES public.workspace_entities(id, entity_type) ON DELETE CASCADE;


--
-- Name: tasks fk_tasks_goal_id_goals; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT fk_tasks_goal_id_goals FOREIGN KEY (goal_id) REFERENCES public.goals(id) ON DELETE SET NULL;


--
-- Name: tasks fk_tasks_learning_topic_id_learning_topics; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT fk_tasks_learning_topic_id_learning_topics FOREIGN KEY (learning_topic_id) REFERENCES public.learning_topics(id) ON DELETE SET NULL;


--
-- Name: tasks fk_tasks_project_id_projects; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT fk_tasks_project_id_projects FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE SET NULL;


--
-- Name: workspace_preferences fk_workspace_preferences_default_collection_id_collections; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_preferences
    ADD CONSTRAINT fk_workspace_preferences_default_collection_id_collections FOREIGN KEY (default_collection_id) REFERENCES public.collections(id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict NU7QerC9LgedIRGDRsc3G01UjLypD3mCtlgJbH1mqhcoaUA1UhzHNWnXQbZgXRP

