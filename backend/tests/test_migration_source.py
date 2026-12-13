from uuid import uuid4

import pytest
from sqlalchemy import select

from app.cli.migration_archive import ArchiveError, DOMAINS
from app.domains.migration_source import persist_new_workspace
from app.models.knowledge import Collection, Tag


def source_fixture():
    parent, child, tag = (str(uuid4()) for _ in range(3))
    times = {"createdAt": "2015-01-02T10:20:00+05:30", "updatedAt": "2016-01-02T10:20:00Z"}
    collection = dict(times, name="Synthetic", description="", icon="Folder", favorite=False, sortOrder=0)
    workspace = {name: [] for name in DOMAINS}
    workspace.update(schemaVersion=2, tags=[dict(times, id=tag, name="fixture")], collections=[
        dict(collection, id=child, parentId=parent), dict(collection, id=parent, parentId=None)])
    prefs = dict(ownerName="", theme="dark", density="default", updatedAt=times["updatedAt"],
                 pinnedItemRefs=[], reviewReflections={}, defaultCollectionId=child)
    return {"workspace.json": workspace, "preferences.json": prefs}


def test_transactional_relational_rehearsal(clean_test_db, app_engine):
    docs = source_fixture()
    with app_engine.begin() as conn:
        assert persist_new_workspace(conn, docs) == {"tags": 1, "collections": 2, "preferences": 1, "attachments": 0}
    with app_engine.connect() as conn:
        assert len(conn.scalars(select(Collection.id)).all()) == 2
        assert conn.scalar(select(Tag.created_at)).isoformat().startswith("2015-01-02")
        with pytest.raises(ArchiveError, match="existing preferences"):
            persist_new_workspace(conn, docs)


def test_unknown_fields_and_cycles_fail_before_writes(clean_test_db, app_engine):
    docs = source_fixture()
    rows = docs["workspace.json"]["collections"]
    rows[1]["parentId"] = rows[0]["id"]
    with app_engine.begin() as conn:
        with pytest.raises(ArchiveError, match="cyclic"):
            persist_new_workspace(conn, docs)
        assert conn.scalar(select(Tag.id)) is None
        rows[1]["parentId"] = None
        rows[0]["unmappedPersonalField"] = 42
        with pytest.raises(ArchiveError, match="unmapped"):
            persist_new_workspace(conn, docs)
        assert conn.scalar(select(Tag.id)) is None

