"""Plan graph edges and child rows before publishing any logical workspace records."""
from collections import defaultdict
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

    def add(name, source):
        table = Base.metadata.tables[name]
        values = dict(source)
        uid = UUID(values["id"])
        if "contentHtml" in values:
            require(sanitize_rich_html(values["contentHtml"]) == values["contentHtml"], "HTML requires review")
        if values.get("url"):
            require(validate_safe_url(values["url"]).valid, "unsafe URL")
        for field, (child, fk) in CHILDREN.get(name, {}).items():
            for index, original in enumerate(values.pop(field, [])):
                item = dict(original)
                require(item.get(fk, str(uid)) == str(uid), "child owner mismatch")
                item[fk] = str(uid)
                if child == "learning_topics":
                    require(item["trackId"] == values["trackId"], "topic track mismatch")
                if child in ("custom_database_properties", "custom_database_views"):
                    key = item["id"]
                    item["propertyKey" if field == "properties" else "viewKey"] = key
                    item["id"] = str(uuid5(uid, field + "/" + key))
                    if field == "properties":
                        props[uid, key] = item
                if "sort_order" in Base.metadata.tables[child].c:
                    item.setdefault("sortOrder", index)
                add(child, item)
        if name == "custom_database_records":
            for key, value in values.pop("values").items():
                cells.append((UUID(values["databaseId"]), uid, key, value))
        if name in ("resources", "notes", "tasks"):
            kind = TYPES[name]
            for tag in values.pop("tagIds", []):
                rows[kind + "_tags"].append({kind + "_id": uid, "tag_id": UUID(tag)})
        for field, (join, left, right) in LINKS.items():
            if field in values:
                require(left == TYPES.get(name, "") + "_id" or
                        (name, field) in {("notes", "linkedNoteIds"), ("learning_tracks", "prerequisiteTrackIds")},
                        "unexpected relationship owner")
            for target in values.pop(field, []):
                rows[join].append({left: uid, right: UUID(target)})
        for field, (target_type, relation) in EDGES.items():
            for target in values.pop(field, []):
                rows["entity_relations"].append(dict(source_type=TYPES[name], source_id=uid,
                    target_type=target_type, target_id=UUID(target),
                    relation_kind="references" if name == "tasks" and field == "noteIds" else relation))
        for field, prefix in (("convertedTo", "convertedEntity"), ("linkedEntity", "linkedEntity")):
            ref = values.pop(field, None)
            if ref is not None:
                require(set(ref) == {"type", "id"}, "invalid polymorphic reference")
                values[prefix + "Type"] = ref["type"]
                values[prefix + "Id"] = ref["id"]
        aliases = ALIASES.get(name, {})
        excluded = {"version", "search_vector", "content_json"} | set(aliases.values())
        if name in TYPES:
            excluded.add("entity_type")
        allowed = {camel(c.name) for c in table.c if c.name not in excluded} | set(aliases) | {"isDemo"}
        row = mapped_row(table, values, allowed, aliases)
        if name in TYPES:
            registry = dict(id=uid, entity_type=TYPES[name])
            if "created_at" in row:
                registry["created_at"] = row["created_at"]
            rows["workspace_entities"].append(registry)
        rows[name].append(row)

    for domain, table in TABLES.items():
        if domain not in {"tags", "attachments", "collections"}:
            for source in documents["workspace.json"][domain]:
                add(table, source)
    prefs = documents["preferences.json"]
    for index, ref in enumerate(prefs["pinnedItemRefs"]):
        require(set(ref) == {"type", "id"}, "invalid pin")
        rows["pinned_items"].append(dict(entity_type=ref["type"], entity_id=UUID(ref["id"]), sort_order=index))
    for key, reflection in prefs["reviewReflections"].items():
        require(key == reflection["periodKey"], "reflection period mismatch")
        rows["review_reflections"].append(mapped_row(Base.metadata.tables["review_reflections"], reflection,
            {"periodKey", "periodType", "observations", "nextPriorities", "updatedAt"}))
    return rows, cells, props


def write_graph(conn, plan):
    rows, cells, props = plan
    for table in Base.metadata.sorted_tables:
        pending = rows.get(table.name, [])
        parent = {"notes": "parent_id", "goals": "parent_goal_id"}.get(table.name)
        inserted = set()
        while pending:
            waiting = []
            for row in pending:
                if parent and row.get(parent) and row[parent] not in inserted:
                    waiting.append(row)
                    continue
                saved = conn.execute(table.insert().values(**row).returning(table)).mappings().one()
                require(all(saved[k] == v for k, v in row.items()), "graph row mismatch")
                inserted.add(row.get("id"))
            require(len(waiting) < len(pending), "cyclic or missing parent")
            pending = waiting
    with Session(bind=conn) as db:
        for database, record, key, value in cells:
            prop = props[database, key]
            slots = _build_cell_slots(db, prop_type=prop["type"], options=prop.get("options"),
                                      relation_target=prop.get("relationTarget"), raw_val=value, prop_label="cell")
            if slots is None:
                require(value is None, "cell value would be lost")
                continue
            table = Base.metadata.tables["custom_database_record_values"]
            saved = conn.execute(table.insert().values(database_id=database, record_id=record,
                property_id=UUID(prop["id"]), **slots).returning(table)).mappings().one()
            require(all(saved[k] == v for k, v in slots.items()), "cell mismatch")
            if "value_text" in slots or "value_json" in slots:
                require(value == slots.get("value_text", slots.get("value_json")), "cell normalization requires review")
