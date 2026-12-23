"""Only mounted into the disposable, unpublished fixture runner."""
import asyncio
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text
from app.cli.migration_rehearsal import fingerprint
from app.core.config import DatabaseSettings, AppSecuritySettings
from app.database.session import create_postgres_engine
from app.domains.storage import Storage
from tests.test_backup_engine_and_recovery import seed_rich_synthetic_workspace

assert os.environ["SIRIUSOS_ENVIRONMENT"] == "development"
assert Path("/run/synthetic").is_file()
os.umask(0o077)
db = DatabaseSettings(db_app_password=Path("/run/keys/app").read_text().strip())
target = db.resolve_target(use_app_role=True)
assert (target.host, target.port, target.database) == ("db", 5432, "celestial_recovery")
engine = create_postgres_engine(db, use_app_role=True)
store = Storage(AppSecuritySettings())
with engine.begin() as c:
    assert not c.scalar(text("SELECT count(*) FROM owners"))
asyncio.run(seed_rich_synthetic_workspace(engine, db, store.root, Path("/run/synthetic").read_text().strip(),
                                         environment="development"))
snapshot = os.environ["SIRIUSOS_APPROVED_SNAPSHOT"]
with engine.begin() as c:
    c.execute(text("UPDATE owner_sessions SET revoked_at=now() WHERE revoked_at IS NULL"))
    c.execute(text("""INSERT INTO workspace_import_logs
        (id, source_format, source_name, imported_count, skipped_count, notes)
        VALUES (:id, 'zip_backup', :receipt, 10, 0, :notes)"""),
        dict(id=uuid5(NAMESPACE_URL, "siriusos:migration:" + snapshot),
             receipt="server/" + snapshot, notes=fingerprint(c, store)))