@pytest.mark.parametrize("lost_response", [False, True])
def test_browser_to_postgres_and_private_files(clean_test_db, app_engine, app_session_factory, tmp_path, test_settings, lost_response):
    import os
    import subprocess
    from pathlib import Path
    from zipfile import ZipFile

    from app.cli.migration_archive import read_verified_archive
    from app.core.config import AppSecuritySettings
    from app.domains.migration_files import prepare_objects
    from app.domains.storage import Storage, verify
    from app.models.library import Attachment, FileObject

    import json
    fixture = mixed_source()
    expected_records = 3 + sum(len(items) for items in fixture["workspace.json"].values() if isinstance(items, list))
    (tmp_path / "fixture.json").write_text(json.dumps(fixture), encoding="utf8")
    run = subprocess.run(["node", "tests/migration-source.mjs"],
                         cwd=Path(__file__).resolve().parents[2],
                         env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(tmp_path)),
                         capture_output=True, timeout=120)
    assert run.returncode == 0, "Synthetic Chromium archive rehearsal failed"
    import time
    for line in run.stdout.decode().splitlines():
        if line.startswith("migration-sample ") and all(part.isdigit() for part in line.split()[1:]):
            print(line)
    started = time.perf_counter()
    archive = tmp_path / "synthetic.zip"
    docs = read_verified_archive(archive)
    print("validation-ms", round((time.perf_counter() - started) * 1000))
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "isolated-vault"))
    def interrupt(stage):
        import sys
        worker = subprocess.run([sys.executable, "-m", "tests.migration_crash_worker",
                                 str(archive), str(store.root), stage],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=90)
        diagnostic = worker.stdout.decode(errors="replace").splitlines()
        assert worker.returncode == 73, f"{stage} {diagnostic[-1] if diagnostic else worker.returncode}"

    for stage in ("before", "ingest", "published", "structured", "relationship", "reconcile"):
        interrupt(stage)
        with app_engine.connect() as conn:
            assert conn.scalar(select(Attachment.id)) is None
    with ZipFile(archive) as files:
        started = time.perf_counter()
        prepared = prepare_objects(files, docs, store, app_session_factory)
        print("publication-ms", round((time.perf_counter() - started) * 1000))
        # Repeating physical preparation after an interruption reuses verified bytes.
        assert prepare_objects(files, docs, store, app_session_factory) == prepared
    with app_engine.begin() as conn:
        assert conn.scalar(select(Attachment.id)) is None
    from app.cli.migration_rehearsal import execute
    manifest = docs["manifest.json"]
    args = (app_engine, store, archive, manifest["snapshotId"], manifest["sourceOrigin"])
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.api.v1.migration_rehearsal import router
    from app.auth.service import initialize_owner
    from app.auth.password import Argon2PasswordService
    import secrets
    import hashlib
    origin = manifest["sourceOrigin"]
    security = AppSecuritySettings(environment="test", storage_root=store.root, allowed_origins=[origin])
    password = secrets.token_urlsafe(32)
    initialize_owner(app_session_factory, username="owner", display_name="Synthetic", password=password,
                     confirm_password=password, password_service=Argon2PasswordService(), settings=security)
    app = create_app(db_settings=test_settings, security_settings=security, engine=app_engine)
    app.include_router(router)
    prefix = "/api/v1/imports/migration/"
    headers = {"Origin": origin, "Content-Type": "application/zip", "X-Source-Snapshot": manifest["snapshotId"]}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post(prefix + "preview", headers=headers, content=b"invalid").status_code == 401
        pre = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        unlocked = client.post("/api/v1/auth/unlock", json={"password": password},
                               headers={"Origin": origin, "X-CSRF-Token": pre})
        assert unlocked.status_code == 200
        assert client.post(prefix + "execute", headers=headers, content=b"invalid").status_code == 403
        headers["X-CSRF-Token"] = unlocked.json()["csrf_token"]
        payload = archive.read_bytes()
        started = time.perf_counter()
        preview = client.post(prefix + "preview", headers=headers, content=payload)
        print("preview-ms", round((time.perf_counter() - started) * 1000))
        assert preview.status_code == 200 and preview.json()["sourceRecords"] == expected_records
        headers["X-Confirm-Migration"] = "isolated-rehearsal"
        started = time.perf_counter()
        headers["X-Migration-Plan"] = "stale"
        assert client.post(prefix + "execute", headers=headers, content=payload).status_code == 422
        headers["X-Migration-Plan"] = preview.json()["approval"]
        if lost_response:
            import sys
            cli = [sys.executable, "-m", "app.cli.migration_rehearsal", str(archive),
                   "--test-vault", str(store.root), "--expected-origin", origin,
                   "--expected-snapshot", manifest["snapshotId"]]
            plan = subprocess.run([*cli, "--preview"], capture_output=True, timeout=90)
            assert plan.returncode == 0 and plan.stdout.decode().strip() == preview.json()["approval"]
            interrupt("committed")
        result = client.post(prefix + "execute", headers=headers, content=payload)
        print("execute-ms", round((time.perf_counter() - started) * 1000))
        assert result.status_code == 200
        assert result.json()["result"] == ("already imported" if lost_response else "imported")
        for source in docs["workspace.json"]["attachments"]:
            url = "/api/v1/attachments/" + source["id"]
            assert client.get(url).json()["lastReadPage"] == 2
            response = client.get(url + "/content")
            assert response.status_code == 200 and hashlib.sha256(response.content).hexdigest() == source["contentHash"]
    if os.getenv("RUN_STORAGE_BROWSER") == "1":
        from tests.migration_restart import verify_restarted_service
        app_engine.dispose()
        verify_restarted_service(store.root, password, docs, origin)
    from app.cli.migration_inventory import destination_inventory
    occupied = destination_inventory(archive, store)
    assert occupied["occupied"] and occupied["runState"] == "completed"
    assert occupied["matchingObjects"] == 1 and occupied["additionalBytes"] == 0
    assert occupied["identicalRows"] >= expected_records
    interrupt("rollback")
    assert execute(*args) == "already imported"
    with app_engine.connect() as conn:
        assert len(conn.scalars(select(Attachment.id)).all()) == 2
        objects = conn.execute(select(FileObject.__table__)).mappings().all()
        assert len(objects) == 1
        obj = objects[0]
        with verify(store.path(obj["content_hash"]), obj["content_hash"], obj["byte_size"]) as stream:
            assert stream.read(5) == b"%PDF-"

    from app.domains.migration_reconcile import differences
    with app_engine.connect() as conn:
        path = store.path(obj["content_hash"])
        original = path.read_bytes()
        try:
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            assert "attachments.bytes" in differences(conn, docs, store)
        finally:
            path.write_bytes(original)
        conn.execute(Attachment.__table__.update().values(last_read_page=1))
        assert "attachments.last_read_page" in differences(conn, docs, store)
        conn.rollback()
    from app.cli.migration_rehearsal import rollback_isolated_run
    from app.models.workspace import SavedCustomView
    with app_engine.begin() as conn:
        added = conn.scalar(SavedCustomView.__table__.insert().values(
            module="tasks", name="Subsequent edit").returning(SavedCustomView.id))
    with pytest.raises(ArchiveError, match="destination changed"):
        rollback_isolated_run(app_engine, store, manifest["snapshotId"])
    with app_engine.begin() as conn:
        assert len(conn.scalars(select(Attachment.id)).all()) == 2
        conn.execute(SavedCustomView.__table__.delete().where(SavedCustomView.id == added))
    from app.models.owner import Owner, OwnerSession
    with app_engine.connect() as conn:
        owner_ids = set(conn.scalars(select(Owner.id)))
        session_ids = set(conn.scalars(select(OwnerSession.id)))
        assert owner_ids and session_ids
    if lost_response:
        replay = subprocess.run([*cli, "--approval", plan.stdout.decode().strip()], capture_output=True, timeout=90)
        assert replay.returncode == 0 and replay.stdout.strip() == b"already imported"
        undo = subprocess.run([*cli, "--rollback-isolated-run"], capture_output=True, timeout=90)
        assert undo.returncode == 0
    else:
        rollback_isolated_run(app_engine, store, manifest["snapshotId"])
    with app_engine.connect() as conn:
        assert set(conn.scalars(select(Owner.id))) == owner_ids
        assert set(conn.scalars(select(OwnerSession.id))) == session_ids
        assert conn.scalar(select(Attachment.id)) is None
        assert conn.scalar(select(FileObject.id)) == obj["id"]
        assert store.path(obj["content_hash"]).exists()


