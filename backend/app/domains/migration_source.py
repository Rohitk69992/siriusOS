"""Transform directly representable source rows for transactional import.

The caller must reject a source with unmapped data before allowing destination writes.
"""
from datetime import date, datetime, time
import re
from uuid import UUID

from sqlalchemy import Date, DateTime, Time, Uuid, select
from app.domains.migration_validation import check_plan
from app.domains.migration_graph import plan_graph, write_graph

from app.cli.migration_archive import ArchiveError, require
from app.domains.shared import acquire_domain_lock
from app.domains.storage import LOCK, verify
from app.models.library import Attachment, AttachmentTag, FileObject
from app.models.knowledge import Collection, Tag
from app.models.workspace import WorkspaceEntity, WorkspacePreferences


def mapped_row(table, source, allowed, aliases=None):
    aliases = aliases or {}
    require(isinstance(source, dict) and source.keys() <= allowed, "unmapped source field")
    require(not source.get("isDemo", False), "demo record requires an explicit policy")
    row = {}
    for field, value in source.items():
        if field == "isDemo":
            continue
        key = aliases.get(field) or re.sub(r"(?<!^)(?=[A-Z])", "_", field).lower()
        column = table.c[key]
        if value is not None:
            if isinstance(column.type, Uuid):
                value = UUID(value)
            elif isinstance(column.type, DateTime):
                value = datetime.fromisoformat(value)
                require(value.tzinfo is not None, "ambiguous timestamp")
            elif isinstance(column.type, Time):
                value = time.fromisoformat(value)
            elif isinstance(column.type, Date):
                value = date.fromisoformat(value)
        row[key] = value
    return row


def rows_for_workspace(documents):
    workspace = documents["workspace.json"]
    graph = plan_graph(documents, mapped_row)
    times = {"createdAt", "updatedAt"}
    tags = []
    for source in workspace["tags"]:
        require({"id", "name"} | times <= source.keys(), "missing tag fields")
        require(source["name"] == source["name"].strip().lower(), "tag canonicalization conflict")
        tags.append(mapped_row(Tag.__table__, source, times | {"id", "name", "color", "isDemo"}))
    collections = {}
    for source in workspace["collections"]:
        required = {"id", "name", "description", "icon", "parentId", "favorite", "sortOrder"} | times
        require(required <= source.keys(), "missing collection fields")
        row = mapped_row(Collection.__table__, source, required | {"color", "archivedAt", "deletedAt", "isDemo"})
        require(row["id"] not in collections, "duplicate normalized collection identity")
        collections[row["id"]] = row
    ordered = []
    visited = set()
    for item in collections:
        path = []
        walking = set()
        parent = item
        while parent is not None and parent not in visited:
            require(parent in collections and parent not in walking, "missing or cyclic collection parent")
            walking.add(parent)
            path.append(parent)
            parent = collections[parent]["parent_id"]
        ordered.extend(collections[key] for key in reversed(path))
        visited.update(path)
    preferences = dict(documents["preferences.json"])
    preferences.pop("pinnedItemRefs")
    preferences.pop("reviewReflections")
    allowed = set("""ownerName theme density textScale reducedMotion motionPreference ambientEffects interactive3d
    performanceMode sidebarCollapsed sidebarCompact sidebarWidth collapsedSidebarGroups defaultResourceView
    defaultCollectionId timezone dateFormat dashboardWidgets utilityRailCollapsed utilityRailWidth utilityRailWidgets
    quickScratchpad quickScratchpadUpdatedAt shortcuts revisionIntervalsDays updatedAt""".split())
    require({"ownerName", "theme", "density", "updatedAt"} <= preferences.keys(), "missing preferences")
    prefs = mapped_row(WorkspacePreferences.__table__, preferences, allowed, {"interactive3d": "interactive_3d"})
    require(prefs.get("default_collection_id") is None or prefs["default_collection_id"] in collections,
            "unknown default collection")
    attachments = []
    tag_ids = {row["id"] for row in tags}
    required = {"id", "name", "originalName", "mimeType", "sizeBytes", "fileKind", "contentHash",
                "collectionId", "tagIds", "favorite"} | times
    optional = {"lastReadPage", "totalPages", "readingProgressPct", "extractedTextSnippet", "lastOpenedAt",
                "archivedAt", "deletedAt", "isDemo"}
    for source in workspace["attachments"]:
        require(required <= source.keys(), "incomplete attachment metadata")
        values = dict(source)
        related = [UUID(key) for key in values.pop("tagIds")]
        require(len(related) == len(set(related)) and set(related) <= tag_ids, "invalid attachment tag")
        row = mapped_row(Attachment.__table__, values, (required - {"tagIds"}) | optional)
        require(row["collection_id"] is None or row["collection_id"] in collections, "missing attachment collection")
        attachments.append((row, related))
    return check_plan((tags, ordered, prefs, attachments, graph))


def persist_new_workspace(conn, documents, *, prepared=None, store=None):
    """Insert within the caller's transaction. Never overwrite a destination row."""
    tags, collections, prefs, attachments, graph = rows_for_workspace(documents)
    prepared = prepared or {}
    require(set(prepared) == {str(row["id"]) for row, _ in attachments}, "unverified attachment set")
    if attachments:
        require(store is not None, "private object storage required")
        acquire_domain_lock(conn, LOCK)
    if conn.scalar(select(WorkspacePreferences.id).limit(1)) is not None:
        raise ArchiveError("existing preferences require conflict resolution")
    for row in tags:
        conn.execute(Tag.__table__.insert().values(**row))
    for row in collections:
        conn.execute(WorkspaceEntity.__table__.insert().values(
            id=row["id"], entity_type="collection", created_at=row["created_at"]))
        conn.execute(Collection.__table__.insert().values(**row))
    for row, related in attachments:
        obj = conn.execute(select(FileObject.__table__).where(
            FileObject.id == prepared[str(row["id"])]).with_for_update()).mappings().one()
        require(obj["upload_status"] == "ready" and obj["content_hash"] == row["content_hash"]
                and obj["byte_size"] == row["size_bytes"] and obj["mime_type"] == row["mime_type"],
                "prepared object identity mismatch")
        with verify(store.path(obj["content_hash"]), obj["content_hash"], obj["byte_size"]):
            pass
        row["file_object_id"] = obj["id"]
        conn.execute(WorkspaceEntity.__table__.insert().values(
            id=row["id"], entity_type="attachment", created_at=row["created_at"]))
        conn.execute(Attachment.__table__.insert().values(**row))
        conn.execute(FileObject.__table__.update().where(FileObject.id == obj["id"]).values(orphaned_at=None))
        for tag in related:
            conn.execute(AttachmentTag.__table__.insert().values(attachment_id=row["id"], tag_id=tag))
        stored_tags = set(conn.scalars(select(AttachmentTag.tag_id).where(AttachmentTag.attachment_id == row["id"])))
        require(stored_tags == set(related), "attachment tag reconciliation failed")
    write_graph(conn, graph)
    pref_id = conn.scalar(WorkspacePreferences.__table__.insert().values(**prefs).returning(WorkspacePreferences.id))
    for table, rows in ((Tag.__table__, tags), (Collection.__table__, collections),
                        (Attachment.__table__, [row for row, _ in attachments]),
                        (WorkspacePreferences.__table__, [dict(prefs, id=pref_id)])):
        for row in rows:
            saved = conn.execute(select(table).where(table.c.id == row["id"])).mappings().one()
            require(all(saved[key] == value for key, value in row.items()), "relational reconciliation failed")
    return {"tags": len(tags), "collections": len(collections), "preferences": 1, "attachments": len(attachments)}
