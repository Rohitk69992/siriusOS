"""Explicit exclusive-cluster probe. Run pytest tests/migration_live_recovery.py."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

import httpx
import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

BACKEND = Path(__file__).resolve().parents[1]


def serve():
    import uvicorn
    from app.main import app
    from app.api.v1.migration_rehearsal import router

    assert os.environ["SIRIUSOS_USE_TEST_DB"] == "1"
    marker = Path(sys.argv[2])
    if sys.argv[3] != "resume":
        @event.listens_for(Engine, "after_cursor_execute")
        def pause(conn, cursor, statement, parameters, context, many):
            if statement.startswith("INSERT INTO notes "):
                if sys.argv[3] == "mismatch":
                    conn.exec_driver_sql("UPDATE notes SET title = 'Synthetic mismatch'")
                    marker.touch()
                    return
                marker.touch()
                for _ in range(900):
                    if not marker.exists():
                        return
                    time.sleep(.1)
                raise TimeoutError("Recovery probe expired")

    app.include_router(router)
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), access_log=False)


@pytest.mark.skipif(os.getenv("RUN_STORAGE_BROWSER") != "1", reason="exclusive test cluster required")
def test_live_recovery(clean_test_db, app_engine, app_session_factory, migrator_engine, tmp_path):
    from app.auth.service import initialize_owner
    from app.auth.password import Argon2PasswordService
    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_inventory import destination_inventory
    from app.cli.migration_rehearsal import check_target
    from app.core.config import AppSecuritySettings
    from app.domains.migration_reconcile import differences
    from app.domains.storage import Storage
    from app.models.library import Attachment, FileObject
    from tests.test_migration_source import mixed_source

    with app_engine.connect() as conn:
        check_target(conn)
    (tmp_path / "fixture.json").write_text(json.dumps(mixed_source()), encoding="utf8")
    env = dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(tmp_path), RUN_MIGRATION_LARGE="0")
    subprocess.run(["node", "tests/migration-source.mjs"], cwd=BACKEND.parent, env=env,
                   capture_output=True, check=True, timeout=120)
    archive = tmp_path / "synthetic.zip"
    docs = read_verified_archive(archive)
    manifest = docs["manifest.json"]
    origin = manifest["sourceOrigin"]
    vault = tmp_path / "vault"
    cfg = AppSecuritySettings(environment="test", storage_root=vault, allowed_origins=[origin])
    store = Storage(cfg)
    limited = Storage(cfg.model_copy(update={"storage_staging_max_bytes": 1}))
    assert destination_inventory(archive, limited)["capacityBlocked"]
    assert store.published_bytes() == 0
    with app_engine.connect() as conn:
        assert conn.scalar(select(FileObject.id)) is None
    password = secrets.token_urlsafe(32)
    initialize_owner(app_session_factory, username="owner", display_name="Synthetic", password=password,
                     confirm_password=password, password_service=Argon2PasswordService(), settings=cfg)
    env.update(SIRIUSOS_USE_TEST_DB="1", SIRIUSOS_ENVIRONMENT="test",
               SIRIUSOS_STORAGE_ROOT=str(vault), SIRIUSOS_ALLOWED_ORIGINS=json.dumps([origin]))
    for mode in ("postgres", "uvicorn", "mismatch", "resume"):
        marker = tmp_path / mode
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen([sys.executable, "-m", "tests.migration_live_recovery", str(port),
                                   str(marker), mode], env=env, cwd=BACKEND,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False, timeout=110) as client:
                for _ in range(150):
                    try:
                        if client.get("health").is_success:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.2)
                else:
                    pytest.fail("Service startup failed")
                csrf = client.get("auth/csrf").json()["csrf_token"]
                auth = client.post("auth/unlock", headers={"Origin": origin, "X-CSRF-Token": csrf},
                                   json={"password": password}).raise_for_status()
                headers = {"Origin": origin, "X-CSRF-Token": auth.json()["csrf_token"],
                           "Content-Type": "application/zip", "X-Source-Snapshot": manifest["snapshotId"]}
                payload = archive.read_bytes()
                preview = client.post("imports/migration/preview", headers=headers, content=payload)
                report = preview.raise_for_status().json()
                assert report["runState"] == ("new" if mode == "postgres" else "preparing")
                if mode == "postgres":
                    assert store.published_bytes() == 0
                    assert destination_inventory(archive, store)["runState"] == "new"
                headers.update({"X-Confirm-Migration": "isolated-rehearsal", "X-Migration-Plan": report["approval"]})
                with ThreadPoolExecutor(1) as pool:
                    request = pool.submit(client.post, "imports/migration/execute", headers=headers, content=payload)
                    if mode == "resume":
                        assert request.result().raise_for_status().json()["result"] == "imported"
                    elif mode == "mismatch":
                        assert request.result().status_code == 422 and marker.exists()
                    else:
                        for _ in range(300):
                            if marker.exists() or request.done():
                                break
                            time.sleep(.1)
                        assert marker.exists(), mode
                        other = client.post("imports/migration/execute", headers=headers, content=payload)
                        assert other.status_code == 422
                        with app_engine.connect() as conn:
                            assert conn.scalar(select(Attachment.id)) is None
                        if mode == "postgres":
                            app_engine.dispose()
                            migrator_engine.dispose()
                            subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File",
                                            str(BACKEND.parent / "infrastructure/manage_local_pg.ps1"),
                                            "-Mode", "test", "-Action", "restart"],
                                           capture_output=True, check=True, timeout=75)
                            marker.unlink()
                            assert not request.result().is_success
                        else:
                            server.kill()
                            server.wait(timeout=20)
                            with pytest.raises(httpx.TransportError):
                                request.result()
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=20)
        with app_engine.connect() as conn:
            if mode == "resume":
                assert differences(conn, docs, store) == []
            else:
                assert conn.scalar(select(Attachment.id)) is None


@pytest.mark.parametrize("kind", ["path", "compressed", "symlink", "oversize"])
def test_archive_limits(tmp_path, kind):
    import stat
    import zipfile
    from tests.test_migration_archive import build_archive
    from app.cli.migration_archive import ArchiveError, inspect_archive

    source = tmp_path / "source.zip"
    target = tmp_path / "probe.zip"
    build_archive(source)
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(target, "x") as dst:
        for name in src.namelist():
            item = zipfile.ZipInfo(name)
            data = src.read(name)
            if name == "meta.json":
                if kind == "symlink":
                    item.external_attr = (stat.S_IFLNK | 0o777) << 16
                elif kind == "compressed":
                    item.compress_type = zipfile.ZIP_DEFLATED
                elif kind == "oversize":
                    data = bytes(32 * 1024**2 + 1)
            dst.writestr(item, data)
        if kind == "path":
            dst.writestr("../outside", b"rejected")
    reason = {"path": "unknown archive entry", "compressed": "unsupported encoding",
              "symlink": "nonregular entry", "oversize": "entry limit exceeded"}
    with pytest.raises(ArchiveError, match=reason[kind]):
        inspect_archive(target)
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("schema", [0, 1])
def test_sparse_legacy_readback(clean_test_db, app_engine, tmp_path, schema):
    import hashlib
    import zipfile
    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_rehearsal import approval_digest, execute
    from app.core.config import AppSecuritySettings
    from app.domains.storage import Storage
    from app.domains.migration_reconcile import differences
    from tests.test_migration_source import source_fixture

    docs = source_fixture()
    rows = {key: rows for key, rows in docs["workspace.json"].items() if isinstance(rows, list) and rows}
    prefs = docs["preferences.json"]
    del prefs["pinnedItemRefs"], prefs["reviewReflections"]
    payload = {"workspace.json": dict(rows, schemaVersion=schema), "preferences.json": prefs, "meta.json": {}}
    payload["undefined.json"] = {name: [] for name in payload}
    payload["blobs.json"] = []
    entries = {name: json.dumps(value).encode() for name, value in payload.items()}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}
    snapshot = hashlib.sha256(json.dumps(sorted(hashes.items()), separators=(",", ":")).encode()).hexdigest()
    origin = "http://127.0.0.1:4175"
    manifest = dict(format="siriusos-backup-zip", formatVersion=2, purpose="migration",
                    workspaceSchemaVersion=schema, databaseVersion=1, sourceOrigin=origin,
                    exportedAt="2020-01-01T00:00:00Z", snapshotId=snapshot, checksums=hashes,
                    recordCounts={key: len(group) for key, group in rows.items()})
    path = tmp_path / "source.zip"
    with zipfile.ZipFile(path, "x") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    source = read_verified_archive(path)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "vault"))
    with app_engine.connect() as conn:
        approval = approval_digest(conn, source, store)
    assert execute(app_engine, store, path, snapshot, origin, approval=approval) == "imported"
    with app_engine.connect() as conn:
        assert not differences(conn, source, store)
        from app.models.knowledge import Collection
        from uuid import UUID
        child, parent = rows["collections"]
        assert conn.scalar(select(Collection.parent_id).where(Collection.id == UUID(child["id"]))) == UUID(parent["id"])


if __name__ == "__main__":
    serve()