def mixed_source():
    docs = source_fixture()
    workspace = docs["workspace.json"]
    note, project, task, database = [str(uuid4()) for _ in range(4)]
    times = {"createdAt": "2018-01-01T00:00:00Z", "updatedAt": "2019-01-01T00:00:00Z"}
    workspace["notes"] = [dict(times, id=note, title="Synthetic", contentHtml="<p>α</p>", plainText="α",
                                linkedProjectIds=[project], tagIds=[workspace["tags"][0]["id"]],
                                revisions=[dict(id=str(uuid4()), timestamp=times["createdAt"], summary="first",
                                                title="Early", contentHtml="<p>Earlier</p>")])]
    workspace["projects"] = [dict(times, id=project, name="Synthetic", category="software", status="active",
                                   progressMode="tasks", milestones=[], logs=[], experiments=[])]
    workspace["tasks"] = [dict(times, id=task, title="Synthetic", status="todo", priority="medium",
                                projectId=project, noteIds=[note], subtasks=[
                                    dict(id=str(uuid4()), title="child", completed=True)])]
    workspace["databases"] = [dict(times, id=database, name="Fixture", icon="Table",
        properties=[dict(id="p-check", name="Done", type="checkbox")],
        records=[dict(times, id=str(uuid4()), values={"p-check": False})],
        views=[dict(id="v-table", name="Table", type="table")])]
    track, module, topic, resource, goal = [str(uuid4()) for _ in range(5)]
    start, end = "2019-01-01T00:00:00Z", "2019-01-01T00:10:00Z"
    workspace["resources"] = [dict(times, id=resource, title="Article", url="https://example.org/",
        normalizedUrl="https://example.org/", contentType="article", sourcePlatform="web",
        status="unread", priority="medium", relatedTopicIds=[topic])]
    workspace["inbox"] = [dict(times, id=str(uuid4()), kind="text", title="Captured", content="Text",
                               status="processed", convertedTo={"type": "note", "id": note})]
    workspace["learningTracks"] = [dict(times, id=track, name="Study", modules=[
        dict(id=module, title="Module", sortOrder=0, topics=[
            dict(id=topic, title="Topic", trackId=track, moduleId=module, competencyLevel=2,
                 resourceIds=[resource], practiceQuestions=[dict(id=str(uuid4()), prompt="Why?",
                     answer="Fixture", difficulty="easy")], revisionHistory=[dict(id=str(uuid4()),
                     timestamp=start, confidence=3, notes="Review", nextDate="2019-01-02")])])])]
    workspace["learningSessions"] = [dict(times, id=str(uuid4()), trackId=track, topicId=topic,
        startTime=start, endTime=end, durationMinutes=10)]
    workspace["goals"] = [dict(times, id=goal, title="Goal", horizon="monthly", status="in_progress",
        progressMode="tasks", projectIds=[project], trackIds=[track])]
    workspace["calendarEvents"] = [dict(times, id=str(uuid4()), title="Study", date="2019-01-01",
        startTime="10:00", endTime="10:10", allDay=False, category="academic", linkedEntity=dict(type="goal", id=goal))]
    workspace["focusSessions"] = [dict(id=str(uuid4()), title="Focus", focusDurationMinutes=10,
        breakDurationMinutes=5, startedAt=start, endedAt=end, elapsedSeconds=600, status="completed",
        taskId=task, topicId=topic, createdAt=start)]
    workspace["activities"] = [dict(id=str(uuid4()), action="Read", entityType="note", entityId=note,
                                    entityTitle="Synthetic", timestamp=start)]
    workspace["savedViews"] = [dict(id=str(uuid4()), module="tasks", name="View", filters={"done": False})]
    docs["preferences.json"]["reviewReflections"] = {"2019-01": dict(periodKey="2019-01", periodType="monthly",
        observations="Test", nextPriorities="Next", updatedAt=start)}
    docs["preferences.json"]["pinnedItemRefs"] = [{"type": "note", "id": note}]
    workspace["notes"][0]["contentHtml"] = "<p>LaTeX $x^2 + y^2$</p>"
    workspace["notes"][0]["plainText"] = "LaTeX $x^2 + y^2$"
    workspace["notes"].append(dict(times, id=str(uuid4()), title="Backlink", contentHtml="<p>Linked</p>",
                                    plainText="Linked", linkedNoteIds=[note]))
    workspace["tasks"][0]["recurrence"] = {"frequency": "weekly", "interval": 1, "daysOfWeek": [1]}
    workspace["tasks"].append(dict(times, id=str(uuid4()), title="Dependent", priority="medium",
                                   status="todo", dependencyIds=[task], deletedAt=end))
    workspace["projects"][0]["milestones"] = [dict(id=str(uuid4()), title="First", completed=False)]
    workspace["goals"][0]["archivedAt"] = end
    docs["preferences.json"]["quickScratchpad"] = "Synthetic scratchpad"
    return docs


