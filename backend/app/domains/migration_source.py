"""Transform directly representable source rows for transactional import.

The caller must reject a source with unmapped data before allowing destination writes.
"""
from datetime import date, datetime, time
from decimal import Decimal
import re
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Date, DateTime, Integer, Numeric, Time, Uuid, Boolean, select
from app.domains.migration_validation import check_plan
from app.domains.migration_graph import plan_graph, write_graph

from app.cli.migration_archive import ArchiveError, require
from app.core.config import get_security_settings
from app.core.exceptions import AppSecurityError
from app.domains.shared import acquire_domain_lock
from app.domains.storage import LOCK, validate_attachment_policy, verify
from app.models.library import Attachment, AttachmentTag, FileObject
from app.models.knowledge import Collection, Tag
from app.models.workspace import WorkspaceEntity, WorkspacePreferences


def undefined_paths_for(documents, doc_name):
    raw = documents.get("undefined.json", {}).get(doc_name, [])
    return {tuple(path) for path in raw}


def undefined_fields_for(undefined_paths, prefix):
    return {
        path[-1]
        for path in undefined_paths
        if len(path) == len(prefix) + 1 and path[:-1] == prefix and isinstance(path[-1], str)
    }


def mapped_row(table, source, allowed, aliases=None, *, undefined_fields=None):
    aliases = aliases or {}
    require(isinstance(source, dict) and source.keys() <= allowed, "unmapped source field")
    require(not source.get("isDemo", False), "demo record requires an explicit policy")
    row = {}
    for field, value in source.items():
        if field == "isDemo":
            continue
        key = aliases.get(field) or re.sub(r"(?<!^)(?=[A-Z])", "_", field).lower()
        column = table.c[key]
        if value is None:
            if not column.nullable:
                if undefined_fields and field in undefined_fields and (
                    column.server_default is not None or column.default is not None
                ):
                    continue
                require(False, "missing required value for " + table.name + "." + key)
            row[key] = None
            continue
        if isinstance(column.type, Uuid):
            require(isinstance(value, str), "invalid identifier")
            value = UUID(value)
        elif isinstance(column.type, DateTime):
            require(isinstance(value, str), "invalid timestamp")
            value = datetime.fromisoformat(value)
            require(value.tzinfo is not None, "ambiguous timestamp")
        elif isinstance(column.type, Time):
            require(isinstance(value, str), "invalid time")
            value = time.fromisoformat(value)
        elif isinstance(column.type, Date):
            require(isinstance(value, str), "invalid date")
            value = date.fromisoformat(value)
        elif isinstance(column.type, Boolean):
            require(isinstance(value, bool), "invalid boolean")
        elif isinstance(column.type, Integer):
            require(isinstance(value, int) and not isinstance(value, bool), "invalid integer")
        elif isinstance(column.type, Numeric):
            require(isinstance(value, (int, float)) and not isinstance(value, bool), "invalid numeric")
        row[key] = value
    return row


