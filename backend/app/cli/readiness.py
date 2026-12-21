"""Explicit local metadata inventory. Never initializes storage or refreshes the catalog."""
import argparse
import json
import os
import re
import shutil
from subprocess import SubprocessError

from sqlalchemy import text

from app.cli.migration_archive import require
from app.cli.personal_migration import TARGETS, private
from app.core.config import get_database_settings, get_security_settings
from app.database.session import create_postgres_engine
from app.domains.backup.catalog import CATALOG_FORMAT_VERSION, _read_json_safe, catalog_file_path
from app.domains.backup.crypto import load_key_from_file
from app.domains.backup.exceptions import BackupError
from app.domains.storage import Unavailable
from app.domains.backup.destinations import open_validated_destination


def assess(profile, cfg, db):
    testing = profile == "test"
    require(profile in TARGETS and cfg.environment == profile and not db.db_echo, "profile mismatch")
    require(os.getenv("SIRIUSOS_USE_TEST_DB") == ("1" if testing else "0"), "select profile explicitly")
    target = db.resolve_target(use_test_db=testing, use_app_role=True)
    require(target.host == "127.0.0.1" and target.user == "siriusos_app"
            and (target.database, target.port) == TARGETS[profile], "invalid target")
    engine = create_postgres_engine(db, use_test_db=testing, use_app_role=True)
    try:
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            identity = conn.execute(text("""SELECT current_database(), inet_server_port(), current_user,
                                          host(inet_server_addr())""")).one()
            require(tuple(identity) == (*TARGETS[profile], "siriusos_app", "127.0.0.1"), "identity mismatch")
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            require(re.fullmatch("[0-9]{4}", revision), "unsupported revision")
            result = dict(profile=profile, database=target.database, port=target.port, revision=revision,
                          ownerPresent=conn.scalar(text("SELECT EXISTS(SELECT 1 FROM owners)")),
                          fileLimit=cfg.storage_max_file_bytes, quota=cfg.storage_quota_bytes)
    finally:
        engine.dispose()
    for name, path in (("vault", cfg.storage_root), ("backup", cfg.backup_root), ("key", cfg.backup_key_file)):
        result[name] = "unconfigured" if not path else "unverified"
        if not path:
            continue
        try:
            private(path)
            if name == "key":
                load_key_from_file(path)
            elif name == "vault":
                private(path / ".siriusos-v1")
                marker = path / ".siriusos-v1"
                require(marker.is_file() and marker.stat().st_size <= 32
                        and marker.read_text(encoding="ascii") == profile, "vault marker mismatch")
                result["vaultFreeBytes"] = shutil.disk_usage(path).free
            else:
                dest = open_validated_destination(path, expected_role="primary", expected_environment=profile,
                                                  cfg=cfg, read_only=True)
                result["backupFreeBytes"] = dest.free_bytes
                catalog = _read_json_safe(catalog_file_path(dest))
                if catalog and catalog.get("formatVersion") == CATALOG_FORMAT_VERSION:
                    result["catalogPinnedRestoreVerified"] = sum(
                        entry.get("pinned") is True and entry.get("restoreVerified") is True
                        and entry.get("verificationState") == "verified" for entry in catalog["backups"])
            result[name] = "readable"
        except (OSError, ValueError, BackupError, Unavailable, SubprocessError):
            # Private exception messages may contain local paths.
            result[name] = "unverified"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=TARGETS)
    args = parser.parse_args()
    try:
        print(json.dumps(assess(args.target, get_security_settings(), get_database_settings())))
    except Exception:
        parser.exit(1, "Read-only inventory unavailable. Check the explicit profile and database identity.\n")


if __name__ == "__main__":
    main()
