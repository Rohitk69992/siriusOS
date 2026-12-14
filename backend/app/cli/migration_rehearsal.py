"""Transactional rehearsal for an isolated, unoccupied workspace on the test cluster."""
import argparse
import hashlib
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL
from zipfile import ZipFile

from sqlalchemy import select, text

from app.cli.migration_archive import read_verified_archive, require
from app.cli.migration_inventory import TABLES, destination_inventory
from app.core.config import AppSecuritySettings, get_database_settings
from app.database.base import Base
from app.database.session import create_postgres_engine, create_session_factory
from app.domains.migration_files import prepare_objects
from app.domains.migration_source import persist_new_workspace, rows_for_workspace
from app.domains.storage import Storage, verify, LOCK
from app.domains.shared import acquire_domain_lock
from app.domains.migration_reconcile import reconcile
from app.models.workspace import WorkspaceImportLog

# Restrict rollback to this explicit list. New schema tables require a separate review.
WORKSPACE = sorted(set(TABLES.values()) | set("""
workspace_entities workspace_preferences pinned_items review_reflections entity_relations
custom_database_properties custom_database_views custom_database_records custom_database_record_values
project_milestones project_logs project_experiments task_subtasks task_dependencies task_tags
resource_tags learning_track_prerequisites learning_modules learning_topics learning_activities
learning_practice_questions learning_revision_attempts attachment_tags note_revisions note_links
note_tags goal_milestones goal_projects goal_learning_tracks
""".split()))


def lock_workspace(conn):
    acquire_domain_lock(conn, LOCK)
    conn.execute(text("LOCK TABLE " + ", ".join(WORKSPACE) + " IN SHARE ROW EXCLUSIVE MODE NOWAIT"))


def fingerprint(conn, store):
    """Hash all destination columns and verify every referenced file using bounded reads."""
    digest = hashlib.sha256()
    conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    for name in WORKSPACE:
        table = Base.metadata.tables[name]
        keys = ", ".join(c.name for c in table.primary_key)
        digest.update(name.encode() + b"\0")
        query = text(f"SELECT to_jsonb(t)::text FROM {name} t ORDER BY {keys}")
        with conn.execution_options(stream_results=True).execute(query) as result:
            for row in result:
                digest.update(row[0].encode() + b"\n")
        conn.execution_options(stream_results=False)
    objects = conn.execute(text("""
        SELECT DISTINCT f.content_hash, f.byte_size, f.upload_status, f.storage_key
        FROM file_objects f JOIN attachments a ON a.file_object_id=f.id ORDER BY f.content_hash
    """))
    from app.domains.storage import canonical_storage_key
    for sha, size, status, key in objects:
        require(status == "ready" and key == canonical_storage_key(sha), "unhealthy stored object")
        with verify(store.path(sha), sha, size):
            pass
        digest.update(sha.encode())
    return "completed/" + digest.hexdigest()


def check_completed(conn, store, state):
    lock_workspace(conn)
    require(state == fingerprint(conn, store), "destination changed since import")


@contextmanager
def exclusive_run(engine):
    # A separate transaction spans preparation and finalization across worker connections.
    with engine.begin() as coordinator:
        check_target(coordinator)
        require(coordinator.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('siriusos:migration:worker'))")),
                "migration worker already active")
        yield


def approval_digest(conn, documents, store):
    check_target(conn)
    return destination_digest(conn, documents, store)


def destination_digest(conn, documents, store):
    manifest = documents["manifest.json"]
    digest = hashlib.sha256()
    digest.update(manifest["snapshotId"].encode())
    digest.update(manifest["sourceOrigin"].encode())
    digest.update(fingerprint(conn, store).encode())
    for row in conn.execute(text("""
        SELECT id, content_hash, byte_size, mime_type, storage_key, upload_status, integrity_status
        FROM file_objects ORDER BY id
    """)):
        digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def rollback_isolated_run(engine, store, expected_snapshot):
    with exclusive_run(engine):
        return _rollback(engine, store, expected_snapshot)


def _rollback(engine, store, expected_snapshot):
    """Deliberate rollback only for a run that held an empty destination at commit."""
    run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + expected_snapshot)
    ledger = WorkspaceImportLog.__table__
    with engine.begin() as conn:
        check_target(conn)
        acquire_domain_lock(conn, "migration")
        state = conn.scalar(select(ledger.c.notes).where(ledger.c.id == run_id).with_for_update())
        require(state and state.startswith("completed/"), "no completed run")
        require(not conn.scalar(select(ledger.c.source_name).where(ledger.c.id == run_id)),
                "operational imports cannot be rolled back by rehearsal tools")
        check_completed(conn, store, state)
        for table in reversed(Base.metadata.sorted_tables):
            if table.name in WORKSPACE:
                conn.execute(table.delete())
        empty_destination(conn)
        conn.execute(ledger.update().where(ledger.c.id == run_id).values(notes="rolled-back"))
    return "rolled back; physical files retained for review"


