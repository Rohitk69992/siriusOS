"""Standalone PostgreSQL upgrade and Phase 2.5 migration rehearsal in a new loopback cluster."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from uuid import UUID, uuid4
from zipfile import ZipFile

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import psycopg
from psycopg import sql

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _BACKEND_DIR.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.cli.migration_archive import ArchiveError, DOMAINS, read_verified_archive
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
from app.domains.migration_files import prepare_objects
from app.domains.migration_reconcile import differences, reconcile
from app.domains.migration_source import persist_new_workspace
from app.domains.storage import Storage
from app.main import create_app


def _build_dev_equiv_fixture() -> tuple[dict, str, str, str, str]:
    times = {"createdAt": "2019-06-01T08:00:00Z", "updatedAt": "2020-01-01T00:00:00Z"}
    note_id, project_id, task_id, db_id, rec1_id, rec2_id, tag_id, col_id, res_id, track_id, mod_id, topic_id, goal_id = [
        str(uuid4()) for _ in range(13)
    ]
    math_html = (
        '<p>Formula <span data-type="inline-math" '
        'data-latex="a &lt; b &amp; b &gt; c &amp;&amp; f\'(x) = &quot;ok&quot;"></span></p>'
        '<div data-type="block-math" '
        'data-latex="\\nabla_{\\theta} \\mathcal{L}(\\theta) = \\sum_{i&lt;n} x_i"></div>'
    )
    workspace = {name: [] for name in DOMAINS}
    workspace.update(
        schemaVersion=2,
        tags=[dict(times, id=tag_id, name="dev-equiv")],
        collections=[dict(times, id=col_id, name="DevEquiv", description="", icon="Folder", favorite=False, parentId=None, sortOrder=0)],
        projects=[dict(times, id=project_id, name="DevEquiv Project", category="software", status="active", progressMode="tasks", milestones=[], logs=[], experiments=[])],
        notes=[
            dict(
                times,
                id=note_id,
                title="Tiptap Math & Relations",
                contentHtml=math_html,
                plainText="Formula",
                linkedProjectIds=[project_id],
                tagIds=[tag_id],
                revisions=[dict(id=str(uuid4()), timestamp=times["createdAt"], summary="initial", title="Draft", contentHtml="<p>Draft</p>")],
            )
        ],
        tasks=[
            dict(
                times,
                id=task_id,
                title="Verify Dev Equiv",
                status="todo",
                priority="high",
                projectId=project_id,
                noteIds=[note_id],
                subtasks=[dict(id=str(uuid4()), title="substep", completed=True)],
            )
        ],
        resources=[
            dict(
                times,
                id=res_id,
                title="Design Doc",
                url="https://example.org/spec",
                normalizedUrl="https://example.org/spec",
                contentType="article",
                sourcePlatform="web",
                status="unread",
                priority="medium",
                relatedTopicIds=[topic_id],
            )
        ],
        inbox=[dict(times, id=str(uuid4()), kind="text", title="Inbox Clip", content="Clip body", status="processed", convertedTo={"type": "note", "id": note_id})],
        learningTracks=[
            dict(
                times,
                id=track_id,
                name="DevEquiv Study",
                modules=[
                    dict(
                        id=mod_id,
                        title="Core Module",
                        sortOrder=0,
                        topics=[
                            dict(
                                id=topic_id,
                                title="Topic One",
                                trackId=track_id,
                                moduleId=mod_id,
                                competencyLevel=2,
                                resourceIds=[res_id],
                                practiceQuestions=[dict(id=str(uuid4()), prompt="Why?", answer="Because", difficulty="easy")],
                                revisionHistory=[dict(id=str(uuid4()), timestamp=times["createdAt"], confidence=3, notes="First pass", nextDate="2019-06-05")],
                            )
                        ],
                    )
                ],
            )
        ],
        learningSessions=[dict(times, id=str(uuid4()), trackId=track_id, topicId=topic_id, startTime=times["createdAt"], endTime="2019-06-01T08:15:00Z", durationMinutes=15)],
        goals=[dict(times, id=goal_id, title="Ship Safely", horizon="monthly", status="in_progress", progressMode="tasks", projectIds=[project_id], trackIds=[track_id])],
        calendarEvents=[dict(times, id=str(uuid4()), title="All Day Checkpoint", description="", date="2020-02-02", allDay=True, category="academic", linkedEntity={"type": "goal", "id": goal_id})],
        databases=[
            dict(
                times,
                id=db_id,
                name="Typed Matrix",
                icon="Table2",
                properties=[
                    {"id": "p-text", "name": "Text", "type": "text"},
                    {"id": "p-long", "name": "Long", "type": "long_text"},
                    {"id": "p-num", "name": "Num", "type": "number"},
                    {"id": "p-date", "name": "Date", "type": "date"},
                    {"id": "p-bool", "name": "Bool", "type": "checkbox"},
                    {"id": "p-sel", "name": "Select", "type": "select", "options": ["OptA"]},
                    {"id": "p-msel", "name": "Multi", "type": "multi_select", "options": ["A", "B"]},
                    {"id": "p-url", "name": "URL", "type": "url"},
                    {"id": "p-stat", "name": "Status", "type": "status", "options": ["Active"]},
                    {"id": "p-rel", "name": "Relation", "type": "relation", "relationTarget": "notes"},
                    {"id": "p-file", "name": "File", "type": "file"},
                ],
                records=[
                    dict(
                        times,
                        id=rec1_id,
                        values={
                            "p-text": "hello",
                            "p-long": "long text body",
                            "p-num": 42.5,
                            "p-date": "2020-03-01",
                            "p-bool": False,
                            "p-sel": "OptA",
                            "p-msel": ["A", "B"],
                            "p-url": "https://example.com",
                            "p-stat": "Active",
                            "p-rel": note_id,
                            "p-file": "",
                        },
                    ),
                    dict(
                        times,
                        id=rec2_id,
                        values={
                            "p-text": "",
                            "p-long": "",
                            "p-num": "",
                            "p-date": "",
                            "p-bool": True,
                            "p-sel": "",
                            "p-msel": [],
                            "p-url": "",
                            "p-stat": "",
                            "p-rel": "",
                            "p-file": "",
                        },
                    ),
                ],
                views=[{"id": "v-table", "name": "All", "type": "table"}],
            )
        ],
    )
    prefs = dict(
        ownerName="DevEquivOwner",
        theme="dark",
        density="compact",
        reducedMotion=True,
        timezone="Asia/Kolkata",
        dateFormat="DD MMM YYYY",
        defaultCollectionId=col_id,
        pinnedItemRefs=[{"type": "note", "id": note_id}],
        reviewReflections={},
        updatedAt=times["updatedAt"],
    )
    return {"workspace.json": workspace, "preferences.json": prefs}, note_id, db_id, rec1_id, rec2_id


def main():
    stage = "init"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        data = root / "database"
        password = secrets.token_hex(32)
        pwfile = root / "bootstrap"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run(
            [shutil.which("initdb"), "-D", data, "-U", "fixture_admin", "-A", "scram-sha-256", "--pwfile", pwfile, "--encoding=UTF8"],
            capture_output=True,
            check=True,
        )
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen(
            [shutil.which("postgres"), "-D", data, "-h", "127.0.0.1", "-p", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        def connect(user, database="postgres"):
            return psycopg.connect(
                host="127.0.0.1",
                port=port,
                dbname=database,
                user=user,
                password=password,
                connect_timeout=3,
            )

        def alembic_cmd(cmd_args, *, database="postgres", expect=True):
            env = dict(
                os.environ,
                SIRIUSOS_USE_TEST_DB="1",
                SIRIUSOS_TEST_DB_PORT=str(port),
                SIRIUSOS_TEST_DB_NAME=database,
                SIRIUSOS_TEST_DB_HOST="127.0.0.1",
                SIRIUSOS_TEST_DB_MIGRATION_USER="siriusos_migrator",
                SIRIUSOS_TEST_DB_MIGRATION_PASSWORD=password,
                SIRIUSOS_TEST_DB_APP_USER="siriusos_app",
                SIRIUSOS_TEST_DB_APP_PASSWORD=password,
            )
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "-x", "target=test", *cmd_args],
                env=env,
                capture_output=True,
                timeout=90,
            )
            assert (result.returncode == 0) == expect, f"Unexpected alembic outcome ({database}: {' '.join(cmd_args)})"

        def migrate(revision, *, database="postgres", expect=True):
            alembic_cmd(["upgrade", revision], database=database, expect=expect)

        try:
            stage = "bootstrap_cluster"
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Temporary PostgreSQL startup failed")
                try:
                    with connect("fixture_admin") as db:
                        for role in ("siriusos_migrator", "siriusos_app"):
                            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
                        db.execute("ALTER SCHEMA public OWNER TO siriusos_migrator")
                        db.execute("ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO siriusos_app")
                    break
                except psycopg.OperationalError:
                    time.sleep(0.1)

            stage = "populated_0001_to_0004"
            migrate("0001")
            hasher = PasswordHasher()
            encoded = hasher.hash(password)
            with connect("siriusos_app") as db:
                owner = db.execute("INSERT INTO owners(username,password_hash) VALUES ('synthetic',%s) RETURNING id", (encoded,)).fetchone()[0]
                session = db.execute(
                    "INSERT INTO owner_sessions(owner_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day') RETURNING id",
                    (owner, secrets.token_hex(32)),
                ).fetchone()[0]
            migrate("0002")
            migrate("0003")
            migrate("0004")
            with connect("siriusos_app") as db:
                assert db.execute("SELECT length(csrf_nonce) >= 32 FROM owner_sessions WHERE id=%s", (session,)).fetchone()[0]
                entity = db.execute("INSERT INTO workspace_entities(entity_type) VALUES ('attachment') RETURNING id").fetchone()[0]
                digest = secrets.token_hex(32)
                obj = db.execute(
                    "INSERT INTO file_objects(content_hash,byte_size,storage_key) VALUES (%s,100,%s) RETURNING id",
                    (digest, "synthetic/" + digest),
                ).fetchone()[0]
                db.execute(
                    "INSERT INTO attachments(id,file_object_id,name,original_name,size_bytes,file_kind,content_hash) VALUES (%s,%s,'fixture','fixture.txt',100,'text',%s)",
                    (entity, obj, digest),
                )

            stage = "dump_restore_0004_populated"
            archive = root / "pre-upgrade.dump"
            subprocess.run(
                [shutil.which("pg_dump"), "-h", "127.0.0.1", "-p", str(port), "-U", "siriusos_migrator", "-d", "postgres", "-Fc", "-f", str(archive)],
                env=dict(os.environ, PGPASSWORD=password),
                capture_output=True,
                check=True,
                timeout=90,
            )
            catalog = subprocess.run([shutil.which("pg_restore"), "--list", str(archive)], capture_output=True, check=True, timeout=60)
            assert b"TABLE DATA public attachments" in catalog.stdout
            with connect("fixture_admin") as db:
                db.autocommit = True
                db.execute("CREATE DATABASE isolated_restore OWNER siriusos_migrator")
            subprocess.run(
                [shutil.which("pg_restore"), "--exit-on-error", "--single-transaction", "-h", "127.0.0.1", "-p", str(port), "-U", "fixture_admin", "-d", "isolated_restore", str(archive)],
                env=dict(os.environ, PGPASSWORD=password),
                capture_output=True,
                check=True,
                timeout=90,
            )
            with connect("siriusos_app", "isolated_restore") as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0004"
                assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s", (owner,)).fetchone()[0], password)
                assert db.execute("SELECT owner_id FROM owner_sessions WHERE id=%s", (session,)).fetchone()[0] == owner
                assert db.execute("SELECT file_object_id FROM attachments WHERE id=%s", (entity,)).fetchone()[0] == obj
            print("PASS isolated PostgreSQL dump restoration and owner/session/attachment verification")

            stage = "rollback_and_0006"
            migrate("0005")
            with connect("siriusos_migrator") as db:
                db.execute("CREATE TABLE storage_upload_reservations (fixture integer)")
            migrate("0006", expect=False)
            with connect("siriusos_migrator") as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0005"
                db.execute("DROP TABLE storage_upload_reservations")
            migrate("0006")
            with connect("siriusos_app") as db:
                assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s", (owner,)).fetchone()[0], password)
                assert db.execute("SELECT owner_id FROM owner_sessions WHERE id=%s", (session,)).fetchone()[0] == owner
                assert db.execute("SELECT file_object_id FROM attachments WHERE id=%s", (entity,)).fetchone()[0] == obj
                assert not db.execute("SELECT has_schema_privilege(current_user,'public','CREATE')").fetchone()[0]
            print("PASS 0001 through 0006, populated 0001 and 0004, rollback and retry, owner/session/file relationships")

            # Development-equivalent 0004 -> 0006 + Chromium Phase 2.5 migration rehearsal
            stage = "dev_equiv_setup_0004"
            with connect("fixture_admin") as db:
                db.autocommit = True
                db.execute("CREATE DATABASE dev_equiv_0004 OWNER siriusos_migrator")
            with connect("fixture_admin", "dev_equiv_0004") as db:
                db.execute("ALTER SCHEMA public OWNER TO siriusos_migrator")
                db.execute("ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO siriusos_app")
            for rev in ("0001", "0002", "0003", "0004"):
                migrate(rev, database="dev_equiv_0004")

            dev_owner_password = secrets.token_urlsafe(24) + "A1!"
            dev_owner_hash = hasher.hash(dev_owner_password)
            bootstrap_hash = secrets.token_hex(32)
            idempotency_key = "dev-equiv-setup-" + secrets.token_hex(8)
            with connect("siriusos_app", "dev_equiv_0004") as db:
                dev_owner_id = db.execute(
                    "INSERT INTO owners(username,display_name,password_hash) VALUES ('owner','Dev Owner',%s) RETURNING id",
                    (dev_owner_hash,),
                ).fetchone()[0]
                dev_session_id = db.execute(
                    "INSERT INTO owner_sessions(owner_id,token_hash,csrf_nonce,expires_at) VALUES (%s,%s,%s,now()+interval '1 day') RETURNING id",
                    (dev_owner_id, secrets.token_hex(32), secrets.token_hex(20)),
                ).fetchone()[0]
                db.execute(
                    "INSERT INTO owner_bootstrap_tokens(token_hash,expires_at,consumed_at) VALUES (%s,now()+interval '1 hour',now())",
                    (bootstrap_hash,),
                )
                db.execute(
                    "INSERT INTO api_idempotency_keys(scope_key,idempotency_key,request_hash,response_status,expires_at) VALUES ('auth.setup',%s,%s,200,now()+interval '1 day')",
                    (idempotency_key, secrets.token_hex(32)),
                )

            stage = "dev_equiv_dump_restore_0004"
            pre_dev_dump = root / "dev-equiv-0004.dump"
            subprocess.run(
                [shutil.which("pg_dump"), "-h", "127.0.0.1", "-p", str(port), "-U", "siriusos_migrator", "-d", "dev_equiv_0004", "-Fc", "-f", str(pre_dev_dump)],
                env=dict(os.environ, PGPASSWORD=password),
                capture_output=True,
                check=True,
                timeout=90,
            )
            pre_catalog = subprocess.run([shutil.which("pg_restore"), "--list", str(pre_dev_dump)], capture_output=True, check=True, timeout=60)
            assert b"TABLE DATA public owners" in pre_catalog.stdout
            assert b"TABLE DATA public owner_bootstrap_tokens" in pre_catalog.stdout
            assert b"TABLE DATA public api_idempotency_keys" in pre_catalog.stdout
            with connect("fixture_admin") as db:
                db.autocommit = True
                db.execute("CREATE DATABASE dev_equiv_0004_pre_restore OWNER siriusos_migrator")
            subprocess.run(
                [shutil.which("pg_restore"), "--exit-on-error", "--single-transaction", "-h", "127.0.0.1", "-p", str(port), "-U", "fixture_admin", "-d", "dev_equiv_0004_pre_restore", str(pre_dev_dump)],
                env=dict(os.environ, PGPASSWORD=password),
                capture_output=True,
                check=True,
                timeout=90,
            )
            with connect("siriusos_app", "dev_equiv_0004_pre_restore") as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0004"
                assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s", (dev_owner_id,)).fetchone()[0], dev_owner_password)
                assert db.execute("SELECT count(*) FROM owner_bootstrap_tokens WHERE token_hash=%s AND consumed_at IS NOT NULL", (bootstrap_hash,)).fetchone()[0] == 1
                assert db.execute("SELECT count(*) FROM api_idempotency_keys WHERE idempotency_key=%s", (idempotency_key,)).fetchone()[0] == 1
                assert db.execute("SELECT count(*) FROM workspace_entities").fetchone()[0] == 0

            stage = "dev_equiv_upgrade_0006_and_drift_check"
            migrate("0005", database="dev_equiv_0004")
            migrate("0006", database="dev_equiv_0004")
            alembic_cmd(["check"], database="dev_equiv_0004")

            stage = "dev_equiv_chromium_export"
            fixture_dir = root / "chromium-fixture"
            fixture_dir.mkdir()
            fixture, math_note_id, db_id, rec1_id, rec2_id = _build_dev_equiv_fixture()
            (fixture_dir / "fixture.json").write_text(json.dumps(fixture), encoding="utf8")
            chromium_run = subprocess.run(
                ["node", "tests/migration-source.mjs"],
                cwd=_REPO_ROOT,
                env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(fixture_dir), RUN_MIGRATION_LARGE="0"),
                capture_output=True,
                timeout=120,
            )
            assert chromium_run.returncode == 0, "Chromium source fixture export failed"
            archive_path = fixture_dir / "synthetic.zip"
            docs = read_verified_archive(archive_path)
            origin = docs["manifest.json"]["sourceOrigin"]

            stage = "dev_equiv_import_and_reconcile"
            dev_db_cfg = DatabaseSettings(
                test_db_host="127.0.0.1",
                test_db_port=port,
                test_db_name="dev_equiv_0004",
                test_db_app_user="siriusos_app",
                test_db_app_password=password,
                test_db_migration_user="siriusos_migrator",
                test_db_migration_password=password,
            )
            dev_vault = root / "dev-equiv-vault"
            dev_sec_cfg = AppSecuritySettings(
                environment="test",
                storage_root=dev_vault,
                allowed_origins=[origin],
                trusted_hosts=["127.0.0.1", "localhost", "testserver"],
            )
            store = Storage(dev_sec_cfg)
            dev_engine = create_postgres_engine(dev_db_cfg, use_test_db=True, use_app_role=True)
            occupied_engine = create_postgres_engine(
                DatabaseSettings(
                    test_db_host="127.0.0.1",
                    test_db_port=port,
                    test_db_name="postgres",
                    test_db_app_user="siriusos_app",
                    test_db_app_password=password,
                    test_db_migration_user="siriusos_migrator",
                    test_db_migration_password=password,
                ),
                use_test_db=True,
                use_app_role=True,
            )
            restored_post_engine = None
            try:
                dev_session_factory = create_session_factory(dev_engine)
                with ZipFile(archive_path) as zf:
                    prepared = prepare_objects(zf, docs, store, dev_session_factory)
                with dev_engine.begin() as conn:
                    persist_new_workspace(conn, docs, prepared=prepared, store=store)
                with dev_engine.connect() as conn:
                    assert differences(conn, docs, store) == []
                    reconcile(conn, docs, store)

                stage = "dev_equiv_unlock_and_http_readback"
                app = create_app(db_settings=dev_db_cfg, security_settings=dev_sec_cfg, engine=dev_engine)
                with TestClient(app) as client:
                    status = client.get("/api/v1/auth/status").raise_for_status().json()
                    assert status["initialized"] is True and status["authenticated"] is False
                    csrf = client.get("/api/v1/auth/csrf").raise_for_status().json()["csrf_token"]
                    unlock = client.post(
                        "/api/v1/auth/unlock",
                        headers={"Origin": origin, "X-CSRF-Token": csrf},
                        json={"password": dev_owner_password},
                    ).raise_for_status().json()
                    assert unlock["authenticated"] is True

                    note_payload = client.get(f"/api/v1/notes/{math_note_id}").raise_for_status().json()
                    assert note_payload["contentHtml"] == fixture["workspace.json"]["notes"][0]["contentHtml"]
                    assert "&#x27;" not in note_payload["contentHtml"]

                    prefs_payload = client.get("/api/v1/preferences").raise_for_status().json()
                    assert prefs_payload["timezone"] == "Asia/Kolkata"
                    assert prefs_payload["theme"] == "dark"

                    db_payload = client.get(f"/api/v1/databases/{db_id}").raise_for_status().json()
                    by_rec = {item["id"]: item["values"] for item in db_payload["records"]}
                    assert by_rec[rec1_id]["p-num"] == 42.5
                    assert by_rec[rec1_id]["p-bool"] is False
                    assert by_rec[rec1_id]["p-url"] == "https://example.com"
                    assert by_rec[rec1_id]["p-msel"] == ["A", "B"]
                    assert by_rec[rec1_id]["p-rel"] == math_note_id
                    assert by_rec[rec2_id]["p-text"] is None
                    assert by_rec[rec2_id]["p-msel"] == []

                    att_meta = docs["workspace.json"]["attachments"][0]
                    att_bytes = client.get(f"/api/v1/attachments/{att_meta['id']}/content").raise_for_status().content
                    assert hashlib.sha256(att_bytes).hexdigest() == att_meta["contentHash"]

                stage = "dev_equiv_occupied_refusal"
                with dev_engine.begin() as conn:
                    try:
                        persist_new_workspace(conn, docs, prepared=prepared, store=store)
                    except ArchiveError:
                        pass
                    else:
                        raise AssertionError("Expected occupied dev_equiv_0004 import refusal")
                with occupied_engine.begin() as conn:
                    try:
                        persist_new_workspace(conn, docs, store=store)
                    except ArchiveError:
                        pass
                    else:
                        raise AssertionError("Expected occupied postgres attachment DB import refusal")

                stage = "dev_equiv_post_migration_dump_restore"
                post_dev_dump = root / "dev-equiv-0006-post.dump"
                subprocess.run(
                    [shutil.which("pg_dump"), "-h", "127.0.0.1", "-p", str(port), "-U", "siriusos_migrator", "-d", "dev_equiv_0004", "-Fc", "-f", str(post_dev_dump)],
                    env=dict(os.environ, PGPASSWORD=password),
                    capture_output=True,
                    check=True,
                    timeout=90,
                )
                with connect("fixture_admin") as db:
                    db.autocommit = True
                    db.execute("CREATE DATABASE dev_equiv_0004_post_restore OWNER siriusos_migrator")
                subprocess.run(
                    [shutil.which("pg_restore"), "--exit-on-error", "--single-transaction", "-h", "127.0.0.1", "-p", str(port), "-U", "fixture_admin", "-d", "dev_equiv_0004_post_restore", str(post_dev_dump)],
                    env=dict(os.environ, PGPASSWORD=password),
                    capture_output=True,
                    check=True,
                    timeout=90,
                )
                with connect("siriusos_app", "dev_equiv_0004_post_restore") as db:
                    assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0006"
                    assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s", (dev_owner_id,)).fetchone()[0], dev_owner_password)
                    assert db.execute("SELECT owner_id FROM owner_sessions WHERE id=%s", (dev_session_id,)).fetchone()[0] == dev_owner_id
                    assert db.execute("SELECT count(*) FROM owner_bootstrap_tokens WHERE token_hash=%s", (bootstrap_hash,)).fetchone()[0] == 1
                    assert db.execute("SELECT count(*) FROM api_idempotency_keys WHERE idempotency_key=%s", (idempotency_key,)).fetchone()[0] == 1

                restored_post_engine = create_postgres_engine(
                    DatabaseSettings(
                        test_db_host="127.0.0.1",
                        test_db_port=port,
                        test_db_name="dev_equiv_0004_post_restore",
                        test_db_app_user="siriusos_app",
                        test_db_app_password=password,
                        test_db_migration_user="siriusos_migrator",
                        test_db_migration_password=password,
                    ),
                    use_test_db=True,
                    use_app_role=True,
                )
                with restored_post_engine.connect() as conn:
                    assert differences(conn, docs, store) == []
                    reconcile(conn, docs, store)
                assert UUID(str(math_note_id))
                print("PASS development-equivalent 0004->0006 upgrade, Chromium Phase 2.5 import, pre-existing owner unlock/readback, occupied refusal, and post-migration dump/restore reconciliation")
            finally:
                dispose_engine(dev_engine)
                dispose_engine(occupied_engine)
                if restored_post_engine is not None:
                    dispose_engine(restored_post_engine)
        except Exception as exc:
            # SQL errors may contain fixture credentials or hashes.
            raise RuntimeError(f"Rehearsal failed at {stage}: {type(exc).__name__}") from None
        finally:
            if server.poll() is None:
                subprocess.run([shutil.which("pg_ctl"), "-D", data, "stop", "-m", "fast", "-w"], capture_output=True, timeout=45)
                server.wait(timeout=15)


if __name__ == "__main__":
    main()
