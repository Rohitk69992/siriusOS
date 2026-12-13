"""Read-only destination identity checks against the isolated test target."""
import argparse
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


def destination_inventory(path: Path):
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
        rows_for_workspace(docs)
        counts["mappingBlocked"] = False
    except (ValueError, KeyError, TypeError, AttributeError):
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
