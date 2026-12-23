"""Offline reassignment to a separately restored and isolated replacement."""
import argparse
import os
import re
import sys
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from app.cli.migration_archive import require
from app.cli.personal_migration import TARGETS, digest, private
from app.core.config import get_database_settings, get_security_settings
from app.database.base import Base
from app.database.session import create_postgres_engine
from app.domains.backup.catalog import _load_catalog_unlocked
from app.domains.backup.crypto import load_key_from_file
from app.domains.backup.destinations import destination_lock, open_validated_destination
from app.domains.backup.engine import verify_backup_set
from app.domains.backup.inventory import collect_recovery_inventory, reconcile_restored_database
from app.domains.shared import acquire_domain_lock
from app.domains.storage import LOCK, Storage, verify


def isolated(name, port):
    return bool(re.fullmatch(r"[a-z][a-z0-9_]{0,46}_recovery", name)) and 10000 <= port <= 65535


def replacement_receipt(conn, store, snapshot):
    identity = conn.execute(text("""
        SELECT current_database(), inet_server_port(), current_user, host(inet_server_addr()),
               (SELECT oid FROM pg_database WHERE datname=current_database()), version_num,
               (SELECT id::text FROM owners) FROM alembic_version
    """)).one()
    if store.cfg.environment == "production":
        # Container addresses and Linux device numbers can change across restarts.
        require(tuple(identity[:3]) == ("celestial_recovery", 5432, "siriusos_app")
                and identity[5] == "0006" and identity[6], "invalid production identity")
        cluster = conn.scalar(text("SELECT system_identifier FROM pg_control_system()"))
        marker = store.root / ".recovery-id"
        private(marker)
        vault = marker.read_text(encoding="ascii")
        require(re.fullmatch("[0-9a-f]{64}", vault), "invalid vault identity")
        return "server/recovered/" + digest([snapshot, cluster, identity[4:], vault, str(store.root)])
    require(isolated(*identity[:2]) and tuple(identity[2:4]) == ("siriusos_app", "127.0.0.1")
            and identity[5] == "0006" and identity[6], "invalid replacement identity")
    return "server/recovered/" + digest([snapshot, tuple(identity), store.cfg.environment,
                                          str(store.root.resolve()), store.device])