def rows_for_workspace(documents, *, allowed_extensions=None):
    allowed_exts = (
        set(get_security_settings().allowed_storage_extensions)
        if allowed_extensions is None
        else set(allowed_extensions)
    )
    workspace = documents["workspace.json"]
    undefined_ws = undefined_paths_for(documents, "workspace.json")
    undefined_prefs = undefined_paths_for(documents, "preferences.json")
    graph = plan_graph(documents, mapped_row)
    tags = []
    for idx, source in enumerate(workspace["tags"]):
        require({"id", "name"} <= source.keys(), "missing tag fields")
        require(
            isinstance(source["name"], str)
            and source["name"] == source["name"].strip().lower()
            and len(source["name"]) > 0,
            "tag canonicalization conflict",
        )
        tags.append(
            mapped_row(
                Tag.__table__,
                source,
                {"id", "name", "color", "createdAt", "updatedAt", "isDemo"},
                undefined_fields=undefined_fields_for(undefined_ws, ("tags", idx)),
            )
        )
    collections = {}
    for idx, source in enumerate(workspace["collections"]):
        require({"id", "name"} <= source.keys(), "missing collection fields")
        require(isinstance(source["name"], str) and len(source["name"].strip()) > 0, "missing collection name")
        allowed_col = {
            "id", "name", "description", "icon", "color", "parentId",
            "favorite", "sortOrder", "createdAt", "updatedAt", "archivedAt", "deletedAt", "isDemo",
        }
        row = mapped_row(
            Collection.__table__,
            source,
            allowed_col,
            undefined_fields=undefined_fields_for(undefined_ws, ("collections", idx)),
        )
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
            parent = collections[parent].get("parent_id")
        ordered.extend(collections[key] for key in reversed(path))
        visited.update(path)
    preferences = dict(documents["preferences.json"])
    prefs_undef = undefined_fields_for(undefined_prefs, ())
    preferences.pop("pinnedItemRefs", None)
    preferences.pop("reviewReflections", None)
    prefs_undef.discard("pinnedItemRefs")
    prefs_undef.discard("reviewReflections")
    if ("motionPreference" not in preferences or "motionPreference" in prefs_undef) and preferences.get("reducedMotion") is True:
        preferences["motionPreference"] = "reduced"
        prefs_undef.discard("motionPreference")
    allowed = set("""ownerName theme density textScale reducedMotion motionPreference ambientEffects interactive3d
    performanceMode sidebarCollapsed sidebarCompact sidebarWidth collapsedSidebarGroups defaultResourceView
    defaultCollectionId timezone dateFormat dashboardWidgets utilityRailCollapsed utilityRailWidth utilityRailWidgets
    quickScratchpad quickScratchpadUpdatedAt shortcuts revisionIntervalsDays updatedAt""".split())
    require("ownerName" in preferences, "missing preferences")
    prefs = mapped_row(
        WorkspacePreferences.__table__,
        preferences,
        allowed,
        {"interactive3d": "interactive_3d"},
        undefined_fields=prefs_undef,
    )
    if prefs.get("timezone") is not None:
        try:
            ZoneInfo(prefs["timezone"])
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            require(False, "invalid preference timezone")
    if prefs.get("sidebar_width") is not None:
        require(180 <= prefs["sidebar_width"] <= 480, "invalid sidebar width")
    if prefs.get("utility_rail_width") is not None:
        require(240 <= prefs["utility_rail_width"] <= 520, "invalid utility rail width")
    require(prefs.get("default_collection_id") is None or prefs["default_collection_id"] in collections,
            "unknown default collection")
    attachments = []
    tag_ids = {row["id"] for row in tags}
    required = {"id", "name", "originalName", "sizeBytes", "fileKind", "contentHash"}
    optional = {"mimeType", "collectionId", "tagIds", "favorite", "lastReadPage", "totalPages",
                "readingProgressPct", "extractedTextSnippet", "lastOpenedAt", "createdAt",
                "updatedAt", "archivedAt", "deletedAt", "isDemo"}
    blob_mime = {item["id"]: item["mimeType"] for item in documents.get("blobs.json", [])}
    for idx, source in enumerate(workspace["attachments"]):
        require(required <= source.keys(), "incomplete attachment metadata")
        att_undef = undefined_fields_for(undefined_ws, ("attachments", idx))
        values = dict(source)
        raw_tags = values.pop("tagIds", [])
        if raw_tags is None and "tagIds" in att_undef:
            raw_tags = []
        require(isinstance(raw_tags, list), "invalid attachment tag")
        related = [UUID(key) for key in raw_tags]
        require(len(related) == len(set(related)) and set(related) <= tag_ids, "invalid attachment tag")
        att_undef.discard("tagIds")
        if ("mimeType" not in values or "mimeType" in att_undef) and source["id"] in blob_mime:
            values["mimeType"] = blob_mime[source["id"]]
            att_undef.discard("mimeType")
        row = mapped_row(
            Attachment.__table__,
            values,
            (required | optional) - {"tagIds"},
            undefined_fields=att_undef,
        )
        require(row.get("collection_id") is None or row["collection_id"] in collections, "missing attachment collection")
        try:
            validate_attachment_policy(
                row["original_name"],
                row.get("mime_type"),
                row["file_kind"],
                allowed_extensions=allowed_exts,
            )
        except AppSecurityError as exc:
            raise ArchiveError(f"unsupported attachment format: {exc.detail}") from exc
        attachments.append((row, related))
    return check_plan((tags, ordered, prefs, attachments, graph))


def persist_new_workspace(conn, documents, *, prepared=None, store=None):
    """Insert within the caller's transaction. Never overwrite a destination row."""
    tags, collections, prefs, attachments, graph = rows_for_workspace(
        documents,
        allowed_extensions=store.types if store is not None else None,
    )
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
        entity_vals = {"id": row["id"], "entity_type": "collection"}
        if "created_at" in row:
            entity_vals["created_at"] = row["created_at"]
        conn.execute(WorkspaceEntity.__table__.insert().values(**entity_vals))
        conn.execute(Collection.__table__.insert().values(**row))
    for row, related in attachments:
        obj = conn.execute(select(FileObject.__table__).where(
            FileObject.id == prepared[str(row["id"])]).with_for_update()).mappings().one()
        require(obj["upload_status"] == "ready" and obj["content_hash"] == row["content_hash"]
                and obj["byte_size"] == row["size_bytes"]
                and obj["mime_type"] == row.get("mime_type", "application/octet-stream"),
                "prepared object identity mismatch")
        with verify(store.path(obj["content_hash"]), obj["content_hash"], obj["byte_size"]):
            pass
        row["file_object_id"] = obj["id"]
        entity_vals = {"id": row["id"], "entity_type": "attachment"}
        if "created_at" in row:
            entity_vals["created_at"] = row["created_at"]
        conn.execute(WorkspaceEntity.__table__.insert().values(**entity_vals))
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
            for key, value in row.items():
                if isinstance(saved[key], Decimal) and isinstance(value, float):
                    value = Decimal(str(value))
                require(saved[key] == value, "relational reconciliation failed")
    return {"tags": len(tags), "collections": len(collections), "preferences": 1, "attachments": len(attachments)}
