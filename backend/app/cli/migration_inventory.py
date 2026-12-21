"""Read-only destination identity checks against the isolated test target."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # registers the domain tables
from app.cli.migration_archive import read_verified_archive
from app.core.config import get_database_settings
from app.database.base import Base
from app.database.session import create_postgres_engine

TABLES = {
    "inbox": "inbox_items", "collections": "collections", "tags": "tags", "resources": "resources",
    "notes": "notes", "attachments": "attachments", "tasks": "tasks", "projects": "projects",
    "goals": "goals", "calendarEvents": "calendar_events", "focusSessions": "focus_sessions",
    "learningTracks": "learning_tracks", "learningSessions": "learning_sessions",
    "activities": "activity_records", "databases": "custom_databases", "savedViews": "saved_custom_views",
}


def destination_inventory(path: Path, store=None):
    docs = read_verified_archive(path)
    settings = get_database_settings()
    target = settings.resolve_target(use_app_role=True, use_test_db=True)
    if (target.host, target.port, target.database, target.user) != (
        "127.0.0.1", 5436, "siriusos_test", "siriusos_app"
    ):
        raise ValueError("unexpected test database")
    engine = create_postgres_engine(settings, use_app_role=True, use_test_db=True)
    counts = {"sourceRecords": 0, "existingIds": 0, "nonUuidIds": 0, "registryCollisions": 0}
    from app.domains.migration_source import rows_for_workspace
    try:
        plan = rows_for_workspace(docs, allowed_extensions=store.types if store is not None else None)
        counts["mappingBlocked"] = False
    except (ValueError, KeyError, TypeError, AttributeError):
        plan = None
        counts["mappingBlocked"] = True
    try:
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            if conn.execute(text("SELECT current_database(), current_user, version_num FROM alembic_version")).one() != (
                "siriusos_test", "siriusos_app", "0006"
            ):
                raise ValueError("incompatible database")
            unique = {file["sha256"]: file["sizeBytes"] for file in docs["blobs.json"]}
            counts["logicalBytes"] = sum(file["sizeBytes"] for file in docs["blobs.json"])
            counts["uniqueBytes"] = sum(unique.values())
            files = Base.metadata.tables["file_objects"]
            existing_hashes = set(conn.scalars(select(files.c.content_hash).where(
                files.c.content_hash.in_(list(unique)))))
            counts["additionalBytes"] = sum(size for sha, size in unique.items() if sha not in existing_hashes)
            counts["occupied"] = any(conn.scalar(select(1).select_from(Base.metadata.tables[name]).limit(1))
                                     for name in [*TABLES.values(), "workspace_preferences", "workspace_entities"])
            from app.domains.storage import canonical_storage_key, verify, Unavailable
            from uuid import NAMESPACE_URL, uuid5
            ledger = Base.metadata.tables["workspace_import_logs"]
            run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + docs["manifest.json"]["snapshotId"])
            status = conn.scalar(select(ledger.c.notes).where(ledger.c.id == run_id))
            counts["runState"] = "completed" if status and status.startswith("completed/") else (
                status if status in ("preparing", "rolled-back") else "new")
            counts["inconsistentObjects"] = 0
            counts["matchingObjects"] = 0
            mime = {entry["sha256"]: entry["mimeType"] for entry in docs["blobs.json"]}
            for obj in conn.execute(select(files).where(files.c.content_hash.in_(list(unique)))):
                # A durable pending publication may still need its link or promotion on retry.
                if (obj.upload_status == "pending" and counts["runState"] == "preparing"
                        and obj.byte_size == unique[obj.content_hash] and obj.mime_type == mime[obj.content_hash]
                        and obj.storage_key == canonical_storage_key(obj.content_hash)):
                    if store and store.path(obj.content_hash).exists():
                        try:
                            with verify(store.path(obj.content_hash), obj.content_hash, obj.byte_size):
                                pass
                        except (OSError, Unavailable):
                            counts["inconsistentObjects"] += 1
                    else:
                        counts["additionalBytes"] += obj.byte_size
                    continue
                valid = (obj.byte_size == unique[obj.content_hash] and obj.mime_type == mime[obj.content_hash]
                         and obj.storage_key == canonical_storage_key(obj.content_hash)
                         and obj.upload_status == "ready")
                if store and valid:
                    try:
                        with verify(store.path(obj.content_hash), obj.content_hash, obj.byte_size):
                            pass
                    except (OSError, Unavailable):
                        valid = False
                counts["matchingObjects" if valid else "inconsistentObjects"] += 1
            if store:
                import shutil
                counts["capacityBlocked"] = (
                    store.published_bytes() + counts["additionalBytes"] > store.cfg.storage_quota_bytes
                    or store.usage("staging") + max(unique.values(), default=0) > store.cfg.storage_staging_max_bytes
                    or shutil.disk_usage(store.root).free < store.cfg.storage_free_bytes + counts["additionalBytes"] + max(unique.values(), default=0)
                    or max(unique.values(), default=0) > store.cfg.storage_max_file_bytes)
            counts["identicalRows"] = counts["differentRows"] = 0
            counts["preferenceConflict"] = False
            counts["urlConflicts"] = counts["definitionConflicts"] = 0
            if plan:
                tags, collections, prefs, attachments, graph = plan
                mapped = dict(graph[0])
                mapped.update(tags=tags, collections=collections, attachments=[x for x, _ in attachments])
                for name, expected in mapped.items():
                    table = Base.metadata.tables[name]
                    incoming = {r["id"]: r for r in expected if "id" in r}
                    if not incoming:
                        continue
                    for saved in conn.execute(select(table).where(table.c.id.in_(list(incoming)))).mappings():
                        matches = all(
                            saved[k] == (Decimal(str(v)) if isinstance(saved[k], Decimal) and isinstance(v, float) else v)
                            for k, v in incoming[saved["id"]].items()
                        )
                        counts["identicalRows" if matches else "differentRows"] += 1
                saved = conn.execute(select(Base.metadata.tables["workspace_preferences"])).mappings().first()
                counts["preferenceConflict"] = bool(saved and any(saved[k] != v for k, v in prefs.items()))
                for name, field, counter in (("resources", "normalized_url", "urlConflicts"),
                                              ("custom_databases", "name", "definitionConflicts")):
                    table = Base.metadata.tables[name]
                    incoming = {r[field] for r in mapped.get(name, [])}
                    counts[counter] = len(conn.scalars(select(table.c.id).where(table.c[field].in_(incoming))).all())
            registry = Base.metadata.tables["workspace_entities"]
            for collection, table_name in TABLES.items():
                table = Base.metadata.tables[table_name]
                ids = []
                rows = docs["workspace.json"][collection]
                counts["sourceRecords"] += len(rows)
                for row in rows:
                    try:
                        ids.append(UUID(row["id"]))
                    except ValueError:
                        counts["nonUuidIds"] += 1
                for start in range(0, len(ids), 500):
                    batch = ids[start:start + 500]
                    existing = set(conn.scalars(select(table.c.id).where(table.c.id.in_(batch))))
                    counts["existingIds"] += len(existing)
                    registered = set(conn.scalars(select(registry.c.id).where(registry.c.id.in_(batch))))
                    counts["registryCollisions"] += len(registered - existing)
        return counts
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(destination_inventory(args.archive)))
    except (ValueError, TypeError, OSError, KeyError, SQLAlchemyError):
        parser.exit(1, "Destination inspection failed. No destination writes occurred.\n")
