"""Crash a disposable worker at a named real import boundary. No production fault switches."""
import os
from pathlib import Path
import sys

from app.cli.migration_archive import read_verified_archive
from app.cli.migration_rehearsal import approval_digest, check_target, execute, rollback_isolated_run
from app.core.config import AppSecuritySettings
from app.database.session import create_postgres_engine
from app.domains.storage import Storage


def main():
    archive, vault, stage = sys.argv[1:]
    engine = create_postgres_engine(use_app_role=True, use_test_db=True)
    docs = read_verified_archive(Path(archive))
    manifest = docs["manifest.json"]
    store = Storage(AppSecuritySettings(environment="test", storage_root=Path(vault)))
    with engine.begin() as conn:
        check_target(conn)
        approval = approval_digest(conn, docs, store)
    targets = {
        "before": ("prepare_objects", "call"),
        "ingest": ("finish", "call"),
        "published": ("_complete_metadata", "call"),
        "structured": ("write_graph", "call"),
        "relationship": ("write_graph", "line"),
        "reconcile": ("differences", "return"),
        "committed": ("_execute", "return"),
        "rollback": ("empty_destination", "call"),
    }

    def stop(frame, event, arg):
        if (frame.f_code.co_name, event) == targets[stage] and frame.f_globals.get("__name__", "").startswith("app."):
            if stage == "relationship":
                scope = frame.f_locals
                if getattr(scope.get("table"), "name", None) != "entity_relations" or not scope.get("inserted"):
                    return stop
            os._exit(73)
        return stop

    sys.settrace(stop)
    if stage == "rollback":
        rollback_isolated_run(engine, store, manifest["snapshotId"])
    else:
        execute(engine, store, Path(archive), manifest["snapshotId"], manifest["sourceOrigin"], approval=approval)
    raise RuntimeError("Requested interruption boundary was not reached")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        import traceback
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print(type(error).__name__, frame.name, frame.lineno)
        raise SystemExit(1) from None