def inspect_restoration(conn, store, proof, snapshot, approve):
    acquire_domain_lock(conn, LOCK)
    tables = sorted(Base.metadata.tables)
    conn.execute(text("LOCK TABLE " + ", ".join(tables) + " IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
    meta = proof["metadata"]
    expected = meta["metadata/recovery-inventory.json"]
    require(expected["securitySnapshot"]["ownerCount"] == 1, "owner required")
    reconcile_restored_database(conn, expected_schema=meta["metadata/schema.json"],
                                expected_inventory=expected, allow_normalized_auth_delta=True)
    require(conn.scalar(text("""SELECT EXISTS(SELECT 1 FROM security_events WHERE
            event_type='disaster_recovery_session_revocation' AND details->>'backup_id'=:id
            AND owner_id=(SELECT id FROM owners))"""), {"id": proof["backupId"]}), "missing recovery audit")
    run = uuid5(NAMESPACE_URL, "siriusos:migration:" + snapshot)
    prior = conn.execute(text("""SELECT id, source_name, notes FROM workspace_import_logs
                                 WHERE source_name LIKE 'server/%' OR source_name LIKE 'server-review/%'""")).one()
    require(prior.id == run and prior.notes.startswith("completed/") and
            re.fullmatch("server/(recovered/)?[0-9a-f]{64}", prior.source_name), "no active predecessor")
    replacement = replacement_receipt(conn, store, snapshot)
    if store.cfg.environment == "production":
        replacement = replacement.replace("server/", "server-review/", 1)
    require(prior.source_name != replacement, "not a replacement")
    total = 0
    for row in expected["fileObjects"]:
        sha, size = row["contentHash"], row["byteSize"]
        with verify(store.path(sha), sha, size):
            total += size
    require(store.published_bytes() == total and not store.usage("staging"), "unclean replacement vault")
    review = digest([proof["manifest"], prior.source_name, replacement, collect_recovery_inventory(conn)])
    if not approve:
        return review
    require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive approval required")
    require(input("Only after fencing prior writers and accepting all recovery point losses, type FENCED REASSIGN and the reviewed digest: ")
            == "FENCED REASSIGN " + review, "reassignment refused")
    conn.execute(text("""UPDATE workspace_import_logs SET source_name=:receipt,
                      notes=notes || :audit WHERE id=:id"""),
                 {"id": run, "receipt": replacement, "audit": "\nreassigned/" + proof["backupId"] + "/" + review})
    return review


def activate(conn, store, args):
    from app.cli.personal_migration import checked_run
    require(args.target == "production" and sys.stdin.isatty() and sys.stdout.isatty(), "interactive only")
    acquire_domain_lock(conn, LOCK)
    conn.execute(text("LOCK TABLE workspace_import_logs, owner_sessions IN EXCLUSIVE MODE NOWAIT"))
    notes = checked_run(conn, store, args.snapshot, "server-review")
    require(notes.splitlines()[-1].startswith("reassigned/" + args.backup + "/"), "incorrect recovery set")
    require(conn.scalar(text("SELECT EXISTS(SELECT 1 FROM owner_sessions WHERE revoked_at IS NULL)")), "readback required")
    require(input("Confirm HTTPS readback and prior writer fencing. Type ACTIVATE and backup ID: ")
            == "ACTIVATE " + args.backup, "activation refused")
    receipt = replacement_receipt(conn, store, args.snapshot)
    conn.execute(text("UPDATE owner_sessions SET revoked_at=now() WHERE revoked_at IS NULL"))
    conn.execute(text("UPDATE workspace_import_logs SET source_name=:name, notes=notes || :audit WHERE id=:id"),
                 dict(name=receipt, audit="\nactivated/" + args.backup,
                      id=uuid5(NAMESPACE_URL, "siriusos:migration:" + args.snapshot)))


def run(args, cfg, db):
    testing = args.target == "test"
    require(cfg.environment == args.target and args.target in (*TARGETS, "production") and not db.db_echo and
            os.getenv("SIRIUSOS_USE_TEST_DB") == ("1" if testing else "0"), "profile mismatch")
    target = db.resolve_target(use_test_db=testing, use_app_role=True)
    production = args.target == "production"
    require(((target.host, target.port, target.database) == ("db", 5432, "celestial_recovery")
             if production else target.host == "127.0.0.1" and isolated(target.database, target.port))
            and target.user == "siriusos_app", "replacement target required")
    require(re.fullmatch("[0-9a-f]{64}", args.snapshot) and
            re.fullmatch(r"bkp-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}", args.backup), "invalid identity")
    for path in (cfg.storage_root, cfg.backup_root, cfg.backup_key_file, cfg.storage_root / ".siriusos-v1"):
        private(path)
    store = Storage(cfg)
    source = args.source if production else args.target
    require(source in {"production", "development"} or not production, "invalid source profile")
    dest = open_validated_destination(cfg.backup_root, expected_role="primary",
                                      expected_environment=source, cfg=cfg)
    with destination_lock(dest, timeout=5, operation="reassignment"):
        entry, = [e for e in _load_catalog_unlocked(dest)["backups"] if e["backupId"] == args.backup]
        require(entry["pinned"] and entry["restoreVerified"] and entry["verificationState"] == "verified",
                "pinned restore verification required")
        proof = verify_backup_set(dest.backups_dir / args.backup, key_spec=load_key_from_file(cfg.backup_key_file),
                                  buffer_size=cfg.backup_copy_buffer_bytes)
        require(proof["ok"] and proof["encrypted"] and proof["backupId"] == args.backup
                and proof["manifest"]["sourceDestinationId"] == dest.destination_id
                and proof["manifest"]["environment"] == source, "incorrect recovery point")
        engine = create_postgres_engine(db, use_test_db=testing, use_app_role=True)
        try:
            with engine.begin() as conn:
                require(conn.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('siriusos:migration:worker'))")),
                        "busy")
                if args.action == "activate":
                    return activate(conn, store, args)
                return inspect_restoration(conn, store, proof, args.snapshot, args.action == "reassign")
        finally:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "reassign", "activate"))
    parser.add_argument("--target", required=True, choices=(*TARGETS, "production"))
    parser.add_argument("--source", choices=("development", "production"), default="production")
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--backup", required=True)
    args = parser.parse_args()
    try:
        review = run(args, get_security_settings(), get_database_settings())
        print("Review digest", review) if args.action == "review" else print("Replacement assigned.")
    except Exception:
        parser.exit(1, "Reassignment stopped. Keep both environments offline and inspect recovery evidence.\n")


if __name__ == "__main__":
    main()
