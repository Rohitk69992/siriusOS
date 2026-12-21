from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DatabaseSettings
from app.database.base import Base
from app.database.session import create_postgres_engine, dispose_engine
from app.models import (
    Collection,
    CustomDatabase,
    CustomDatabaseProperty,
    CustomDatabaseRecord,
    CustomDatabaseRecordValue,
    Note,
    Owner,
    Resource,
    WorkspaceEntity,
    WorkspacePreferences,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_all_52_domain_tables_initialize_completely_empty(
    clean_test_db: None,
    migrator_engine: Engine,
) -> None:
    with migrator_engine.connect() as conn:
        for table_name in sorted(Base.metadata.tables.keys()):
            row_count = conn.execute(text(f'SELECT COUNT(*) FROM public."{table_name}"')).scalar_one()
            assert row_count == 0, f"Table {table_name} unexpectedly contained pre-seeded rows"


def test_real_postgresql_restart_persistence(
    clean_test_db: None,
    test_settings: DatabaseSettings,
    app_engine: Engine,
    migrator_engine: Engine,
    app_session_factory: sessionmaker[Session],
) -> None:
    owner_id = uuid.uuid4()
    col_id = uuid.uuid4()
    note_id = uuid.uuid4()
    res_id = uuid.uuid4()
    db_id = uuid.uuid4()

    with app_session_factory() as sess:
        sess.add(
            Owner(
                id=owner_id,
                username="persist-owner",
                display_name="Persist Owner",
                password_hash="argon2id$test-placeholder-only",
            )
        )
        sess.add(WorkspacePreferences(owner_name="Persist Owner"))
        sess.add_all(
            [
                WorkspaceEntity(id=col_id, entity_type="collection"),
                WorkspaceEntity(id=note_id, entity_type="note"),
                WorkspaceEntity(id=res_id, entity_type="resource"),
                WorkspaceEntity(id=db_id, entity_type="database"),
            ]
        )
        sess.flush()

        sess.add(Collection(id=col_id, name="Systems Engineering"))
        sess.add(
            Resource(
                id=res_id,
                title="PostgreSQL MVCC",
                url="https://www.postgresql.org/docs/current/mvcc.html",
                normalized_url="postgresql.org/docs/current/mvcc.html",
                content_type="documentation",
                source_platform="docs",
                collection_id=col_id,
            )
        )
        note = Note(
            id=note_id,
            title="Durability Note",
            content_html="<p>Write-ahead log durability verified across restart.</p>",
            plain_text="Write-ahead log durability verified across restart.",
            collection_id=col_id,
        )
        sess.add(note)
        sess.flush()
        note.title = "Durability Note Revised"

        sess.add(CustomDatabase(id=db_id, name="Reading Queue"))
        sess.flush()
        prop = CustomDatabaseProperty(
            database_id=db_id,
            property_key="p-title",
            name="Title",
            property_type="text",
        )
        rec = CustomDatabaseRecord(database_id=db_id)
        sess.add_all([prop, rec])
        sess.flush()
        sess.add(
            CustomDatabaseRecordValue(
                database_id=db_id,
                record_id=rec.id,
                property_id=prop.id,
                value_text="Designing Data-Intensive Applications",
            )
        )
        sess.commit()

    # Close existing SQLAlchemy pools cleanly before restarting PostgreSQL instance
    dispose_engine(app_engine)
    dispose_engine(migrator_engine)

    manage_script = REPO_ROOT / "infrastructure" / "manage_local_pg.ps1"
    proc = subprocess.run(
        [
            "powershell",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(manage_script),
            "-Action",
            "restart",
            "-Mode",
            "test",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"PostgreSQL restart failed: {proc.stdout}\n{proc.stderr}"

    fresh_engine = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    try:
        with Session(fresh_engine) as verify_sess:
            owner = verify_sess.get(Owner, owner_id)
            assert owner is not None
            assert owner.username == "persist-owner"

            prefs = verify_sess.scalar(select(WorkspacePreferences))
            assert prefs is not None and prefs.owner_name == "Persist Owner"

            persisted_note = verify_sess.get(Note, note_id)
            assert persisted_note is not None
            assert persisted_note.title == "Durability Note Revised"
            assert persisted_note.version == 2

            fts_hits = verify_sess.scalar(
                select(func.count())
                .select_from(Note)
                .where(text("search_vector @@ plainto_tsquery('english', 'durability')"))
            )
            assert fts_hits == 1

            cell_val = verify_sess.scalar(select(CustomDatabaseRecordValue.value_text))
            assert cell_val == "Designing Data-Intensive Applications"
    finally:
        dispose_engine(fresh_engine)
