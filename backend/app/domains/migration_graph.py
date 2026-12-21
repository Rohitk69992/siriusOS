"""Plan graph edges and child rows before publishing any logical workspace records."""
from collections import defaultdict
from decimal import Decimal
from itertools import groupby, islice
import re
from uuid import UUID, uuid5

from sqlalchemy.orm import Session

from app.cli.migration_archive import require
from app.cli.migration_inventory import TABLES
from app.database.base import Base
from app.domains.database_service import _build_cell_slots, validate_safe_url
from app.domains.html_sanitizer import sanitize_rich_html

TYPES = {"resources": "resource", "notes": "note", "projects": "project", "tasks": "task",
         "learning_tracks": "learning_track", "learning_topics": "learning_topic", "goals": "goal",
         "calendar_events": "calendar_event", "custom_databases": "database", "inbox_items": "inbox"}
CHILDREN = {
    "projects": {"milestones": ("project_milestones", "projectId"), "logs": ("project_logs", "projectId"),
                 "experiments": ("project_experiments", "projectId")},
    "tasks": {"subtasks": ("task_subtasks", "taskId")},
    "notes": {"revisions": ("note_revisions", "noteId")},
    "goals": {"milestones": ("goal_milestones", "goalId")},
    "learning_tracks": {"modules": ("learning_modules", "trackId")},
    "learning_modules": {"topics": ("learning_topics", "moduleId")},
    "learning_topics": {"activities": ("learning_activities", "topicId"),
                        "practiceQuestions": ("learning_practice_questions", "topicId"),
                        "revisionHistory": ("learning_revision_attempts", "topicId")},
    "custom_databases": {"properties": ("custom_database_properties", "databaseId"),
                         "views": ("custom_database_views", "databaseId"),
                         "records": ("custom_database_records", "databaseId")},
}
ALIASES = {
    "activity_records": {"timestamp": "occurred_at"},
    "project_logs": {"timestamp": "logged_at"}, "note_revisions": {"timestamp": "revision_timestamp"},
    "learning_revision_attempts": {"timestamp": "attempted_at"}, "tasks": {"recurrence": "recurrence_config"},
    "calendar_events": {"date": "event_date"},
    "custom_database_properties": {"type": "property_type", "options": "options_json", "width": "width_px"},
    "custom_database_views": {"type": "view_type", "groupByPropertyId": "group_by_property_key",
                              "sortByPropertyId": "sort_by_property_key"},
}
LINKS = {
    "linkedNoteIds": ("note_links", "source_note_id", "target_note_id"),
    "dependencyIds": ("task_dependencies", "task_id", "depends_on_task_id"),
    "prerequisiteTrackIds": ("learning_track_prerequisites", "track_id", "prerequisite_track_id"),
    "projectIds": ("goal_projects", "goal_id", "project_id"),
    "trackIds": ("goal_learning_tracks", "goal_id", "track_id"),
}
EDGES = {
    "relatedNoteIds": ("note", "linked_note"), "relatedTaskIds": ("task", "references"),
    "relatedProjectIds": ("project", "supports"), "relatedTopicIds": ("learning_topic", "studies"),
    "linkedResourceIds": ("resource", "cites"), "linkedProjectIds": ("project", "documents"),
    "linkedTopicIds": ("learning_topic", "explains"), "attachmentIds": ("attachment", "attached_file"),
    "resourceIds": ("resource", "uses"), "noteIds": ("note", "documented_by"),
}


def camel(name):
    head, *tail = name.split("_")
    return head + "".join(word.capitalize() for word in tail)