def test_graph_and_history(clean_test_db, app_engine):
    from app.database.base import Base
    docs = mixed_source()
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
    with app_engine.connect() as conn:
        from app.domains.migration_reconcile import differences
        assert differences(conn, docs, None) == []
        tables = Base.metadata.tables
        assert conn.scalar(select(tables["custom_database_record_values"].c.value_boolean)) is False
        assert conn.scalar(select(tables["note_revisions"].c.title)) == "Early"
        assert conn.scalar(select(tables["task_subtasks"].c.completed))
        assert len(conn.scalars(select(tables["entity_relations"].c.id)).all()) == 4


def test_field_discrepancies(clean_test_db, app_engine):
    from app.domains.migration_reconcile import differences
    from sqlalchemy import text
    docs = source_fixture()
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
        assert not differences(conn, docs, None)
        for statement, finding in [
            ("UPDATE tags SET color = 'red'", "tags.color"),
            ("DELETE FROM tags", "tags.count"),
            ("UPDATE tags SET id = gen_random_uuid()", "tags.identity"),
            ("UPDATE collections SET parent_id = NULL", "collections.parent_id"),
            ("UPDATE collections SET created_at = now()", "collections.created_at"),
        ]:
            point = conn.begin_nested()
            conn.execute(text(statement))
            assert finding in differences(conn, docs, None)
            point.rollback()


