"""Offline import for an empty, stopped local workspace. No web entry point."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from app.cli.migration_archive import MAX_ARCHIVE_BYTES, read_verified_archive, require
from app.cli.migration_rehearsal import (
    destination_digest, empty_destination, fingerprint, lock_workspace, publish_checked,
)
from app.core.config import get_database_settings, get_security_settings
from app.database.session import create_postgres_engine
from app.domains.backup.catalog import _load_catalog_unlocked
from app.domains.backup.crypto import load_key_from_file
from app.domains.backup.destinations import destination_lock, open_validated_destination
from app.domains.backup.engine import verify_backup_set
from app.domains.backup.inventory import collect_recovery_inventory
from app.domains.migration_reconcile import reconcile
from app.domains.migration_source import rows_for_workspace
from app.domains.storage import Storage, safe_component

TARGETS = {"test": ("siriusos_test", 5436), "development": ("siriusos", 5435)}
ROOT = Path(__file__).resolve().parents[3]


def private(path):
    require(path.is_absolute() and not path.resolve().is_relative_to(ROOT), "external path required")
    for component in [*reversed(path.parents), path]:
        safe_component(component)
    if os.name != "nt":
        require(path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077, "private mode required")
        return
    # Accept only current user, LocalSystem and built-in administrators, including inherited grants.
    cmd = """
    $ErrorActionPreference='Stop'
    $env:PSModulePath=Join-Path $PSHOME 'Modules'
    $acl=Get-Acl -LiteralPath $env:SIRIUS_ACL_PATH
    $sid=[System.Security.Principal.SecurityIdentifier]
    $owner=[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $allowed=@($owner,'S-1-5-18','S-1-5-32-544')
    if($acl.GetOwner($sid).Value -ne $owner){exit 1}
    $rules=$acl.GetAccessRules($true,$true,$sid)
    if(!$rules.Count){exit 1}
    foreach($r in $rules){
      if($r.AccessControlType -eq 'Allow' -and $r.IdentityReference.Value -notin $allowed){exit 1}
    }
    """
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", cmd],
                   env={**os.environ, "SIRIUS_ACL_PATH": str(path)}, check=True, timeout=15,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def archive_hash(path):
    require(path.is_file() and path.stat().st_size <= MAX_ARCHIVE_BYTES, "archive size")
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def validate_target(conn, environment):
    name, port = TARGETS[environment]
    actual = conn.execute(text("""
        SELECT current_database(), current_user, inet_server_port(), host(inet_server_addr()),
               version_num, (SELECT oid FROM pg_database WHERE datname=current_database())
        FROM alembic_version
    """)).one()
    require(tuple(actual[:5]) == (name, "siriusos_app", port, "127.0.0.1", "0006"), "target mismatch")
    return tuple(actual)


def verify_baseline(dest, cfg, bid):
    require(re.fullmatch(r"bkp-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}", bid), "invalid backup identity")
    entries = [e for e in _load_catalog_unlocked(dest)["backups"] if e["backupId"] == bid]
    require(len(entries) == 1, "unknown backup")
    entry = entries[0]
    require(entry["pinned"] and entry["restoreVerified"] and entry["lastRestoreVerifiedAt"]
            and entry["verificationState"] == "verified", "verify and restore the pinned backup first")
    proof = verify_backup_set(dest.backups_dir / bid, key_spec=load_key_from_file(cfg.backup_key_file),
                              buffer_size=cfg.backup_copy_buffer_bytes)
    manifest = proof["manifest"]
    require(proof["ok"] and proof["encrypted"] and proof["backupId"] == bid
            and manifest["sourceDestinationId"] == dest.destination_id
            and manifest["environment"] == cfg.environment
            and manifest["backupType"] in ("pre_migration", "pre_personal_migration")
            and proof["alembicRevision"] == "0006"
            and proof["metadata"]["metadata/schema.json"]["databaseName"] == TARGETS[cfg.environment][0],
            "wrong recovery baseline")
    return proof


def plan(conn, docs, store, archive, proof):
    identity = validate_target(conn, store.cfg.environment)
    lock_workspace(conn)
    empty_destination(conn)
    inventory = collect_recovery_inventory(conn)
    require(inventory == proof["metadata"]["metadata/recovery-inventory.json"], "backup stale")
    security = inventory["securitySnapshot"]
    require(security["ownerCount"] == 1 and not security["activeSessions"]
            and not security["activeUploadReservations"] and not security["activeBootstrapTokens"],
            "exclusive maintenance required")
    require(not inventory["fileObjects"] and not store.published_bytes() and not store.usage("staging"),
            "occupied vault")
    sizes = {row["sha256"]: row["sizeBytes"] for row in docs["blobs.json"]}
    total, largest = sum(sizes.values()), max(sizes.values(), default=0)
    cfg = store.cfg
    require(largest <= min(cfg.storage_max_file_bytes, cfg.storage_staging_max_bytes)
            and total <= cfg.storage_quota_bytes
            and shutil.disk_usage(store.root).free >= total + largest + cfg.storage_free_bytes,
            "capacity exceeded")
    rows_for_workspace(docs, allowed_extensions=store.types)
    return digest(dict(policy="empty-only-v1", target=identity, vault=str(store.root.resolve()),
                       device=store.device, inventory=digest(inventory), backup=digest(proof["manifest"]),
                       source=docs["manifest.json"], archive=archive_hash(archive),
                       destination=destination_digest(conn, docs, store)))


def receipt(conn, store, snapshot, mode):
    identity = validate_target(conn, store.cfg.environment)
    owner = conn.scalar(text("SELECT id FROM owners"))
    require(owner is not None, "missing owner")
    return mode + "/" + digest([snapshot, identity, str(owner), str(store.root.resolve()), store.device])


def checked_run(conn, store, snapshot, mode):
    require(mode in {"server-review", "server"} and re.fullmatch("[a-f0-9]{64}", snapshot),
            "invalid activation identity")
    run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + snapshot)
    row = conn.execute(text("SELECT notes,source_name FROM workspace_import_logs WHERE id=:id"),
                       {"id": run_id}).one()
    if (mode == "server" or store.cfg.environment == "production") and (
            row.source_name or "").startswith(mode + "/recovered/"):
        from app.cli.recovery_authority import replacement_receipt
        expected = replacement_receipt(conn, store, snapshot).replace("server/", mode + "/", 1)
    else:
        expected = receipt(conn, store, snapshot, mode)
    require(row.notes.startswith("completed/") and row.source_name == expected,
            "authority not approved for this workspace")
    return row.notes


def startup_authority(engine, store, mode, snapshot):
    with engine.begin() as conn:
        checked_run(conn, store, snapshot, mode)


def cutover(conn, store, args, documents, proof):
    require(args.recheck and args.recheck.resolve() != args.archive.resolve(), "independent export required")
    private(args.recheck)
    fresh = read_verified_archive(args.recheck)["manifest.json"]
    require(fresh["databaseVersion"] == 2 and fresh["snapshotId"] == args.snapshot
            and fresh["sourceOrigin"] == args.origin
            and fresh["exportedAt"] > documents["manifest.json"]["exportedAt"], "stale source")
    run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + args.snapshot)
    imported_at = conn.scalar(text("SELECT imported_at FROM workspace_import_logs WHERE id=:id"), {"id": run_id})
    exported_at = datetime.fromisoformat(fresh["exportedAt"])
    require(imported_at and exported_at > imported_at and conn.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM owner_sessions
                       WHERE created_at > :imported AND revoked_at IS NOT NULL AND created_at < :exported)
    """), {"imported": imported_at, "exported": exported_at}), "fresh authenticated readback required")
    lock_workspace(conn)
    original = checked_run(conn, store, args.snapshot, "server-review")
    require(original == fingerprint(conn, store), "destination changed")
    reconcile(conn, documents, store)
    require(not conn.scalar(text("SELECT COUNT(*) FROM owner_sessions WHERE revoked_at IS NULL")),
            "end readback session before activation")
    active = receipt(conn, store, args.snapshot, "server")
    approval = digest([original, active, archive_hash(args.recheck), digest(proof["manifest"])])
    if args.action == "review":
        print("Cutover digest", approval)
        return
    require(args.action == "activate" and sys.stdin.isatty() and sys.stdout.isatty(),
            "interactive cutover required")
    require(input("After authenticated readback, type ACTIVATE and the cutover digest: ") == "ACTIVATE " + approval,
            "activation refused")
    conn.execute(text("UPDATE workspace_import_logs SET source_name=:name WHERE id=:id"),
                 {"name": active, "id": run_id})