def plan_graph(documents, mapped_row):
    rows = defaultdict(list)
    cells = []
    props = {}
    raw_undef = documents.get("undefined.json", {})
    undef_ws = {tuple(p) for p in raw_undef.get("workspace.json", [])}
    undef_prefs = {tuple(p) for p in raw_undef.get("preferences.json", [])}

    def undef_fields(undef_set, prefix):
        return {
            p[-1]
            for p in undef_set
            if len(p) == len(prefix) + 1 and p[:-1] == prefix and isinstance(p[-1], str)
        }

    def add(name, source, path_prefix, undef_set):
        table = Base.metadata.tables[name]
        values = dict(source)
        field_undef = undef_fields(undef_set, path_prefix)
        uid = UUID(values["id"])
        if "contentHtml" in values and values["contentHtml"] is not None:
            require(isinstance(values["contentHtml"], str), "invalid note HTML")
            if values["contentHtml"] != "":
                require(sanitize_rich_html(values["contentHtml"]) == values["contentHtml"], "HTML requires review")
        if values.get("url"):
            require(validate_safe_url(values["url"]).valid, "unsafe URL")
        if name == "custom_database_views":
            for vfield in ("groupByPropertyId", "sortByPropertyId", "sortDir"):
                if values.get(vfield) == "":
                    values[vfield] = None
        for field, (child, fk) in CHILDREN.get(name, {}).items():
            raw_children = values.pop(field, [])
            if raw_children is None and field in field_undef:
                raw_children = []
            field_undef.discard(field)
            require(isinstance(raw_children, list), "invalid nested collection")
            for index, original in enumerate(raw_children):
                item = dict(original)
                require(item.get(fk, str(uid)) == str(uid), "child owner mismatch")
                item[fk] = str(uid)
                if child == "learning_topics":
                    require(item.get("trackId", values["trackId"]) == values["trackId"], "topic track mismatch")
                    item["trackId"] = values["trackId"]
                if child in ("custom_database_properties", "custom_database_views"):
                    key = item["id"]
                    item["propertyKey" if field == "properties" else "viewKey"] = key
                    item["id"] = str(uuid5(uid, field + "/" + key))
                    if field == "properties":
                        props[uid, key] = item
                if "sort_order" in Base.metadata.tables[child].c and (
                    "sortOrder" not in item or item.get("sortOrder") is None
                ):
                    item["sortOrder"] = index
                add(child, item, (*path_prefix, field, index), undef_set)
        if name == "custom_database_records":
            raw_vals = values.pop("values", {})
            if raw_vals is None and "values" in field_undef:
                raw_vals = {}
            field_undef.discard("values")
            require(isinstance(raw_vals, dict), "invalid database record values")
            for key, value in raw_vals.items():
                cells.append((UUID(values["databaseId"]), uid, key, value))
        if name in ("resources", "notes", "tasks"):
            kind = TYPES[name]
            raw_tags = values.pop("tagIds", [])
            if raw_tags is None and "tagIds" in field_undef:
                raw_tags = []
            field_undef.discard("tagIds")
            require(isinstance(raw_tags, list), "invalid tag reference list")
            seen_tags = set()
            for tag in raw_tags:
                t_uid = UUID(tag)
                require(t_uid not in seen_tags, "duplicate tag reference")
                seen_tags.add(t_uid)
                rows[kind + "_tags"].append({kind + "_id": uid, "tag_id": t_uid})
        for field, (join, left, right) in LINKS.items():
            if field in values:
                require(left == TYPES.get(name, "") + "_id" or
                        (name, field) in {("notes", "linkedNoteIds"), ("learning_tracks", "prerequisiteTrackIds")},
                        "unexpected relationship owner")
            raw_targets = values.pop(field, [])
            if raw_targets is None and field in field_undef:
                raw_targets = []
            field_undef.discard(field)
            require(isinstance(raw_targets, list), "invalid link list")
            seen_targets = set()
            for target in raw_targets:
                t_uid = UUID(target)
                require(t_uid not in seen_targets, "duplicate link reference")
                if name in ("notes", "tasks", "learning_tracks"):
                    require(t_uid != uid, "self-referential link")
                seen_targets.add(t_uid)
                rows[join].append({left: uid, right: t_uid})
        seen_edges = set()
        for field, (target_type, relation) in EDGES.items():
            raw_edges = values.pop(field, [])
            if raw_edges is None and field in field_undef:
                raw_edges = []
            field_undef.discard(field)
            require(isinstance(raw_edges, list), "invalid relation list")
            rel_kind = "references" if name == "tasks" and field == "noteIds" else relation
            for target in raw_edges:
                t_uid = UUID(target)
                require(not (target_type == TYPES[name] and t_uid == uid), "self-referential entity relation")
                edge_key = (target_type, t_uid, rel_kind)
                require(edge_key not in seen_edges, "duplicate entity relation")
                seen_edges.add(edge_key)
                rows["entity_relations"].append(dict(source_type=TYPES[name], source_id=uid,
                    target_type=target_type, target_id=t_uid,
                    relation_kind=rel_kind))
        for field, prefix in (("convertedTo", "convertedEntity"), ("linkedEntity", "linkedEntity")):
            ref = values.pop(field, None)
            field_undef.discard(field)
            if ref is not None:
                require(isinstance(ref, dict) and set(ref) == {"type", "id"}, "invalid polymorphic reference")
                values[prefix + "Type"] = ref["type"]
                values[prefix + "Id"] = ref["id"]
        aliases = ALIASES.get(name, {})
        excluded = {"version", "search_vector", "content_json"} | set(aliases.values())
        if name in TYPES:
            excluded.add("entity_type")
        allowed = {camel(c.name) for c in table.c if c.name not in excluded} | set(aliases) | {"isDemo"}
        row = mapped_row(table, values, allowed, aliases, undefined_fields=field_undef)
        if name in TYPES:
            registry = dict(id=uid, entity_type=TYPES[name])
            if "created_at" in row:
                registry["created_at"] = row["created_at"]
            rows["workspace_entities"].append(registry)
        rows[name].append(row)

    for domain, table in TABLES.items():
        if domain not in {"tags", "attachments", "collections"}:
            for index, source in enumerate(documents["workspace.json"][domain]):
                add(table, source, (domain, index), undef_ws)
    prefs = documents["preferences.json"]
    seen_pins = set()
    for index, ref in enumerate(prefs.get("pinnedItemRefs", [])):
        require(isinstance(ref, dict) and set(ref) == {"type", "id"}, "invalid pin")
        pin_key = (ref["type"], UUID(ref["id"]))
        require(pin_key not in seen_pins, "duplicate pin")
        seen_pins.add(pin_key)
        rows["pinned_items"].append(dict(entity_type=ref["type"], entity_id=pin_key[1], sort_order=index))
    for key, reflection in prefs.get("reviewReflections", {}).items():
        require(isinstance(reflection, dict) and key == reflection.get("periodKey"), "reflection period mismatch")
        rows["review_reflections"].append(mapped_row(Base.metadata.tables["review_reflections"], reflection,
            {"periodKey", "periodType", "observations", "nextPriorities", "updatedAt"},
            undefined_fields=undef_fields(undef_prefs, ("reviewReflections", key))))
    return rows, cells, props