def test_migration_coordinator_excludes_overlap(clean_test_db, app_engine, app_session_factory, tmp_path):
    from app.domains.storage import Storage, Unavailable
    from app.core.config import AppSecuritySettings
    vault = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "coordination"))
    from app.cli.migration_rehearsal import exclusive_run, execute, rollback_isolated_run
    from concurrent.futures import ThreadPoolExecutor

    def competing_worker():
        with exclusive_run(app_engine):
            return True

    with ThreadPoolExecutor(max_workers=1) as pool:
        with exclusive_run(app_engine):
            with pytest.raises(ArchiveError, match="already active"):
                pool.submit(competing_worker).result(timeout=10)
            for snapshot in ("same", "same", "different"):
                with pytest.raises(ArchiveError, match="already active"):
                    pool.submit(execute, app_engine, None, None, snapshot, "synthetic").result(timeout=10)
            with pytest.raises(ArchiveError, match="already active"):
                pool.submit(rollback_isolated_run, app_engine, None, "same").result(timeout=10)
            with pytest.raises(Unavailable, match="Migration in progress"):
                pool.submit(vault.finalize_pending_deletion, app_session_factory, uuid4()).result(timeout=10)
            with app_session_factory() as db, pytest.raises(Unavailable, match="Migration in progress"):
                vault.inspect(db, apply=True)
        assert pool.submit(competing_worker).result(timeout=10)


def test_preflight_conflicts_and_stale_approval(clean_test_db, app_engine, tmp_path):
    from app.cli.migration_rehearsal import approval_digest
    from app.domains.migration_source import rows_for_workspace
    from app.domains.storage import Storage
    from app.core.config import AppSecuritySettings
    docs = mixed_source()
    rows = docs["workspace.json"]
    rows["resources"].append(dict(rows["resources"][0], id=str(uuid4())))
    with pytest.raises(ArchiveError, match="duplicate normalized_url"):
        rows_for_workspace(docs)
    rows["resources"].pop()
    rows["tasks"][0]["projectId"] = str(uuid4())
    with pytest.raises(ArchiveError, match="missing target"):
        rows_for_workspace(docs)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "approval"))
    docs["manifest.json"] = {"snapshotId": "synthetic", "sourceOrigin": "http://127.0.0.1"}
    with app_engine.begin() as conn:
        before = approval_digest(conn, docs, store)
        conn.execute(Tag.__table__.insert().values(name="later"))
        assert approval_digest(conn, docs, store) != before
