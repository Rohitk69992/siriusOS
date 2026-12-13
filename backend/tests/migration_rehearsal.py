"""Standalone PostgreSQL upgrade rehearsal in a new loopback cluster."""
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import psycopg
from psycopg import sql
from argon2 import PasswordHasher


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        data = root / "database"
        password = secrets.token_hex(32)
        pwfile = root / "bootstrap"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run([shutil.which("initdb"), "-D", data, "-U", "fixture_admin", "-A", "scram-sha-256",
                        "--pwfile", pwfile, "--encoding=UTF8"], capture_output=True, check=True)
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen([shutil.which("postgres"), "-D", data, "-h", "127.0.0.1", "-p", str(port)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def connect(user, database="postgres"):
            return psycopg.connect(host="127.0.0.1", port=port, dbname=database, user=user,
                                   password=password, connect_timeout=3)
        def migrate(revision, expect=True):
            env = dict(os.environ, SIRIUSOS_USE_TEST_DB="1", SIRIUSOS_TEST_DB_PORT=str(port),
                       SIRIUSOS_TEST_DB_NAME="postgres", SIRIUSOS_TEST_DB_HOST="127.0.0.1",
                       SIRIUSOS_TEST_DB_MIGRATION_USER="siriusos_migrator",
                       SIRIUSOS_TEST_DB_MIGRATION_PASSWORD=password)
            result = subprocess.run([sys.executable, "-m", "alembic", "-x", "target=test", "upgrade", revision],
                                    env=env, capture_output=True, timeout=90)
            assert (result.returncode == 0) == expect, "Unexpected migration outcome at " + revision
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Temporary PostgreSQL startup failed")
                try:
                    with connect("fixture_admin") as db:
                        for role in ("siriusos_migrator", "siriusos_app"):
                            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(password)))
                        db.execute("ALTER SCHEMA public OWNER TO siriusos_migrator")
                        db.execute("ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO siriusos_app")
                    break
                except psycopg.OperationalError:
                    time.sleep(.1)
            migrate("0001")
            hasher = PasswordHasher()
            encoded = hasher.hash(password)
            with connect("siriusos_app") as db:
                owner = db.execute("INSERT INTO owners(username,password_hash) VALUES ('synthetic',%s) RETURNING id",(encoded,)).fetchone()[0]
                session = db.execute("INSERT INTO owner_sessions(owner_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day') RETURNING id",(owner,secrets.token_hex(32))).fetchone()[0]
            migrate("0002")
            migrate("0003")
            migrate("0004")
            with connect("siriusos_app") as db:
                assert db.execute("SELECT length(csrf_nonce) >= 32 FROM owner_sessions WHERE id=%s", (session,)).fetchone()[0]
                entity = db.execute("INSERT INTO workspace_entities(entity_type) VALUES ('attachment') RETURNING id").fetchone()[0]
                digest = secrets.token_hex(32)
                obj = db.execute("INSERT INTO file_objects(content_hash,byte_size,storage_key) VALUES (%s,100,%s) RETURNING id",(digest,"synthetic/"+digest)).fetchone()[0]
                db.execute("INSERT INTO attachments(id,file_object_id,name,original_name,size_bytes,file_kind,content_hash) VALUES (%s,%s,'fixture','fixture.txt',100,'text',%s)",(entity,obj,digest))
            # Validate the documented pre-upgrade archive commands on synthetic records.
            archive = root / "pre-upgrade.dump"
            subprocess.run(
                [shutil.which("pg_dump"), "-h", "127.0.0.1", "-p", str(port),
                 "-U", "siriusos_migrator", "-d", "postgres", "-Fc", "-f", str(archive)],
                env=dict(os.environ, PGPASSWORD=password), capture_output=True, check=True, timeout=90,
            )
            catalog = subprocess.run([shutil.which("pg_restore"), "--list", str(archive)],
                                     capture_output=True, check=True, timeout=60)
            assert b"TABLE DATA public attachments" in catalog.stdout
            with connect("fixture_admin") as db:
                db.autocommit = True
                db.execute("CREATE DATABASE isolated_restore OWNER siriusos_migrator")
            subprocess.run(
                [shutil.which("pg_restore"), "--exit-on-error", "--single-transaction",
                 "-h", "127.0.0.1", "-p", str(port), "-U", "fixture_admin",
                 "-d", "isolated_restore", str(archive)],
                env=dict(os.environ, PGPASSWORD=password), capture_output=True, check=True, timeout=90,
            )
            with connect("siriusos_app", "isolated_restore") as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0004"
                assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s", (owner,)).fetchone()[0], password)
                assert db.execute("SELECT owner_id FROM owner_sessions WHERE id=%s", (session,)).fetchone()[0] == owner
                assert db.execute("SELECT file_object_id FROM attachments WHERE id=%s", (entity,)).fetchone()[0] == obj
            print("PASS isolated PostgreSQL dump restoration and owner/session/attachment verification")
            migrate("0005")
            # An existing relation collides with 0006 and must roll the entire revision back.
            with connect("siriusos_migrator") as db:
                db.execute("CREATE TABLE storage_upload_reservations (fixture integer)")
            migrate("0006",False)
            with connect("siriusos_migrator") as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0]=="0005"
                db.execute("DROP TABLE storage_upload_reservations")
            migrate("0006")
            with connect("siriusos_app") as db:
                assert hasher.verify(db.execute("SELECT password_hash FROM owners WHERE id=%s",(owner,)).fetchone()[0],password)
                assert db.execute("SELECT owner_id FROM owner_sessions WHERE id=%s",(session,)).fetchone()[0]==owner
                assert db.execute("SELECT file_object_id FROM attachments WHERE id=%s",(entity,)).fetchone()[0]==obj
                assert not db.execute("SELECT has_schema_privilege(current_user,'public','CREATE')").fetchone()[0]
            print("PASS 0001 through 0006, populated 0001 and 0004, rollback and retry, owner/session/file relationships")
        except Exception as exc:
            # SQL errors may contain fixture credentials or hashes.
            raise RuntimeError("Rehearsal failed: "+type(exc).__name__) from None
        finally:
            if server.poll() is None:
                subprocess.run([shutil.which("pg_ctl"),"-D",data,"stop","-m","fast","-w"],capture_output=True,timeout=45)
                server.wait(timeout=15)


if __name__ == "__main__":
    main()