def write_graph(conn, plan):
    rows, cells, props = plan
    for table in Base.metadata.sorted_tables:
        pending = rows.get(table.name, [])
        parent = {"notes": "parent_id", "goals": "parent_goal_id"}.get(table.name)
        inserted = set()
        while pending:
            waiting, ready = [], []
            for row in pending:
                if parent and row.get(parent) and row[parent] not in inserted:
                    waiting.append(row)
                else:
                    ready.append(row)
            # Only group equal input shapes. Omitted fields must still use server defaults.
            for shape, group in groupby(ready, key=frozenset):
                batch_size = 256 if "id" in shape else 1
                while batch := list(islice(group, batch_size)):
                    result = conn.execute(table.insert().returning(table), batch).mappings()
                    if "id" in shape:
                        by_id = {saved["id"]: saved for saved in result}
                        require(len(by_id) == len(batch), "graph row count mismatch")
                    for row in batch:
                        saved = by_id[row["id"]] if "id" in shape else result.one()
                        for k, v in row.items():
                            if isinstance(saved[k], Decimal) and isinstance(v, float):
                                v = Decimal(str(v))
                            require(saved[k] == v, "graph row mismatch")
                        inserted.add(row.get("id"))
            require(len(waiting) < len(pending), "cyclic or missing parent")
            pending = waiting
    with Session(bind=conn) as db:
        for database, record, key, value in cells:
            prop = props[database, key]
            ptype = prop["type"]
            if ptype == "number" and isinstance(value, str):
                require(not value.strip(), "cell normalization requires review")
            if ptype == "url" and isinstance(value, str) and value.strip():
                require(
                    value == value.strip()
                    and bool(re.match(r"^https?://", value, re.IGNORECASE))
                    and validate_safe_url(value).valid,
                    "cell normalization requires review",
                )
                slots = {"value_text": value}
            else:
                slots = _build_cell_slots(db, prop_type=ptype, options=prop.get("options"),
                                          relation_target=prop.get("relationTarget"), raw_val=value, prop_label="cell")
            if slots is None:
                is_blank = (
                    value is None
                    or (isinstance(value, str) and (value == "" if ptype in {"text", "long_text"} else not value.strip()))
                    or (isinstance(value, dict) and ptype == "relation" and not str(value.get("id") or "").strip())
                )
                require(is_blank, "cell value would be lost")
                continue
            table = Base.metadata.tables["custom_database_record_values"]
            saved = conn.execute(table.insert().values(database_id=database, record_id=record,
                property_id=UUID(prop["id"]), **slots).returning(table)).mappings().one()
            require(all(saved[k] == v for k, v in slots.items()), "cell mismatch")
            if "value_text" in slots or "value_json" in slots:
                require(value == slots.get("value_text", slots.get("value_json")), "cell normalization requires review")
            if "value_relation_entity_id" in slots and isinstance(value, dict):
                require(str(value.get("id")) == str(slots["value_relation_entity_id"]), "cell normalization requires review")
