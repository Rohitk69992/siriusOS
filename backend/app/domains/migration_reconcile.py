"""Read-only source-to-destination audit, independent of run counters and stored fingerprints."""
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select

from app.cli.migration_archive import ArchiveError
from app.database.base import Base
from app.domains.database_service import _extract_cell_value
from app.domains.migration_source import rows_for_workspace
from app.domains.storage import canonical_storage_key, verify, Unavailable


def differences(conn, documents, store):
    from app.cli.migration_rehearsal import WORKSPACE

    tags, collections, prefs, attachments, graph = rows_for_workspace(documents)
    expected, cells, properties = graph
    expected["tags"] = tags
    expected["collections"] = collections
    expected["workspace_preferences"] = [prefs]
    for item in collections:
        expected["workspace_entities"].append(dict(id=item["id"], entity_type="collection",
                                                   created_at=item["created_at"]))
    errors = []
    objects = Base.metadata.tables["file_objects"]
    links = Base.metadata.tables["attachments"]
    for row, tag_ids in attachments:
        expected["attachments"].append(row)
        expected["workspace_entities"].append(dict(id=row["id"], entity_type="attachment",
                                                   created_at=row["created_at"]))
        expected["attachment_tags"].extend(dict(attachment_id=row["id"], tag_id=tag) for tag in tag_ids)
        obj = conn.execute(select(objects).join(links, links.c.file_object_id == objects.c.id)
                           .where(links.c.id == row["id"])).mappings().one_or_none()
        sha = row["content_hash"]
        if (not obj or obj["content_hash"] != sha or obj["byte_size"] != row["size_bytes"]
                or obj["storage_key"] != canonical_storage_key(sha) or obj["upload_status"] != "ready"
                or obj["mime_type"] != row["mime_type"]):
            errors.append("attachments.object")
            continue
        try:
            with verify(store.path(sha), sha, row["size_bytes"]):
                pass
        except (OSError, Unavailable):
            errors.append("attachments.bytes")

    for name in WORKSPACE:
        if name == "custom_database_record_values":
            continue
        table = Base.metadata.tables[name]
        actual = conn.execute(select(table)).mappings().all()
        wanted = expected[name]
        if len(actual) != len(wanted):
            errors.append(name + ".count")
        if not wanted:
            continue
        keys = [c.name for c in table.primary_key]
        if "id" not in wanted[0] and keys == ["id"]:
            keys = {"workspace_preferences": [], "pinned_items": ["entity_type", "entity_id"],
                    "review_reflections": ["period_key"],
                    "entity_relations": ["source_type", "source_id", "target_type", "target_id", "relation_kind"]}[name]
        indexed = {tuple(row[key] for key in keys): row for row in actual}
        for row in wanted:
            target = indexed.pop(tuple(row[key] for key in keys), None)
            if target is None:
                errors.append(name + ".identity")
                continue
            for column in table.c:
                if column.nullable and column.name not in row and column.server_default is None and column.default is None:
                    if target[column.name] is not None and column.name not in {"content_json", "file_object_id"}:
                        errors.append(name + "." + column.name)
            for field, value in row.items():
                if isinstance(target[field], Decimal) and isinstance(value, float):
                    value = Decimal(str(value))
                if target[field] != value:
                    errors.append(name + "." + field)
        if indexed:
            errors.append(name + ".unexpected")
    values = Base.metadata.tables["custom_database_record_values"]
    actual_cells = {(r.database_id, r.record_id, r.property_id): r for r in conn.execute(select(values))}
    for database, record, key, raw in cells:
        prop = properties[database, key]
        saved = actual_cells.pop((database, record, UUID(prop["id"])), None)
        value = _extract_cell_value(saved, SimpleNamespace(property_type=prop["type"])) if saved else None
        if value != raw:
            errors.append("custom_database_record_values.value")
    if actual_cells:
        errors.append("custom_database_record_values.unexpected")
    return errors


def reconcile(conn, documents, store):
    errors = differences(conn, documents, store)
    if errors:
        raise ArchiveError("Source reconciliation failed: " + ", ".join(sorted(set(errors))))
