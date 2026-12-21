"""Checks applied before the first reservation or logical insert."""
from collections import Counter
from uuid import UUID

from app.cli.migration_archive import require
from app.database.base import Base


def check_plan(plan):
    tags, collections, prefs, attachments, graph = plan
    rows, cells, props = graph
    tables = dict(rows)
    tables["tags"] = tags
    tables["collections"] = collections
    tables["attachments"] = [row for row, _ in attachments]
    tables["workspace_preferences"] = [prefs]
    tables["workspace_entities"] = list(rows["workspace_entities"])
    for name, kind in (("collections", "collection"), ("attachments", "attachment")):
        tables["workspace_entities"].extend(dict(id=r["id"], entity_type=kind) for r in tables[name])
    ids = {}
    for name, records in tables.items():
        keys = [row["id"] for row in records if "id" in row]
        require(len(keys) == len(set(keys)), "duplicate identifier in " + name)
        ids[name] = set(keys)
    registry = {r["id"]: r["entity_type"] for r in tables["workspace_entities"]}
    for name, records in tables.items():
        table = Base.metadata.tables[name]
        for fk in table.foreign_keys:
            if fk.column.name != "id" or fk.column.table.name == "file_objects":
                continue
            target = fk.column.table.name
            for record in records:
                uid = record.get(fk.parent.name)
                if uid is None:
                    continue
                require(uid in ids.get(target, set()), "missing target in " + name)
                if target == "workspace_entities":
                    kind = record.get(fk.parent.name.removesuffix("_id") + "_type")
                    if kind:
                        require(registry[uid] == kind, "reference type mismatch")
    for name, key in (("resources", "normalized_url"), ("tags", "name"),
                      ("review_reflections", "period_key")):
        counts = Counter(row[key] for row in tables.get(name, []) if row.get("deleted_at") is None)
        require(all(n == 1 for n in counts.values()), "duplicate " + key)
    for name, key in (("custom_database_properties", "property_key"), ("custom_database_views", "view_key")):
        keys = [(r["database_id"], r[key]) for r in tables.get(name, [])]
        require(len(keys) == len(set(keys)), "duplicate custom database definition")
    for view in tables.get("custom_database_views", []):
        for field in ("group_by_property_key", "sort_by_property_key"):
            if view.get(field):
                require((view["database_id"], view[field]) in props, "unknown view property")
    for name, source, target in (("task_dependencies", "task_id", "depends_on_task_id"),
                                 ("learning_track_prerequisites", "track_id", "prerequisite_track_id")):
        from graphlib import TopologicalSorter, CycleError
        graph_order = TopologicalSorter()
        for edge in tables.get(name, []):
            graph_order.add(edge[source], edge[target])
        try:
            graph_order.prepare()
        except CycleError:
            require(False, "cyclic dependency")
    for database, record, key, raw in cells:
        require((database, key) in props, "unknown custom property")
        prop = props[database, key]
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        if prop["type"] == "file":
            require(isinstance(raw, str), "invalid custom relation")
            require(registry.get(UUID(raw)) == "attachment", "invalid custom relation")
        elif prop["type"] == "relation":
            if isinstance(raw, dict):
                require(set(raw) <= {"id", "type"} and "id" in raw, "invalid custom relation")
                raw_id = raw["id"]
                if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
                    continue
                require(isinstance(raw_id, str), "invalid custom relation")
                target_uid = UUID(raw_id)
                raw_type = raw.get("type")
            else:
                require(isinstance(raw, str), "invalid custom relation")
                target_uid = UUID(raw)
                raw_type = None
            rel_target = prop.get("relationTarget")
            if rel_target is not None:
                expected = rel_target.removesuffix("s")
                require(raw_type in (None, expected) and registry.get(target_uid) == expected, "invalid custom relation")
            else:
                require(registry.get(target_uid) in {"resource", "note", "task", "project"}, "invalid custom relation")
                if raw_type is not None:
                    require(registry.get(target_uid) == raw_type, "invalid custom relation")
    for name, parent in (("notes", "parent_id"), ("goals", "parent_goal_id")):
        parents = {r["id"]: r.get(parent) for r in tables.get(name, [])}
        done = set()
        for start in parents:
            seen = set()
            while start and start not in done:
                require(start not in seen, "cyclic hierarchy")
                seen.add(start)
                start = parents[start]
            done.update(seen)
    return plan