def check_target(conn):
    row = conn.execute(text("SELECT current_database(),current_user,inet_server_port(),version_num FROM alembic_version")).one()
    require(tuple(row) == ("siriusos_test", "siriusos_app", 5436, "0006"), "unsupported destination")


def empty_destination(conn):
    for name in WORKSPACE:
        require(conn.scalar(select(1).select_from(Base.metadata.tables[name]).limit(1)) is None, "destination occupied")


def execute(engine, store, path, expected_snapshot, expected_origin, *, approval=None):
    with exclusive_run(engine):
        return _execute(engine, store, path, expected_snapshot, expected_origin, approval)


def _execute(engine, store, path, expected_snapshot, expected_origin, approval):
    return publish_checked(engine, store, path, expected_snapshot, expected_origin, approval,
                           check_target, approval_digest)


def publish_checked(engine, store, path, expected_snapshot, expected_origin, approval,
                    validate_connection, review, *, issue_receipt=None, verified_hash=None):
    """Shared publication. Callers hold the coordinator lock and supply their own target policy."""
    documents = read_verified_archive(path)
    manifest = documents["manifest.json"]
    require(manifest["snapshotId"] == expected_snapshot and manifest["sourceOrigin"] == expected_origin,
            "stale snapshot or wrong origin")
    rows_for_workspace(documents, allowed_extensions=store.types)
    run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + expected_snapshot)
    ledger = WorkspaceImportLog.__table__
    with engine.begin() as conn:
        validate_connection(conn)
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('siriusos:migration'))"))
        state = conn.scalar(select(ledger.c.notes).where(ledger.c.id == run_id))
        if state and state.startswith("completed/"):
            check_completed(conn, store, state)
            reconcile(conn, documents, store)
            return "already imported"
        empty_destination(conn)
        require(approval and approval == review(conn, documents, store), "missing or stale approval")
        if state is None:
            conn.execute(ledger.insert().values(id=run_id, source_format="zip_backup", notes="preparing"))
        else:
            require(state == "preparing", "unexpected import state")
    with path.open("rb") as source:
        def check_source():
            if verified_hash is not None:
                source.seek(0)
                require(hashlib.file_digest(source, "sha256").hexdigest() == verified_hash,
                        "approved archive changed")

        check_source()
        with ZipFile(source) as archive:
            objects = prepare_objects(archive, documents, store, create_session_factory(engine))
        check_source()
    with engine.begin() as conn:
        validate_connection(conn)
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('siriusos:migration'))"))
        state = conn.scalar(select(ledger.c.notes).where(ledger.c.id == run_id).with_for_update())
        if state and state.startswith("completed/"):
            check_completed(conn, store, state)
            reconcile(conn, documents, store)
            return "already imported"
        require(state == "preparing", "unexpected run state")
        lock_workspace(conn)
        empty_destination(conn)
        persist_new_workspace(conn, documents, prepared=objects, store=store)
        reconcile(conn, documents, store)
        count = sum(manifest["recordCounts"].values())
        conn.execute(ledger.update().where(ledger.c.id == run_id).values(notes=fingerprint(conn, store), imported_count=count))
        # A failed receipt must roll back every workspace row and the
        # completed marker. The test rehearsal never receives authority.
        if issue_receipt is not None:
            conn.execute(ledger.update().where(ledger.c.id == run_id).values(source_name=issue_receipt(conn)))
    return "imported"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--test-vault", type=Path, required=True)
    parser.add_argument("--expected-origin", required=True)
    parser.add_argument("--expected-snapshot", required=True)
    parser.add_argument("--approval")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--rollback-isolated-run", action="store_true")
    args = parser.parse_args()
    cfg = get_database_settings()
    target = cfg.resolve_target(use_test_db=True, use_app_role=True)
    require((target.host, target.port, target.database, target.user) ==
            ("127.0.0.1", 5436, "siriusos_test", "siriusos_app"), "unexpected target")
    engine = create_postgres_engine(cfg, use_test_db=True, use_app_role=True)
    try:
        store = Storage(AppSecuritySettings(environment="test", storage_root=args.test_vault))
        if args.preview:
            documents = read_verified_archive(args.archive)
            manifest = documents["manifest.json"]
            require(manifest["sourceOrigin"] == args.expected_origin and
                    manifest["snapshotId"] == args.expected_snapshot, "wrong preview source")
            rows_for_workspace(documents, allowed_extensions=store.types)
            report = destination_inventory(args.archive, store)
            require(not report["capacityBlocked"] and not report["inconsistentObjects"], "storage conflict")
            with engine.begin() as conn:
                conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                empty_destination(conn)
                print(approval_digest(conn, documents, store))
        elif args.rollback_isolated_run:
            manifest = read_verified_archive(args.archive)["manifest.json"]
            require(manifest["sourceOrigin"] == args.expected_origin and
                    manifest["snapshotId"] == args.expected_snapshot, "wrong rollback source")
            print(rollback_isolated_run(engine, store, args.expected_snapshot))
        else:
            print(execute(engine, store, args.archive, args.expected_snapshot, args.expected_origin, approval=args.approval))
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Isolated import stopped. Inspect source and destination before retry.") from None