def run(args):
    cfg = get_security_settings()
    testing = cfg.environment == "test"
    require(cfg.environment in TARGETS and args.target == cfg.environment, "environment mismatch")
    require(os.environ.get("SIRIUSOS_USE_TEST_DB") == ("1" if testing else "0"), "explicit profile required")
    db = get_database_settings()
    target = db.resolve_target(use_test_db=testing, use_app_role=True)
    require((target.database, target.port) == TARGETS[args.target] and target.host == "127.0.0.1"
            and target.user == "siriusos_app" and not db.db_echo, "invalid connection profile")
    require(cfg.storage_root and cfg.backup_root and cfg.backup_key_file, "explicit private roots required")
    for path in (args.archive, cfg.storage_root, cfg.backup_root, cfg.backup_key_file):
        private(path)
    require((cfg.storage_root / ".siriusos-v1").is_file(), "uninitialized storage")
    store = Storage(cfg)
    for path in (store.objects, store.staging):
        private(path)
    reviewed_hash = archive_hash(args.archive)
    docs = read_verified_archive(args.archive)
    require(archive_hash(args.archive) == reviewed_hash, "archive changed during verification")
    manifest = docs["manifest.json"]
    require(manifest["databaseVersion"] == 2, "frozen archive required")
    require((args.snapshot, args.origin) == (manifest["snapshotId"], manifest["sourceOrigin"]), "source mismatch")
    dest = open_validated_destination(cfg.backup_root, expected_role="primary",
                                      expected_environment=cfg.environment, cfg=cfg, min_free_bytes=0)
    engine = create_postgres_engine(db, use_app_role=True, use_test_db=testing)
    try:
        with destination_lock(dest, timeout=5, operation="migration"), engine.begin() as coordinator:
            validate_target(coordinator, args.target)
            require(coordinator.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('siriusos:migration:worker'))")),
                    "worker busy")
            proof = verify_baseline(dest, cfg, args.backup)
            if args.action in ("review", "activate"):
                cutover(coordinator, store, args, docs, proof)
                return

            def review(conn, documents, vault):
                result = plan(conn, documents, vault, args.archive, proof)
                require(archive_hash(args.archive) == reviewed_hash, "archive changed during review")
                return result
            with engine.begin() as conn:
                approval = review(conn, docs, store)
            print("Empty target. Records:", sum(manifest["recordCounts"].values()), "Files:", len(docs["blobs.json"]))
            if args.action == "preview":
                print("Review digest", approval)
                return
            require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive approval required")
            require(input("Type IMPORT and the previously reviewed digest: ") == "IMPORT " + approval,
                    "approval mismatch")
            publish_checked(
                engine, store, args.archive, args.snapshot, args.origin, approval,
                lambda c: validate_target(c, args.target), review,
                verified_hash=reviewed_hash,
                issue_receipt=lambda conn: receipt(conn, store, args.snapshot, "server-review"),
            )
            print("Reconciliation passed. Activation remains locked.")
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preview", "import", "review", "activate"))
    parser.add_argument("--recheck", type=Path)
    parser.add_argument("--target", required=True, choices=TARGETS)
    parser.add_argument("--archive", type=Path, required=True)
    for name in ("snapshot", "origin", "backup"):
        parser.add_argument("--" + name, required=True)
    try:
        run(parser.parse_args())
    except Exception:
        raise SystemExit("Migration stopped. Keep services offline and inspect the private run ledger.") from None


if __name__ == "__main__":
    main()
