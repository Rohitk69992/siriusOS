"""Independent read-only source-to-destination audit.

Computes expected relational rows, graph edges, typed cells, and binary digests
directly from the raw archive documents without sharing the import planner or
runtime hydration helpers.
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
import re
from uuid import UUID, uuid5

from sqlalchemy import Date, DateTime, Integer, Numeric, Time, Uuid, Boolean, select

from app.cli.migration_archive import ArchiveError
from app.database.base import Base
from app.domains.storage import Unavailable, canonical_storage_key, verify

# Independent explicit inventory of all 45 workspace tables covered by migration.
WORKSPACE_TABLES: tuple[str, ...] = (
    "tags",
    "collections",
    "attachments",
    "attachment_tags",
    "inbox_items",
    "resources",
    "resource_tags",
    "notes",
    "note_revisions",
    "note_links",
    "note_tags",
    "tasks",
    "task_subtasks",
    "task_dependencies",
    "task_tags",
    "projects",
    "project_milestones",
    "project_logs",
    "project_experiments",
    "learning_tracks",
    "learning_track_prerequisites",
    "learning_modules",
    "learning_topics",
    "learning_activities",
    "learning_practice_questions",
    "learning_revision_attempts",
    "learning_sessions",
    "goals",
    "goal_milestones",
    "goal_projects",
    "goal_learning_tracks",
    "calendar_events",
    "focus_sessions",
    "custom_databases",
    "custom_database_properties",
    "custom_database_views",
    "custom_database_records",
    "custom_database_record_values",
    "activity_records",
    "saved_custom_views",
    "workspace_entities",
    "workspace_preferences",
    "pinned_items",
    "review_reflections",
    "entity_relations",
)

_NON_WORKSPACE_TABLES: frozenset[str] = frozenset(
    {
        "api_idempotency_keys",
        "auth_rate_limit_buckets",
        "file_objects",
        "login_attempts",
        "owner_bootstrap_tokens",
        "owner_sessions",
        "owners",
        "security_events",
        "storage_quarantine_records",
        "storage_upload_reservations",
        "workspace_backup_metadata",
        "workspace_import_logs",
    }
)

_ALLOWED_RELATION_TARGETS: frozenset[str] = frozenset({"resource", "note", "task", "project"})

_SINGLE_COL_KEYS: dict[str, tuple[str, ...]] = {
    "workspace_preferences": (),
    "pinned_items": ("entity_type", "entity_id"),
    "review_reflections": ("period_key",),
    "entity_relations": ("source_type", "source_id", "target_type", "target_id", "relation_kind"),
}


def _to_snake(field: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", field).lower()


def _undef_set(documents: dict, doc_name: str) -> set[tuple]:
    return {tuple(p) for p in documents.get("undefined.json", {}).get(doc_name, [])}


def _undef_fields(undef_paths: set[tuple], prefix: tuple) -> set[str]:
    return {
        p[-1]
        for p in undef_paths
        if len(p) == len(prefix) + 1 and p[:-1] == prefix and isinstance(p[-1], str)
    }


def _coerce_column_value(column, value):
    if value is None:
        return None
    if isinstance(column.type, Uuid):
        return UUID(str(value))
    if isinstance(column.type, DateTime):
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError("ambiguous timestamp")
        return dt
    if isinstance(column.type, Time):
        return time.fromisoformat(value)
    if isinstance(column.type, Date):
        return date.fromisoformat(value)
    if isinstance(column.type, Numeric) and isinstance(value, float):
        return Decimal(str(value))
    if isinstance(column.type, Boolean):
        if not isinstance(value, bool):
            raise ValueError("invalid boolean")
        return value
    if isinstance(column.type, Integer):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError("invalid integer")
        return value
    return value


def _project_source_record(
    table_name: str,
    raw: dict,
    *,
    undef_fields: set[str],
    field_to_col: dict[str, str],
    extra_cols: dict[str, object] | None = None,
    ignored_fields: frozenset[str] = frozenset({"isDemo"}),
    errors: list[str],
) -> dict[str, object]:
    table = Base.metadata.tables[table_name]
    row: dict[str, object] = {}
    if extra_cols:
        row.update(extra_cols)

    for field, value in raw.items():
        if field in ignored_fields:
            continue
        col_name = field_to_col.get(field) or _to_snake(field)
        if col_name not in table.c:
            errors.append(f"{table_name}.unmapped_{field}")
            continue
        col = table.c[col_name]
        if value is None:
            if not col.nullable:
                if field in undef_fields and (col.server_default is not None or col.default is not None):
                    continue
                errors.append(f"{table_name}.{col_name}")
                continue
            row[col_name] = None
            continue
        try:
            row[col_name] = _coerce_column_value(col, value)
        except (ValueError, TypeError):
            errors.append(f"{table_name}.{col_name}")
    return row


def _is_blank_cell(prop_type: str, raw_val: object) -> bool:
    if raw_val is None:
        return True
    if isinstance(raw_val, str):
        return raw_val == "" if prop_type in {"text", "long_text"} else not raw_val.strip()
    if isinstance(raw_val, dict) and prop_type == "relation":
        raw_id = raw_val.get("id")
        return raw_id is None or (isinstance(raw_id, str) and not raw_id.strip())
    return False


def _build_independent_expectations(documents: dict, errors: list[str]):
    workspace = documents["workspace.json"]
    prefs_doc = documents["preferences.json"]
    blobs_by_id = {b["id"]: b for b in documents.get("blobs.json", [])}
    undef_ws = _undef_set(documents, "workspace.json")
    undef_prefs = _undef_set(documents, "preferences.json")

    expected: dict[str, list[dict[str, object]]] = {name: [] for name in WORKSPACE_TABLES}
    entity_types: dict[UUID, str] = {}
    prop_defs: dict[tuple[UUID, str], dict] = {}
    expected_cells: list[tuple[UUID, UUID, UUID, dict, object]] = []

    def register_entity(uid: UUID, kind: str, row: dict[str, object]) -> None:
        entity_types[uid] = kind
        reg: dict[str, object] = {"id": uid, "entity_type": kind}
        if "created_at" in row:
            reg["created_at"] = row["created_at"]
        expected["workspace_entities"].append(reg)

    def add_relations(src_type: str, src_uid: UUID, pairs: list[tuple[str, str, str]], src_obj: dict) -> None:
        for field, tgt_type, rel_kind in pairs:
            vals = src_obj.get(field) or []
            for tgt in vals:
                expected["entity_relations"].append(
                    {
                        "source_type": src_type,
                        "source_id": src_uid,
                        "target_type": tgt_type,
                        "target_id": UUID(str(tgt)),
                        "relation_kind": rel_kind,
                    }
                )

    # 1. Tags
    for idx, src in enumerate(workspace.get("tags", [])):
        row = _project_source_record(
            "tags",
            src,
            undef_fields=_undef_fields(undef_ws, ("tags", idx)),
            field_to_col={},
            errors=errors,
        )
        expected["tags"].append(row)

    # 2. Collections
    for idx, src in enumerate(workspace.get("collections", [])):
        row = _project_source_record(
            "collections",
            src,
            undef_fields=_undef_fields(undef_ws, ("collections", idx)),
            field_to_col={},
            errors=errors,
        )
        expected["collections"].append(row)
        register_entity(UUID(src["id"]), "collection", row)

    # 3. Attachments + tags
    for idx, src in enumerate(workspace.get("attachments", [])):
        uid = UUID(src["id"])
        u_fields = _undef_fields(undef_ws, ("attachments", idx))
        extra: dict[str, object] = {}
        if ("mimeType" not in src or "mimeType" in u_fields) and src["id"] in blobs_by_id:
            extra["mime_type"] = blobs_by_id[src["id"]]["mimeType"]
        row = _project_source_record(
            "attachments",
            src,
            undef_fields=u_fields,
            field_to_col={},
            extra_cols=extra,
            ignored_fields=frozenset({"isDemo", "tagIds"}),
            errors=errors,
        )
        expected["attachments"].append(row)
        register_entity(uid, "attachment", row)
        for tag_id in src.get("tagIds") or []:
            expected["attachment_tags"].append({"attachment_id": uid, "tag_id": UUID(str(tag_id))})

    # 4. Inbox items
    for idx, src in enumerate(workspace.get("inbox", [])):
        uid = UUID(src["id"])
        extra = {}
        conv = src.get("convertedTo")
        if conv is not None:
            extra["converted_entity_type"] = conv["type"]
            extra["converted_entity_id"] = UUID(str(conv["id"]))
        row = _project_source_record(
            "inbox_items",
            src,
            undef_fields=_undef_fields(undef_ws, ("inbox", idx)),
            field_to_col={},
            extra_cols=extra,
            ignored_fields=frozenset({"isDemo", "convertedTo"}),
            errors=errors,
        )
        expected["inbox_items"].append(row)
        register_entity(uid, "inbox", row)

    # 5. Resources + tags + relations
    for idx, src in enumerate(workspace.get("resources", [])):
        uid = UUID(src["id"])
        row = _project_source_record(
            "resources",
            src,
            undef_fields=_undef_fields(undef_ws, ("resources", idx)),
            field_to_col={},
            ignored_fields=frozenset(
                {
                    "isDemo",
                    "tagIds",
                    "relatedNoteIds",
                    "relatedTaskIds",
                    "relatedProjectIds",
                    "relatedTopicIds",
                    "attachmentIds",
                }
            ),
            errors=errors,
        )
        expected["resources"].append(row)
        register_entity(uid, "resource", row)
        for tag_id in src.get("tagIds") or []:
            expected["resource_tags"].append({"resource_id": uid, "tag_id": UUID(str(tag_id))})
        add_relations(
            "resource",
            uid,
            [
                ("relatedNoteIds", "note", "linked_note"),
                ("relatedTaskIds", "task", "references"),
                ("relatedProjectIds", "project", "supports"),
                ("relatedTopicIds", "learning_topic", "studies"),
                ("attachmentIds", "attachment", "attached_file"),
            ],
            src,
        )

    # 6. Notes + revisions + links + tags + relations
    for idx, src in enumerate(workspace.get("notes", [])):
        uid = UUID(src["id"])
        row = _project_source_record(
            "notes",
            src,
            undef_fields=_undef_fields(undef_ws, ("notes", idx)),
            field_to_col={},
            ignored_fields=frozenset(
                {
                    "isDemo",
                    "tagIds",
                    "linkedNoteIds",
                    "linkedResourceIds",
                    "linkedProjectIds",
                    "linkedTopicIds",
                    "attachmentIds",
                    "revisions",
                }
            ),
            errors=errors,
        )
        expected["notes"].append(row)
        register_entity(uid, "note", row)
        for tag_id in src.get("tagIds") or []:
            expected["note_tags"].append({"note_id": uid, "tag_id": UUID(str(tag_id))})
        for target_id in src.get("linkedNoteIds") or []:
            expected["note_links"].append({"source_note_id": uid, "target_note_id": UUID(str(target_id))})
        for r_idx, rev in enumerate(src.get("revisions") or []):
            rev_row = _project_source_record(
                "note_revisions",
                rev,
                undef_fields=_undef_fields(undef_ws, ("notes", idx, "revisions", r_idx)),
                field_to_col={"timestamp": "revision_timestamp"},
                extra_cols={"note_id": uid},
                errors=errors,
            )
            expected["note_revisions"].append(rev_row)
        add_relations(
            "note",
            uid,
            [
                ("linkedResourceIds", "resource", "cites"),
                ("linkedProjectIds", "project", "documents"),
                ("linkedTopicIds", "learning_topic", "explains"),
                ("attachmentIds", "attachment", "attached_file"),
            ],
            src,
        )

    # 7. Tasks + subtasks + dependencies + tags + relations
    for idx, src in enumerate(workspace.get("tasks", [])):
        uid = UUID(src["id"])
        row = _project_source_record(
            "tasks",
            src,
            undef_fields=_undef_fields(undef_ws, ("tasks", idx)),
            field_to_col={"recurrence": "recurrence_config"},
            ignored_fields=frozenset({"isDemo", "tagIds", "subtasks", "dependencyIds", "resourceIds", "noteIds"}),
            errors=errors,
        )
        expected["tasks"].append(row)
        register_entity(uid, "task", row)
        for tag_id in src.get("tagIds") or []:
            expected["task_tags"].append({"task_id": uid, "tag_id": UUID(str(tag_id))})
        for dep_id in src.get("dependencyIds") or []:
            expected["task_dependencies"].append({"task_id": uid, "depends_on_task_id": UUID(str(dep_id))})
        for s_idx, sub in enumerate(src.get("subtasks") or []):
            sub_extra: dict[str, object] = {"task_id": uid}
            if sub.get("sortOrder") is None:
                sub_extra["sort_order"] = s_idx
            sub_row = _project_source_record(
                "task_subtasks",
                sub,
                undef_fields=_undef_fields(undef_ws, ("tasks", idx, "subtasks", s_idx)),
                field_to_col={},
                extra_cols=sub_extra,
                errors=errors,
            )
            expected["task_subtasks"].append(sub_row)
        add_relations(
            "task",
            uid,
            [("resourceIds", "resource", "uses"), ("noteIds", "note", "references")],
            src,
        )

    # 8. Projects + milestones + logs + experiments + relations
    for idx, src in enumerate(workspace.get("projects", [])):
        uid = UUID(src["id"])
        row = _project_source_record(
            "projects",
            src,
            undef_fields=_undef_fields(undef_ws, ("projects", idx)),
            field_to_col={},
            ignored_fields=frozenset(
                {"isDemo", "milestones", "logs", "experiments", "resourceIds", "noteIds", "attachmentIds"}
            ),
            errors=errors,
        )
        expected["projects"].append(row)
        register_entity(uid, "project", row)
        for m_idx, ms in enumerate(src.get("milestones") or []):
            ms_extra: dict[str, object] = {"project_id": uid}
            if ms.get("sortOrder") is None:
                ms_extra["sort_order"] = m_idx
            expected["project_milestones"].append(
                _project_source_record(
                    "project_milestones",
                    ms,
                    undef_fields=_undef_fields(undef_ws, ("projects", idx, "milestones", m_idx)),
                    field_to_col={},
                    extra_cols=ms_extra,
                    errors=errors,
                )
            )
        for l_idx, lg in enumerate(src.get("logs") or []):
            expected["project_logs"].append(
                _project_source_record(
                    "project_logs",
                    lg,
                    undef_fields=_undef_fields(undef_ws, ("projects", idx, "logs", l_idx)),
                    field_to_col={"timestamp": "logged_at"},
                    extra_cols={"project_id": uid},
                    errors=errors,
                )
            )
        for e_idx, exp in enumerate(src.get("experiments") or []):
            expected["project_experiments"].append(
                _project_source_record(
                    "project_experiments",
                    exp,
                    undef_fields=_undef_fields(undef_ws, ("projects", idx, "experiments", e_idx)),
                    field_to_col={},
                    extra_cols={"project_id": uid},
                    errors=errors,
                )
            )
        add_relations(
            "project",
            uid,
            [
                ("resourceIds", "resource", "uses"),
                ("noteIds", "note", "documented_by"),
                ("attachmentIds", "attachment", "attached_file"),
            ],
            src,
        )

    # 9. Learning tracks -> prerequisites -> modules -> topics -> activities / questions / attempts
    for idx, src in enumerate(workspace.get("learningTracks", [])):
        track_uid = UUID(src["id"])
        row = _project_source_record(
            "learning_tracks",
            src,
            undef_fields=_undef_fields(undef_ws, ("learningTracks", idx)),
            field_to_col={},
            ignored_fields=frozenset({"isDemo", "prerequisiteTrackIds", "modules", "resourceIds", "noteIds"}),
            errors=errors,
        )
        expected["learning_tracks"].append(row)
        register_entity(track_uid, "learning_track", row)
        for pre_id in src.get("prerequisiteTrackIds") or []:
            expected["learning_track_prerequisites"].append(
                {"track_id": track_uid, "prerequisite_track_id": UUID(str(pre_id))}
            )
        add_relations(
            "learning_track",
            track_uid,
            [("resourceIds", "resource", "uses"), ("noteIds", "note", "documented_by")],
            src,
        )
        for m_idx, mod in enumerate(src.get("modules") or []):
            mod_uid = UUID(mod["id"])
            mod_extra: dict[str, object] = {"track_id": track_uid}
            if mod.get("sortOrder") is None:
                mod_extra["sort_order"] = m_idx
            expected["learning_modules"].append(
                _project_source_record(
                    "learning_modules",
                    mod,
                    undef_fields=_undef_fields(undef_ws, ("learningTracks", idx, "modules", m_idx)),
                    field_to_col={},
                    extra_cols=mod_extra,
                    ignored_fields=frozenset({"isDemo", "topics"}),
                    errors=errors,
                )
            )
            for t_idx, top in enumerate(mod.get("topics") or []):
                top_uid = UUID(top["id"])
                top_extra: dict[str, object] = {"track_id": track_uid, "module_id": mod_uid}
                if top.get("sortOrder") is None:
                    top_extra["sort_order"] = t_idx
                top_row = _project_source_record(
                    "learning_topics",
                    top,
                    undef_fields=_undef_fields(undef_ws, ("learningTracks", idx, "modules", m_idx, "topics", t_idx)),
                    field_to_col={},
                    extra_cols=top_extra,
                    ignored_fields=frozenset(
                        {"isDemo", "resourceIds", "noteIds", "activities", "practiceQuestions", "revisionHistory"}
                    ),
                    errors=errors,
                )
                expected["learning_topics"].append(top_row)
                register_entity(top_uid, "learning_topic", top_row)
                add_relations(
                    "learning_topic",
                    top_uid,
                    [("resourceIds", "resource", "uses"), ("noteIds", "note", "documented_by")],
                    top,
                )
                for a_idx, act in enumerate(top.get("activities") or []):
                    act_extra: dict[str, object] = {"topic_id": top_uid}
                    if act.get("sortOrder") is None:
                        act_extra["sort_order"] = a_idx
                    expected["learning_activities"].append(
                        _project_source_record(
                            "learning_activities",
                            act,
                            undef_fields=_undef_fields(
                                undef_ws,
                                ("learningTracks", idx, "modules", m_idx, "topics", t_idx, "activities", a_idx),
                            ),
                            field_to_col={},
                            extra_cols=act_extra,
                            errors=errors,
                        )
                    )
                for q_idx, q in enumerate(top.get("practiceQuestions") or []):
                    q_extra: dict[str, object] = {"topic_id": top_uid}
                    if q.get("sortOrder") is None:
                        q_extra["sort_order"] = q_idx
                    expected["learning_practice_questions"].append(
                        _project_source_record(
                            "learning_practice_questions",
                            q,
                            undef_fields=_undef_fields(
                                undef_ws,
                                ("learningTracks", idx, "modules", m_idx, "topics", t_idx, "practiceQuestions", q_idx),
                            ),
                            field_to_col={},
                            extra_cols=q_extra,
                            errors=errors,
                        )
                    )
                for r_idx, att in enumerate(top.get("revisionHistory") or []):
                    expected["learning_revision_attempts"].append(
                        _project_source_record(
                            "learning_revision_attempts",
                            att,
                            undef_fields=_undef_fields(
                                undef_ws,
                                ("learningTracks", idx, "modules", m_idx, "topics", t_idx, "revisionHistory", r_idx),
                            ),
                            field_to_col={"timestamp": "attempted_at"},
                            extra_cols={"topic_id": top_uid},
                            errors=errors,
                        )
                    )

    # 10. Learning sessions
    for idx, src in enumerate(workspace.get("learningSessions", [])):
        expected["learning_sessions"].append(
            _project_source_record(
                "learning_sessions",
                src,
                undef_fields=_undef_fields(undef_ws, ("learningSessions", idx)),
                field_to_col={},
                errors=errors,
            )
        )

    # 11. Goals + milestones + links
    for idx, src in enumerate(workspace.get("goals", [])):
        uid = UUID(src["id"])
        row = _project_source_record(
            "goals",
            src,
            undef_fields=_undef_fields(undef_ws, ("goals", idx)),
            field_to_col={},
            ignored_fields=frozenset({"isDemo", "milestones", "projectIds", "trackIds"}),
            errors=errors,
        )
        expected["goals"].append(row)
        register_entity(uid, "goal", row)
        for m_idx, ms in enumerate(src.get("milestones") or []):
            ms_extra: dict[str, object] = {"goal_id": uid}
            if ms.get("sortOrder") is None:
                ms_extra["sort_order"] = m_idx
            expected["goal_milestones"].append(
                _project_source_record(
                    "goal_milestones",
                    ms,
                    undef_fields=_undef_fields(undef_ws, ("goals", idx, "milestones", m_idx)),
                    field_to_col={},
                    extra_cols=ms_extra,
                    errors=errors,
                )
            )
        for pid in src.get("projectIds") or []:
            expected["goal_projects"].append({"goal_id": uid, "project_id": UUID(str(pid))})
        for tid in src.get("trackIds") or []:
            expected["goal_learning_tracks"].append({"goal_id": uid, "track_id": UUID(str(tid))})

    # 12. Calendar events
    for idx, src in enumerate(workspace.get("calendarEvents", [])):
        uid = UUID(src["id"])
        extra = {}
        linked = src.get("linkedEntity")
        if linked is not None:
            extra["linked_entity_type"] = linked["type"]
            extra["linked_entity_id"] = UUID(str(linked["id"]))
        row = _project_source_record(
            "calendar_events",
            src,
            undef_fields=_undef_fields(undef_ws, ("calendarEvents", idx)),
            field_to_col={"date": "event_date"},
            extra_cols=extra,
            ignored_fields=frozenset({"isDemo", "linkedEntity"}),
            errors=errors,
        )
        expected["calendar_events"].append(row)
        register_entity(uid, "calendar_event", row)

    # 13. Focus sessions
    for idx, src in enumerate(workspace.get("focusSessions", [])):
        expected["focus_sessions"].append(
            _project_source_record(
                "focus_sessions",
                src,
                undef_fields=_undef_fields(undef_ws, ("focusSessions", idx)),
                field_to_col={},
                errors=errors,
            )
        )

    # 14. Custom databases -> properties, views, records, typed cells
    for idx, src in enumerate(workspace.get("databases", [])):
        db_uid = UUID(src["id"])
        row = _project_source_record(
            "custom_databases",
            src,
            undef_fields=_undef_fields(undef_ws, ("databases", idx)),
            field_to_col={},
            ignored_fields=frozenset({"isDemo", "properties", "views", "records"}),
            errors=errors,
        )
        expected["custom_databases"].append(row)
        register_entity(db_uid, "database", row)

        for p_idx, prop in enumerate(src.get("properties") or []):
            prop_key = prop["id"]
            prop_uid = uuid5(db_uid, "properties/" + prop_key)
            prop_defs[db_uid, prop_key] = dict(prop, resolved_id=prop_uid)
            prop_extra: dict[str, object] = {
                "id": prop_uid,
                "database_id": db_uid,
                "property_key": prop_key,
            }
            if prop.get("sortOrder") is None:
                prop_extra["sort_order"] = p_idx
            expected["custom_database_properties"].append(
                _project_source_record(
                    "custom_database_properties",
                    prop,
                    undef_fields=_undef_fields(undef_ws, ("databases", idx, "properties", p_idx)),
                    field_to_col={"type": "property_type", "options": "options_json", "width": "width_px"},
                    extra_cols=prop_extra,
                    ignored_fields=frozenset({"isDemo", "id"}),
                    errors=errors,
                )
            )

        for v_idx, view in enumerate(src.get("views") or []):
            view_key = view["id"]
            view_uid = uuid5(db_uid, "views/" + view_key)
            view_norm = dict(view)
            for vfield in ("groupByPropertyId", "sortByPropertyId", "sortDir"):
                if view_norm.get(vfield) == "":
                    view_norm[vfield] = None
            view_extra: dict[str, object] = {
                "id": view_uid,
                "database_id": db_uid,
                "view_key": view_key,
            }
            if view_norm.get("sortOrder") is None:
                view_extra["sort_order"] = v_idx
            expected["custom_database_views"].append(
                _project_source_record(
                    "custom_database_views",
                    view_norm,
                    undef_fields=_undef_fields(undef_ws, ("databases", idx, "views", v_idx)),
                    field_to_col={
                        "type": "view_type",
                        "groupByPropertyId": "group_by_property_key",
                        "sortByPropertyId": "sort_by_property_key",
                    },
                    extra_cols=view_extra,
                    ignored_fields=frozenset({"isDemo", "id"}),
                    errors=errors,
                )
            )

        for r_idx, rec in enumerate(src.get("records") or []):
            rec_uid = UUID(rec["id"])
            rec_extra: dict[str, object] = {"database_id": db_uid}
            if rec.get("sortOrder") is None:
                rec_extra["sort_order"] = r_idx
            expected["custom_database_records"].append(
                _project_source_record(
                    "custom_database_records",
                    rec,
                    undef_fields=_undef_fields(undef_ws, ("databases", idx, "records", r_idx)),
                    field_to_col={},
                    extra_cols=rec_extra,
                    ignored_fields=frozenset({"isDemo", "values"}),
                    errors=errors,
                )
            )
            for prop_key, cell_val in (rec.get("values") or {}).items():
                prop_meta = prop_defs.get((db_uid, prop_key))
                if prop_meta is None:
                    errors.append("custom_database_record_values.unknown_property")
                else:
                    expected_cells.append((db_uid, rec_uid, prop_meta["resolved_id"], prop_meta, cell_val))

    # 15. Activities
    for idx, src in enumerate(workspace.get("activities", [])):
        expected["activity_records"].append(
            _project_source_record(
                "activity_records",
                src,
                undef_fields=_undef_fields(undef_ws, ("activities", idx)),
                field_to_col={"timestamp": "occurred_at"},
                errors=errors,
            )
        )

    # 16. Saved custom views
    for idx, src in enumerate(workspace.get("savedViews", [])):
        expected["saved_custom_views"].append(
            _project_source_record(
                "saved_custom_views",
                src,
                undef_fields=_undef_fields(undef_ws, ("savedViews", idx)),
                field_to_col={},
                errors=errors,
            )
        )

    # 17. Workspace preferences + pinned items + review reflections
    prefs_undef = _undef_fields(undef_prefs, ())
    prefs_extra: dict[str, object] = {}
    if "motionPreference" not in prefs_doc or "motionPreference" in prefs_undef:
        prefs_extra["motion_preference"] = "reduced" if prefs_doc.get("reducedMotion") is True else "full"
    pref_row = _project_source_record(
        "workspace_preferences",
        prefs_doc,
        undef_fields=prefs_undef,
        field_to_col={"interactive3d": "interactive_3d"},
        extra_cols=prefs_extra,
        ignored_fields=frozenset({"isDemo", "pinnedItemRefs", "reviewReflections"}),
        errors=errors,
    )
    expected["workspace_preferences"].append(pref_row)

    for p_idx, ref in enumerate(prefs_doc.get("pinnedItemRefs") or []):
        expected["pinned_items"].append(
            {"entity_type": ref["type"], "entity_id": UUID(str(ref["id"])), "sort_order": p_idx}
        )

    for key, reflection in (prefs_doc.get("reviewReflections") or {}).items():
        expected["review_reflections"].append(
            _project_source_record(
                "review_reflections",
                reflection,
                undef_fields=_undef_fields(undef_prefs, ("reviewReflections", key)),
                field_to_col={},
                errors=errors,
            )
        )

    return expected, expected_cells, entity_types


def _verify_typed_cell(
    actual_row,
    prop_meta: dict,
    raw_val: object,
    entity_types: dict[UUID, str],
) -> bool:
    ptype = prop_meta["type"]
    if raw_val is not None and ptype not in {"text", "long_text"} and _is_blank_cell(ptype, raw_val):
        return actual_row is None
    if actual_row is None:
        return False

    slot_values = {
        "value_text": actual_row.value_text,
        "value_number": actual_row.value_number,
        "value_boolean": actual_row.value_boolean,
        "value_date": actual_row.value_date,
        "value_json": actual_row.value_json,
        "value_relation_entity_id": actual_row.value_relation_entity_id,
        "value_attachment_id": actual_row.value_attachment_id,
    }

    if raw_val is None:
        return actual_row.value_relation_entity_type is None and all(v is None for v in slot_values.values())

    def only_slot(active: str) -> bool:
        return all(
            (val is not None if col == active else val is None)
            for col, val in slot_values.items()
        )

    if ptype in {"text", "long_text", "select", "status", "url"}:
        if actual_row.value_relation_entity_type is not None:
            return False
        if ptype in {"select", "status"} and isinstance(raw_val, str):
            expected_str = raw_val.strip()
        else:
            expected_str = raw_val
        return only_slot("value_text") and actual_row.value_text == expected_str

    if ptype == "number":
        if actual_row.value_relation_entity_type is not None:
            return False
        if not only_slot("value_number") or isinstance(raw_val, bool):
            return False
        if isinstance(raw_val, (int, float)):
            return actual_row.value_number == Decimal(str(raw_val))
        return False

    if ptype == "date":
        if actual_row.value_relation_entity_type is not None:
            return False
        if not only_slot("value_date") or not isinstance(raw_val, str):
            return False
        try:
            return actual_row.value_date == date.fromisoformat(raw_val)
        except ValueError:
            return False

    if ptype == "checkbox":
        if actual_row.value_relation_entity_type is not None:
            return False
        return only_slot("value_boolean") and actual_row.value_boolean is raw_val

    if ptype == "multi_select":
        if actual_row.value_relation_entity_type is not None:
            return False
        if not only_slot("value_json") or not isinstance(raw_val, list):
            return False
        return actual_row.value_json == raw_val

    if ptype == "relation":
        if not only_slot("value_relation_entity_id") or actual_row.value_relation_entity_type is None:
            return False
        if isinstance(raw_val, dict):
            target_uid = UUID(str(raw_val["id"]))
            raw_type = raw_val.get("type")
        elif isinstance(raw_val, str):
            target_uid = UUID(raw_val)
            raw_type = None
        else:
            return False
        rel_target = prop_meta.get("relationTarget")
        if rel_target is not None:
            expected_type = rel_target.removesuffix("s")
        else:
            expected_type = entity_types.get(target_uid)
            if expected_type not in _ALLOWED_RELATION_TARGETS:
                return False
        if raw_type is not None and raw_type != expected_type:
            return False
        return (
            actual_row.value_relation_entity_id == target_uid
            and actual_row.value_relation_entity_type == expected_type
        )

    if ptype == "file":
        if actual_row.value_relation_entity_type is not None:
            return False
        if not only_slot("value_attachment_id") or not isinstance(raw_val, str):
            return False
        return actual_row.value_attachment_id == UUID(raw_val)

    return False


def differences(conn, documents, store) -> list[str]:
    if set(WORKSPACE_TABLES) | _NON_WORKSPACE_TABLES != set(Base.metadata.tables):
        raise ArchiveError("Independent reconciler table inventory out of sync with schema metadata")

    errors: list[str] = []
    expected, expected_cells, entity_types = _build_independent_expectations(documents, errors)

    # Verify attachment -> file_objects metadata and physical SHA-256 bytes independently
    objects = Base.metadata.tables["file_objects"]
    links = Base.metadata.tables["attachments"]
    for row in expected["attachments"]:
        obj = conn.execute(
            select(objects)
            .join(links, links.c.file_object_id == objects.c.id)
            .where(links.c.id == row["id"])
        ).mappings().one_or_none()
        sha = str(row["content_hash"])
        expected_mime = row.get("mime_type", "application/octet-stream")
        if (
            not obj
            or obj["content_hash"] != sha
            or obj["byte_size"] != row["size_bytes"]
            or obj["storage_key"] != canonical_storage_key(sha)
            or obj["upload_status"] != "ready"
            or obj["mime_type"] != expected_mime
        ):
            errors.append("attachments.object")
            continue
        if store is None:
            errors.append("attachments.bytes")
            continue
        try:
            with verify(store.path(sha), sha, int(row["size_bytes"])):
                pass
        except (OSError, Unavailable):
            errors.append("attachments.bytes")

    # Verify all non-cell workspace tables
    for name in WORKSPACE_TABLES:
        if name == "custom_database_record_values":
            continue
        table = Base.metadata.tables[name]
        wanted = expected[name]
        keys = [c.name for c in table.primary_key]
        if wanted and "id" not in wanted[0] and keys == ["id"]:
            keys = list(_SINGLE_COL_KEYS[name])
        indexed = {tuple(row[key] for key in keys): row for row in wanted}
        if len(indexed) != len(wanted):
            errors.append(name + ".identity")
        count = 0
        for target in conn.execute(select(table).execution_options(yield_per=256)).mappings():
            count += 1
            row = indexed.pop(tuple(target[key] for key in keys), None)
            if row is None:
                errors.append(name + ".unexpected")
                continue
            for column in table.c:
                if column.nullable and column.name not in row and column.server_default is None and column.default is None:
                    if target[column.name] is not None and column.name not in {"content_json", "file_object_id"}:
                        errors.append(name + "." + column.name)
            for field, value in row.items():
                if target[field] != value:
                    errors.append(name + "." + field)
        if indexed:
            errors.append(name + ".identity")
        if count != len(wanted):
            errors.append(name + ".count")

    # Verify all custom_database_record_values cells independently
    values_table = Base.metadata.tables["custom_database_record_values"]
    actual_cells = {(r.database_id, r.record_id, r.property_id): r for r in conn.execute(select(values_table))}
    for database_uid, record_uid, prop_uid, prop_meta, raw_val in expected_cells:
        saved = actual_cells.pop((database_uid, record_uid, prop_uid), None)
        if not _verify_typed_cell(saved, prop_meta, raw_val, entity_types):
            errors.append("custom_database_record_values.value")
    if actual_cells:
        errors.append("custom_database_record_values.unexpected")

    return errors


def reconcile(conn, documents, store) -> None:
    errors = differences(conn, documents, store)
    if errors:
        raise ArchiveError("Source reconciliation failed: " + ", ".join(sorted(set(errors))))
